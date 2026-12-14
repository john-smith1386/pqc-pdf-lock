"""PyInstaller runtime hook that lets the built app test itself, for the build scripts and CI.

Normally it does nothing: it only looks for an environment variable. When PQC_PDF_LOCK_SELFTEST holds the
path of a report file, the app starts as usual, and at the point where it would wait for the person
(mainloop), it checks the parts a frozen build can lose instead: Tcl/Tk and the tkdnd drag-and-drop library,
PDFium, Argon2 (through cffi), cryptography, ReportLab's data files and Pillow's bridge to Tk. On the way it
locks and unlocks a PDF, locks a PQC vault and opens it again, and stamps a typed signature onto a page.
Then it writes a JSON report (and a screenshot of the window next to it) and exits:
0 = every check passed, 1 = a check failed, 3 = the test didn't finish within TIMEOUT seconds.

It uses the same functions as tests/ (lock_pdf, seal_pdf, pdf_sign.save_signed...), so if those change,
change them here too. Settings go to a temporary folder, so the person's own settings are never touched.
"""


def _pqc_selftest_rthook():
    import os

    report_path = os.environ.get("PQC_PDF_LOCK_SELFTEST")
    if not report_path:
        return

    import json
    import platform
    import shutil
    import sys
    import tempfile
    import threading
    import time
    import traceback
    import tkinter
    from tkinter import messagebox

    timeout = 300
    phrase = "correct horse battery staple"
    report_path = os.path.abspath(report_path)
    work = tempfile.mkdtemp(prefix="pqc-selftest-")
    os.environ["PDF_LOCK_DATA_DIR"] = os.path.join(work, "settings")  # keep the person's settings out of it
    started = time.time()
    checks = []
    info = {
        "app_version": os.environ.get("PQC_VERSION", ""),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "frozen": bool(getattr(sys, "frozen", False)),
        "executable": sys.executable,
    }
    done = threading.Lock()

    def finish(code, error=None):
        """Write the report once, clean up and exit (also from the watchdog thread)."""
        if not done.acquire(blocking=False):
            return
        ok = code == 0 and error is None
        report = {"ok": ok, "exit_code": code, "error": error, "seconds": round(time.time() - started, 1),
                  "checks": checks, "info": info}
        try:
            with open(report_path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2)
            os.replace(report_path + ".tmp", report_path)
        finally:
            shutil.rmtree(work, ignore_errors=True)
            os._exit(code)

    def fail_start(detail):
        checks.append({"name": "App starts", "ok": False, "detail": detail})
        finish(1)

    watchdog = threading.Timer(timeout, finish, (3, f"the self-test didn't finish within {timeout} seconds"))
    watchdog.daemon = True
    watchdog.start()

    # A crash, or a message box, before the app is ready would otherwise wait for someone to click.
    sys.excepthook = lambda kind, value, tb: fail_start("".join(traceback.format_exception(kind, value, tb)))

    def no_dialog(kind):
        return lambda title=None, message=None, **_options: fail_start(
            f"the app showed a message box ({kind}): {title}: {message}")

    for kind in ("showinfo", "showwarning", "showerror", "askquestion", "askokcancel", "askyesno",
                 "askyesnocancel", "askretrycancel"):
        setattr(messagebox, kind, no_dialog(kind))

    def check(name, test):
        t0 = time.time()
        try:
            detail = test()
            checks.append({"name": name, "ok": True, "detail": detail, "seconds": round(time.time() - t0, 2)})
        except Exception as e:
            checks.append({"name": name, "ok": False, "detail": f"{type(e).__name__}: {e}",
                           "traceback": traceback.format_exc(), "seconds": round(time.time() - t0, 2)})

    def read(path):
        with open(path, "rb") as f:
            return f.read()

    def screenshot(root):
        """A picture of the window, saved next to the report. Best effort: a failure isn't a test failure.

        It's taken in a thread that gets 15 seconds, because on a Mac without screen-recording permission
        the capture can wait for an answer that never comes.
        """
        path = os.path.splitext(report_path)[0] + ".png"
        try:
            root.attributes("-topmost", True)
            for _ in range(10):
                root.update()
                time.sleep(0.05)
            box = (root.winfo_rootx(), root.winfo_rooty(),
                   root.winfo_rootx() + root.winfo_width(), root.winfo_rooty() + root.winfo_height())
        except Exception as e:
            info["screenshot"] = f"not taken: {type(e).__name__}: {e}"
            return

        def grab():
            try:
                from PIL import ImageGrab

                ImageGrab.grab(bbox=box, all_screens=sys.platform == "win32").save(path)
                info["screenshot"] = path
            except Exception as e:
                info["screenshot"] = f"not taken: {type(e).__name__}: {e}"

        info["screenshot"] = "not taken: the capture didn't finish within 15 seconds"
        worker = threading.Thread(target=grab, daemon=True)
        worker.start()
        worker.join(15)
        try:
            root.attributes("-topmost", False)
        except Exception:
            pass

    def run_checks(root):
        app = sys.modules["__main__"]  # the app's own script, with lock_pdf, seal_pdf and the rest
        sample = os.path.join(work, "Self-test sample.pdf")

        def app_starts():
            missing = getattr(app, "MISSING_DEPENDENCY", None)
            if missing is not None:
                raise RuntimeError(f"the app is missing a library: {missing!r}")
            info["tcl_tk"] = root.tk.call("info", "patchlevel")
            # The spec bundles the icon where it is in the repository, relative to the app's own code.
            icon = os.path.join(os.path.dirname(os.path.abspath(app.__file__)), "packaging", "icons",
                                "pqc-pdf-lock.ico")
            if not os.path.isfile(icon):
                raise RuntimeError(f"the window icon isn't bundled at {icon}")
            return f"Tcl/Tk {info['tcl_tk']}; icon at {os.path.relpath(icon, os.path.dirname(sys.executable))}"

        def window_shown():
            root.deiconify()
            root.lift()
            root.update()
            w, h, mapped = root.winfo_width(), root.winfo_height(), root.winfo_ismapped()
            if not mapped or w < 200 or h < 200:
                raise RuntimeError(f"the window isn't showing ({w}x{h}, mapped={mapped})")
            screenshot(root)
            return f"'{root.title()}', {w}x{h}"

        def drag_and_drop():
            from tkinterdnd2 import TkinterDnD

            if not isinstance(root, TkinterDnD.Tk):
                raise RuntimeError("the window was made without tkinterdnd2, so files can't be dropped on it")
            version = root.tk.call("package", "present", "tkdnd")
            if not root.bind("<<Drop>>"):
                raise RuntimeError("tkdnd loaded, but the window isn't registered as a drop target")
            info["tkdnd"] = version
            return f"tkdnd {version}, window registered as a drop target"

        def reportlab_pdf():
            import reportlab
            from reportlab.pdfgen import canvas

            c = canvas.Canvas(sample)
            c.setFont("Helvetica", 18)
            c.drawString(72, 720, "PQC PDF Lock self-test page")
            c.showPage()
            c.save()
            fonts = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
            count = len(os.listdir(fonts)) if os.path.isdir(fonts) else 0
            if not count:
                raise RuntimeError(f"ReportLab's data files are missing ({fonts})")
            return f"ReportLab {reportlab.Version}, {count} files in reportlab/fonts"

        def password():
            import cryptography
            import pypdf

            locked, unlocked = os.path.join(work, "locked.pdf"), os.path.join(work, "unlocked.pdf")
            app.lock_pdf(sample, locked, "Self-test 1!")
            if not app.inspect_file(locked)["needs_password"]:
                raise RuntimeError("the locked copy opens without a password")
            app.unlock_pdf(locked, unlocked, "Self-test 1!")
            text = pypdf.PdfReader(unlocked).pages[0].extract_text()
            if "self-test" not in text:
                raise RuntimeError(f"unexpected text after unlocking: {text!r}")
            return f"pypdf {pypdf.__version__}, cryptography {cryptography.__version__}"

        def pqc_vault():
            path, opened = os.path.join(work, "sample.pqcvault"), os.path.join(work, "opened.pdf")
            app.seal_pdf(sample, path, phrase)  # the real settings: Argon2id with 512 MiB
            if not app.inspect_file(path).get("vault"):
                raise RuntimeError("the new vault isn't recognized as a vault")
            try:
                app.unlock_pdf(path, opened, "wrong " + phrase)
            except app.PdfLockError:
                pass
            else:
                raise RuntimeError("a wrong passphrase opened the vault")
            app.unlock_pdf(path, opened, phrase)
            if read(opened) != read(sample):
                raise RuntimeError("the PDF from the vault isn't the same as the one locked")
            p = app.vault.DEFAULT_PARAMS
            return f"Argon2id ({p.memory_kib // 1024} MiB, {p.time_cost} passes) + AES-256-GCM"

        def signing():
            import pdf_sign
            import pypdfium2 as pdfium
            import signatures
            from PIL import ImageTk

            doc, _needs_password = pdf_sign.open_for_signing(sample)
            try:
                page = doc[0]
                image = page.render(scale=1).to_pil()
                page.close()
            finally:
                doc.close()
            ImageTk.PhotoImage(image, master=root)  # how the editor puts pages on screen
            style = signatures.find_styles()[0]
            signature = signatures.render_typed("Self Test", style["path"], "#1C3F94")
            text = "Signed by the self-test"
            w, h = pdf_sign.text_box(text, 12)
            fields = [
                {"kind": "signature", "page": 0, "x": 72, "y": 120, "w": 36 * signature.width / signature.height,
                 "h": 36, "image": signature},
                {"kind": "text", "page": 0, "x": 72, "y": 200, "w": w, "h": h, "text": text, "size": 12},
            ]
            signed = os.path.join(work, "signed.pdf")
            pdf_sign.save_signed(sample, "", fields, signed)
            pdf = pdfium.PdfDocument(signed)
            try:
                page = pdf[0]
                textpage = page.get_textpage()
                found = textpage.search(text).get_next() is not None
                textpage.close()
                page.close()
            finally:
                pdf.close()
            if not found:
                raise RuntimeError("the stamped text isn't in the signed copy")
            return (f"PDFium {pdfium.PDFIUM_INFO}, pypdfium2 {pdfium.PYPDFIUM_INFO}; page shown at "
                    f"{image.width}x{image.height}; signature style '{style['name']}'")

        def fonts():
            import pdf_sign
            import signatures

            styles = ", ".join(s["name"] for s in signatures.find_styles())
            return (f"text: {pdf_sign.TEXT_FAMILY} ({pdf_sign.TEXT_FONT_PATH or 'built-in Helvetica'}); "
                    f"signature styles: {styles}")

        root.update()
        check("App starts", app_starts)
        check("Main window is shown", window_shown)
        check("Drag and drop (tkdnd)", drag_and_drop)
        check("ReportLab makes a PDF; its data files are there", reportlab_pdf)
        check("Add and remove a password (AES-256)", password)
        check("Lock a PQC vault and open it again", pqc_vault)
        check("Sign & fill: show a page, stamp a signature and text", signing)
        check("Fonts found on this computer", fonts)

    real_mainloop = tkinter.Misc.mainloop

    def run_instead_of_mainloop(widget, n=0):
        tkinter.Misc.mainloop = real_mainloop
        root = widget._root()
        try:
            run_checks(root)
        except Exception:
            checks.append({"name": "Self-test", "ok": False, "detail": traceback.format_exc()})
        try:
            root.destroy()
        except Exception:
            pass
        finish(0 if checks and all(c["ok"] for c in checks) else 1)

    tkinter.Misc.mainloop = run_instead_of_mainloop
    tkinter.mainloop = lambda n=0: run_instead_of_mainloop(tkinter._get_default_root("run the self-test"), n)


_pqc_selftest_rthook()
del _pqc_selftest_rthook
