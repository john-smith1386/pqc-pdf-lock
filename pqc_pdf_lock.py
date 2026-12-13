#!/usr/bin/env python3
"""PQC PDF Lock: add or remove a password on a PDF, or sign and fill it in.

Everything happens on this computer. No file is uploaded anywhere.

Needs:  pip install -r requirements.txt
Run:    python pqc_pdf_lock.py              (or double-click "PQC PDF Lock.bat")
        python pqc_pdf_lock.py file.pdf     (opens with that file already chosen)

Copyright (c) 2026 Novarima LLC. Free for personal and non-commercial use under the PolyForm
Noncommercial License 1.0.0 (see LICENSE); commercial use needs a license from Novarima LLC.
"""

from __future__ import annotations

import io
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from types import SimpleNamespace

from pdf_common import (
    ACCENT, ACCENT_SOFT, APP_NAME, BG, BORDER, BULLET, CARD, ERROR, FIELD_BG, MUTED, NOTE_BG, NOTE_FG, SEG_BG,
    SUCCESS, TEXT, WARN, FlatButton, PdfLockError, enable_file_drop, get_fonts, human_size, make_root, open_path,
    read_file_bytes, reveal_in_folder, shorten, suggest_output, ui_scale, write_file_atomic,
)

try:
    from pypdf import PdfReader, PdfWriter
    import cryptography  # noqa: F401  (pypdf uses it for AES-256)

    MISSING_DEPENDENCY = None
except ImportError as exc:  # shown to the person in a dialog instead
    PdfReader = PdfWriter = None
    MISSING_DEPENDENCY = exc


# --------------------------------------------------------------------------
# Password work (no UI here, so it can be tested on its own)
# --------------------------------------------------------------------------


def _open_reader(data: bytes):
    try:
        return PdfReader(io.BytesIO(data))
    except Exception as e:
        raise PdfLockError("This file couldn't be opened as a PDF. It may be damaged.") from e


def _try_password(reader, password: str) -> bool:
    try:
        return bool(reader.decrypt(password))
    except Exception as e:
        raise PdfLockError(f"This PDF uses a kind of encryption this app can't open ({e}).") from e


def inspect_pdf(path: str) -> dict:
    """Return size, page count and protection status of a PDF."""
    data = read_file_bytes(path)
    reader = _open_reader(data)
    info = {"size": len(data), "pages": None, "encrypted": bool(reader.is_encrypted), "needs_password": False}
    if info["encrypted"] and not _try_password(reader, ""):
        info["needs_password"] = True
        return info
    try:
        info["pages"] = len(reader.pages)
    except Exception as e:
        raise PdfLockError("This file couldn't be opened as a PDF. It may be damaged.") from e
    return info


def _unlocked_reader(path: str, password: str):
    reader = _open_reader(read_file_bytes(path))
    if reader.is_encrypted and not _try_password(reader, password or ""):
        if password:
            raise PdfLockError("That password isn't right.")
        raise PdfLockError("This PDF is protected. Enter its current password.")
    return reader


def _save(writer, dst: str) -> None:
    buf = io.BytesIO()
    writer.write(buf)
    write_file_atomic(dst, buf.getvalue())


def lock_pdf(src: str, dst: str, new_password: str, current_password: str = "") -> None:
    """Save a copy of src at dst that needs new_password to open (AES-256).

    If src already has a password, pass it as current_password: the old one is replaced.
    """
    if not new_password:
        raise PdfLockError("Choose a password.")
    reader = _unlocked_reader(src, current_password)
    writer = PdfWriter(clone_from=reader)
    writer.encrypt(user_password=new_password, owner_password=new_password, algorithm="AES-256")
    _save(writer, dst)


def unlock_pdf(src: str, dst: str, password: str) -> None:
    """Save a copy of src at dst with its password (and restrictions) removed."""
    reader = _unlocked_reader(src, password)
    if not reader.is_encrypted:
        raise PdfLockError("This PDF doesn't have a password, so there's nothing to remove.")
    writer = PdfWriter(clone_from=reader)
    _save(writer, dst)


def password_strength(pw: str) -> tuple[str, str]:
    if not pw:
        return "", MUTED
    kinds = sum(
        any(test(c) for c in pw)
        for test in (str.islower, str.isupper, str.isdigit, lambda c: not c.isalnum())
    )
    score = (len(pw) >= 8) + (len(pw) >= 12) + (kinds >= 2) + (kinds >= 3)
    if len(pw) < 6 or score <= 1:
        return "Weak", ERROR
    if score < 4 and len(pw) < 16:
        return "Fair", WARN
    return "Strong", SUCCESS


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------


class App:
    MODES = (("lock", "Add password"), ("unlock", "Remove password"), ("sign", "Sign & fill"))

    def __init__(self, root: tk.Tk, initial: str | None = None):
        self.root = root
        self.scale = ui_scale(root)
        self.f = get_fonts(root)
        self.content_w = self.px(470)

        self.mode = "lock"
        self.src: str | None = None
        self.info: dict | None = None
        self.dst: str | None = None
        self.custom_dst: str | None = None
        self.last_output: str | None = None
        self.worker: threading.Thread | None = None
        self.result = None
        self.editors: list = []
        self._detail = ""

        root.title(APP_NAME)
        root.configure(bg=BG)
        root.resizable(False, False)
        self._set_icon()
        self._build()
        self.dnd = enable_file_drop(root, self._on_drop, self._drop_enter, self._drop_leave)
        self._show_no_file()
        self._apply_mode()
        self.refresh_output()
        if initial:
            self.load_file(initial)
        root.bind("<Return>", lambda e: self.run())
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self._center()

    # ---- helpers ---------------------------------------------------------

    def px(self, n: float) -> int:
        return int(round(n * self.scale))

    def _center(self):
        self.root.update_idletasks()
        self._fit_to_screen()
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x = max(0, (self.root.winfo_screenwidth() - w) // 2)
        y = max(0, (self.root.winfo_screenheight() - h) // 3)
        self.root.geometry(f"+{x}+{y}")

    def _set_icon(self):
        try:
            img = tk.PhotoImage(master=self.root, width=32, height=32)
            for y in range(4, 16):  # shackle
                for x in range(4, 28):
                    d = ((x - 15.5) ** 2 + (y - 15) ** 2) ** 0.5
                    if 6 <= d <= 9.5:
                        img.put(ACCENT, to=(x, y, x + 1, y + 1))
            img.put(ACCENT, to=(5, 14, 27, 29))  # body
            img.put("#FFFFFF", to=(14, 18, 18, 22))  # keyhole
            img.put("#FFFFFF", to=(15, 21, 17, 25))
            self._icon = img
            self.root.iconphoto(True, img)
        except tk.TclError:
            pass

    def _fit_to_screen(self, _event=None):
        w, h = self.page.winfo_reqwidth(), self.page.winfo_reqheight()
        room = self.root.winfo_screenheight() - self.px(120)  # leave space for title bar and taskbar
        self.canvas.config(width=w, height=min(h, room), scrollregion=(0, 0, w, h))
        if h > room:
            self.vbar.pack(side="right", fill="y")
        else:
            self.vbar.pack_forget()
            self.canvas.yview_moveto(0)

    def _on_wheel(self, event):
        if self.vbar.winfo_ismapped():
            self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")

    @staticmethod
    def _show(widget, visible: bool):
        if visible:
            widget.grid()
        else:
            widget.grid_remove()

    def _busy(self) -> bool:
        return self.worker is not None and self.worker.is_alive()

    # ---- layout ----------------------------------------------------------

    def _build(self):
        S, f = self.px, self.f
        # The page sits in a canvas so it can scroll on short screens (e.g. a laptop at 150%).
        holder = tk.Frame(self.root, bg=BG)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar = tk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        outer = tk.Frame(self.canvas, bg=BG, padx=S(28), pady=S(22))
        self.canvas.create_window(0, 0, window=outer, anchor="nw")
        outer.bind("<Configure>", self._fit_to_screen)
        self.root.bind("<MouseWheel>", self._on_wheel)  # this window only, not the signing editor
        self.page = outer
        tk.Frame(outer, bg=BG, width=self.content_w, height=0).pack()  # fixes the width

        tk.Label(outer, text=APP_NAME, font=f.title, bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(
            outer, text="Add or remove a password, or sign and fill in a PDF. Everything happens on this "
                        "computer; nothing is uploaded.",
            font=f.sub, bg=BG, fg=MUTED, wraplength=self.content_w, justify="left",
        ).pack(anchor="w", pady=(S(2), S(16)))

        # Mode switch
        seg = tk.Frame(outer, bg=SEG_BG, padx=S(3), pady=S(3))
        seg.pack(fill="x")
        seg.columnconfigure((0, 1, 2), weight=1, uniform="seg")
        self.segs = {}
        for i, (mode, label) in enumerate(self.MODES):
            tab = tk.Label(seg, text=label, font=f.label, pady=S(7), cursor="hand2")
            tab.grid(row=0, column=i, sticky="ew")
            tab.bind("<Button-1>", lambda e, m=mode: self.set_mode(m))
            self.segs[mode] = tab

        # Card
        card = tk.Frame(outer, bg=CARD, highlightthickness=1, highlightbackground=BORDER,
                        highlightcolor=BORDER, padx=S(20), pady=S(18))
        card.pack(fill="x", pady=(S(14), 0))
        card.columnconfigure(0, weight=1)
        self.card = card
        inner_w = self.content_w - S(42)

        # File (also the drop zone)
        fsec = tk.Frame(card, bg=CARD)
        fsec.grid(row=0, column=0, sticky="ew")
        fsec.columnconfigure(0, weight=1)
        tk.Label(fsec, text="PDF file", font=f.label, bg=CARD, fg=TEXT).grid(row=0, column=0, sticky="w")
        fbox = self.fbox = tk.Frame(fsec, bg=FIELD_BG, highlightthickness=1, highlightbackground=BORDER,
                                    highlightcolor=BORDER, padx=S(12), pady=S(10), cursor="hand2")
        fbox.grid(row=1, column=0, sticky="ew", pady=(S(6), 0))
        fbox.columnconfigure(0, weight=1)
        self.namerow = tk.Frame(fbox, bg=FIELD_BG)
        self.namerow.grid(row=0, column=0, sticky="w")
        self.file_name = tk.Label(self.namerow, text="", font=f.body_bold, bg=FIELD_BG, fg=TEXT)
        self.file_name.pack(side="left")
        self.badge = tk.Label(self.namerow, text="", font=f.small_bold, padx=S(7), pady=0)
        self.file_detail = tk.Label(fbox, text="", font=f.small, bg=FIELD_BG, fg=MUTED, justify="left",
                                    wraplength=inner_w - S(110))
        self.file_detail.grid(row=1, column=0, sticky="w", pady=(S(2), 0))
        FlatButton(fbox, "Choose…", self.choose_file, kind="secondary", font=f.body,
                   padx=S(12), pady=S(4)).grid(row=0, column=1, rowspan=2, padx=(S(10), 0))
        for w in (fbox, self.namerow, self.file_name, self.file_detail):
            w.bind("<Button-1>", lambda e: self.choose_file())

        # Situation-specific note (e.g. "this PDF has no password")
        self.context = tk.Label(card, text="", font=f.small, bg=CARD, fg=MUTED, justify="left", wraplength=inner_w)
        self.context.grid(row=1, column=0, sticky="w", pady=(S(8), 0))

        # Password fields
        self.current = self._password_field(card, "Current password", inner_w)
        self.current.frame.grid(row=2, column=0, sticky="ew", pady=(S(16), 0))
        self.new = self._password_field(card, "New password", inner_w)
        self.new.frame.grid(row=3, column=0, sticky="ew", pady=(S(16), 0))
        self.confirm = self._password_field(card, "Confirm new password", inner_w)
        self.confirm.frame.grid(row=4, column=0, sticky="ew", pady=(S(12), 0))
        self.new.var.trace_add("write", self._on_password_typed)
        self.confirm.var.trace_add("write", self._on_password_typed)

        self.show_var = tk.BooleanVar(value=False)
        self.show_cb = tk.Checkbutton(
            card, text="Show passwords", variable=self.show_var, command=self._toggle_show,
            font=f.small, bg=CARD, fg=TEXT, activebackground=CARD, selectcolor=CARD,
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.show_cb.grid(row=5, column=0, sticky="w", pady=(S(10), 0))

        self.note = tk.Label(
            card, text="Keep this password somewhere safe. If it's forgotten, there's no way to open "
                       "the locked file again.",
            font=f.small, bg=NOTE_BG, fg=NOTE_FG, justify="left", wraplength=inner_w - S(20),
            padx=S(10), pady=S(7), anchor="w",
        )
        self.note.grid(row=6, column=0, sticky="ew", pady=(S(12), 0))

        self.divider = tk.Frame(card, bg=BORDER, height=1)
        self.divider.grid(row=7, column=0, sticky="ew", pady=(S(18), 0))

        # Output
        osec = self.osec = tk.Frame(card, bg=CARD)
        osec.grid(row=8, column=0, sticky="ew", pady=(S(16), 0))
        osec.columnconfigure(0, weight=1)
        tk.Label(osec, text="Save as", font=f.label, bg=CARD, fg=TEXT).grid(row=0, column=0, sticky="w")
        obox = tk.Frame(osec, bg=FIELD_BG, highlightthickness=1, highlightbackground=BORDER,
                        highlightcolor=BORDER, padx=S(12), pady=S(10))
        obox.grid(row=1, column=0, sticky="ew", pady=(S(6), 0))
        obox.columnconfigure(0, weight=1)
        self.out_name = tk.Label(obox, text="", font=f.body_bold, bg=FIELD_BG, fg=TEXT, anchor="w")
        self.out_name.grid(row=0, column=0, sticky="w")
        self.out_dir = tk.Label(obox, text="", font=f.small, bg=FIELD_BG, fg=MUTED, anchor="w")
        self.out_dir.grid(row=1, column=0, sticky="w", pady=(S(2), 0))
        self.change_btn = FlatButton(obox, "Change…", self.choose_output, kind="secondary", font=f.body,
                                     padx=S(12), pady=S(4))
        self.change_btn.grid(row=0, column=1, rowspan=2, padx=(S(10), 0))
        self.replace_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            osec, text="Replace the original file instead", variable=self.replace_var,
            command=self.refresh_output, font=f.small, bg=CARD, fg=TEXT, activebackground=CARD,
            selectcolor=CARD, highlightthickness=0, bd=0, cursor="hand2",
        ).grid(row=2, column=0, sticky="w", pady=(S(8), 0))

        # Action + status
        self.action = FlatButton(outer, "Lock PDF", self.run, kind="primary", font=f.button, pady=S(10))
        self.action.pack(fill="x", pady=(S(16), 0))
        status_row = tk.Frame(outer, bg=BG)
        status_row.pack(fill="x", pady=(S(10), 0))
        self.status = tk.Label(status_row, text="", font=f.body, bg=BG, fg=MUTED, justify="left",
                               anchor="w", wraplength=self.content_w)
        self.status.pack(side="left", anchor="w")
        self.links = tk.Frame(status_row, bg=BG)
        for text, cmd in (("Show in folder", lambda: reveal_in_folder(self.last_output)),
                          ("Open", lambda: open_path(self.last_output))):
            link = tk.Label(self.links, text=text, font=f.link, bg=BG, fg=ACCENT, cursor="hand2")
            link.pack(side="right", padx=(S(12), 0))
            link.bind("<Button-1>", lambda e, c=cmd: c())

    def _password_field(self, parent, label, width):
        S = self.px
        frame = tk.Frame(parent, bg=CARD)
        frame.columnconfigure(0, weight=1)
        head = tk.Frame(frame, bg=CARD)
        head.grid(row=0, column=0, sticky="ew")
        tk.Label(head, text=label, font=self.f.label, bg=CARD, fg=TEXT).pack(side="left")
        side = tk.Label(head, text="", font=self.f.small_bold, bg=CARD, fg=MUTED)
        side.pack(side="right")
        # Tk treats a frame as focused while its child entry is, so highlightcolor is the focus border.
        box = tk.Frame(frame, bg=FIELD_BG, highlightthickness=1, highlightbackground=BORDER,
                       highlightcolor=ACCENT, cursor="xterm")
        box.grid(row=1, column=0, sticky="ew", pady=(S(6), 0))
        var = tk.StringVar()
        entry = tk.Entry(box, textvariable=var, show=BULLET, font=self.f.entry, relief="flat", bd=0,
                         bg=FIELD_BG, fg=TEXT, insertbackground=TEXT, highlightthickness=0)
        entry.pack(fill="x", padx=S(10), pady=S(7))
        box.bind("<Button-1>", lambda e: entry.focus_set())
        hint = tk.Label(frame, text="", font=self.f.small, bg=CARD, fg=MUTED, justify="left", wraplength=width)
        hint.grid(row=2, column=0, sticky="w", pady=(S(4), 0))
        hint.grid_remove()
        return SimpleNamespace(frame=frame, var=var, entry=entry, side=side, hint=hint)

    # ---- dropping files --------------------------------------------------

    def _file_box_widgets(self):
        return self.fbox, self.namerow, self.file_name, self.file_detail

    def _drop_enter(self):
        for w in self._file_box_widgets():
            w.config(bg=ACCENT_SOFT)
        self.fbox.config(highlightbackground=ACCENT)
        self.file_detail.config(text="Release to open this PDF", fg=ACCENT)

    def _drop_leave(self):
        for w in self._file_box_widgets():
            w.config(bg=FIELD_BG)
        self.fbox.config(highlightbackground=BORDER)
        self.file_detail.config(text=self._detail, fg=MUTED)

    def _on_drop(self, paths, _x=0, _y=0):
        if self._busy():
            return
        pdfs = [p for p in paths if p.lower().endswith(".pdf")]
        if not pdfs:
            self.set_status("That isn't a PDF. Drop a file whose name ends in .pdf.", ERROR)
            return
        self.root.lift()
        self.load_file(pdfs[0])
        if self.src != os.path.abspath(pdfs[0]):
            return  # it couldn't be opened; load_file said why
        if len(pdfs) > 1:
            self.set_status(f"Opened the first of the {len(pdfs)} PDFs you dropped.", MUTED)
        if self.mode == "sign" and not self.info["needs_password"]:
            self.open_editor()  # in Sign & fill, dropping a PDF goes straight to the editor

    # ---- state -----------------------------------------------------------

    def set_mode(self, mode: str):
        if self._busy() or mode == self.mode:
            return
        self.mode = mode
        self.custom_dst = None
        self._apply_mode()
        self.refresh_output()
        self.set_status("")

    def _apply_mode(self):
        mode = self.mode
        lock, sign = mode == "lock", mode == "sign"
        for m, tab in self.segs.items():
            active = m == mode
            tab.config(bg=CARD if active else SEG_BG, fg=TEXT if active else MUTED)

        info = self.info
        encrypted = bool(info and info["encrypted"])
        needs_pw = bool(info and info["needs_password"])
        show_current = needs_pw or (mode == "unlock" and info is None)
        self._show(self.current.frame, show_current)
        for w in (self.new.frame, self.confirm.frame, self.note):
            self._show(w, lock)
        self._show(self.show_cb, lock or show_current)
        for w in (self.divider, self.osec):
            self._show(w, not sign)

        note = ""
        if sign and needs_pw:
            note = "This PDF is protected. Enter its password to open it; the signed copy keeps the same password."
        elif sign:
            note = ("Drop your signature, initials, the date or any text onto the pages, then save a signed copy. "
                    "The original isn't changed.")
        elif info and lock and needs_pw:
            note = "This PDF already has a password. Enter it, then choose the new one."
        elif info and lock and encrypted:
            note = "This PDF has editing or printing restrictions but no open password. Locking replaces them."
        elif info and not lock and not encrypted:
            note = "This PDF doesn't have a password, so there's nothing to remove."
        elif info and not lock and not needs_pw:
            note = "This PDF opens without a password. Unlocking removes its editing and printing restrictions."
        self.context.config(text=note)
        self._show(self.context, bool(note))

        self.action.config(text={"lock": "Lock PDF", "unlock": "Unlock PDF", "sign": "Open the signing editor"}[mode])
        self.action.set_enabled(not self._busy() and not (mode == "unlock" and info is not None and not encrypted))

    def _show_no_file(self):
        self.file_name.config(text="No file chosen")
        self.badge.pack_forget()
        self._detail = ("Drop a PDF here, or click to choose one." if self.dnd
                        else "Click to choose the PDF you want to work with.")
        self.file_detail.config(text=self._detail)

    def load_file(self, path: str, keep_status: bool = False):
        path = os.path.abspath(path.strip().strip('"'))
        try:
            info = inspect_pdf(path)
        except PdfLockError as e:
            self.set_status(str(e), ERROR)
            return
        self.src, self.info, self.custom_dst = path, info, None
        self.file_name.config(text=shorten(os.path.basename(path), 38))

        if info["needs_password"]:
            badge = ("Password protected", "#FEF3C7", "#92400E")
        elif info["encrypted"]:
            badge = ("Restrictions only", "#E0E7FF", "#3730A3")
        else:
            badge = ("No password", "#E9ECF2", "#4B5563")
        self.badge.config(text=badge[0], bg=badge[1], fg=badge[2])
        self.badge.pack(side="left", padx=(self.px(8), 0))

        parts = []
        if info["pages"] is not None:
            parts.append(f"{info['pages']} page{'s' if info['pages'] != 1 else ''}")
        parts.append(human_size(info["size"]))
        self._detail = "  ·  ".join(parts) + "\n" + shorten(os.path.dirname(path), 46)
        self.file_detail.config(text=self._detail, fg=MUTED)

        for field in (self.current, self.new, self.confirm):
            field.var.set("")
        if self.mode != "sign":  # pick the useful one: protected PDFs open in Remove, others in Add
            self.mode = "unlock" if info["encrypted"] else "lock"
        self._apply_mode()
        self.refresh_output()
        if not keep_status:
            self.set_status("")
        for field in (self.current, self.new):
            if field.frame.grid_info():
                field.entry.focus_set()
                break

    def refresh_output(self):
        if not self.src:
            self.dst = None
            self.out_name.config(text="—")
            self.out_dir.config(text="Choose a PDF first")
            self.change_btn.set_enabled(False)
            return
        replace = self.replace_var.get()
        if replace:
            self.dst = self.src
        elif self.custom_dst:
            self.dst = self.custom_dst
        else:
            self.dst = suggest_output(self.src, "lock" if self.mode == "sign" else self.mode)
        self.out_name.config(text=shorten(os.path.basename(self.dst), 44))
        where = shorten(os.path.dirname(self.dst), 52)
        self.out_dir.config(text="Overwrites the original file" if replace else f"in {where}")
        self.change_btn.set_enabled(not replace)

    def set_status(self, text: str, color: str = MUTED, links: bool = False):
        self.status.config(text=text, fg=color,
                           wraplength=self.content_w - (self.px(170) if links else 0))
        if links:
            self.links.pack(side="right", anchor="n")
        else:
            self.links.pack_forget()

    def _on_password_typed(self, *_):
        new, confirm = self.new.var.get(), self.confirm.var.get()
        label, color = password_strength(new)
        self.new.side.config(text=label, fg=color)
        hint, color = "", MUTED
        if confirm and confirm == new:
            hint, color = "Passwords match", SUCCESS
        elif confirm and not new.startswith(confirm):
            hint, color = "Passwords don't match", ERROR
        self.confirm.hint.config(text=hint, fg=color)
        self._show(self.confirm.hint, bool(hint))

    def _toggle_show(self):
        char = "" if self.show_var.get() else BULLET
        for field in (self.current, self.new, self.confirm):
            field.entry.config(show=char)

    # ---- actions ---------------------------------------------------------

    def choose_file(self):
        if self._busy():
            return
        start = os.path.dirname(self.src) if self.src else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose a PDF", initialdir=start,
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        if path:
            self.load_file(path)

    def choose_output(self):
        if not self.src or self.replace_var.get() or self._busy():
            return
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Save as", defaultextension=".pdf",
            initialdir=os.path.dirname(self.dst), initialfile=os.path.basename(self.dst),
            filetypes=[("PDF files", "*.pdf")],
        )
        if path:
            self.custom_dst = os.path.abspath(path)
            self.refresh_output()

    def run(self):
        if self._busy():
            return
        if not self.src or not self.info:
            self.set_status("Choose a PDF first.", ERROR)
            return
        if self.mode == "sign":
            self.open_editor()
            return
        lock = self.mode == "lock"
        current = self.current.var.get() if self.info["needs_password"] else ""
        new = self.new.var.get()

        if self.info["needs_password"] and not current:
            self.set_status("Enter the PDF's current password.", ERROR)
            self.current.entry.focus_set()
            return
        if lock:
            if not new:
                self.set_status("Enter a new password.", ERROR)
                self.new.entry.focus_set()
                return
            if new != self.confirm.var.get():
                self.set_status("The two new passwords don't match.", ERROR)
                self.confirm.entry.focus_set()
                return
        elif not self.info["encrypted"]:
            self.set_status("This PDF doesn't have a password, so there's nothing to remove.", ERROR)
            return

        src, dst = self.src, self.dst
        replacing = os.path.normcase(os.path.abspath(dst)) == os.path.normcase(src)
        if replacing:
            name = os.path.basename(src)
            msg = (f"Replace {name} with a password-protected version?\n\nIf the password is forgotten, "
                   "the file can't be opened again." if lock
                   else f"Replace {name} with a version that has no password?")
            if not messagebox.askyesno(APP_NAME, msg, icon="warning", parent=self.root):
                return

        def work():
            try:
                if lock:
                    lock_pdf(src, dst, new, current)
                else:
                    unlock_pdf(src, dst, current)
                self.result = ("ok", dst, replacing, lock)
            except PdfLockError as e:
                self.result = ("error", str(e), replacing, lock)
            except Exception as e:  # unexpected: still tell the person something useful
                self.result = ("error", f"Something went wrong: {e}", replacing, lock)

        self.result = None
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.action.config(text="Locking…" if lock else "Unlocking…")
        self.action.set_enabled(False)
        self.set_status("")
        self.root.after(60, self._poll)

    def _poll(self):
        if self._busy():
            self.root.after(60, self._poll)
            return
        kind, value, replacing, lock = self.result
        if kind == "ok":
            for field in (self.current, self.new, self.confirm):
                field.var.set("")
            self.last_output = value
            verb = "Locked" if lock else "Unlocked"
            message = f"{verb}. Saved as {shorten(os.path.basename(value), 40)}"
            if replacing:
                self.replace_var.set(False)
                self.load_file(value, keep_status=True)
            else:
                self.custom_dst = None
                self._apply_mode()
                self.refresh_output()
            self.set_status(message, SUCCESS, links=True)
        else:
            self._apply_mode()
            self.set_status(value, ERROR)
            if "password isn't right" in value:
                self.current.entry.focus_set()
                self.current.entry.select_range(0, "end")

    # ---- signing ---------------------------------------------------------

    def open_editor(self):
        needs_pw = self.info["needs_password"]
        password = self.current.var.get() if needs_pw else ""
        if needs_pw and not password:
            self.set_status("Enter the PDF's password to open it for signing.", ERROR)
            self.current.entry.focus_set()
            return
        try:
            import pdf_sign
        except ImportError as e:
            if e.name in ("pypdfium2", "reportlab", "PIL"):
                self.set_status("Signing needs a few more libraries. Run: python -m pip install -r requirements.txt",
                                ERROR)
                return
            raise
        try:
            doc, _ = pdf_sign.open_for_signing(self.src, password)
        except PdfLockError as e:
            self.set_status(str(e), ERROR)
            if "password isn't right" in str(e):
                self.current.entry.focus_set()
                self.current.entry.select_range(0, "end")
            return
        editor = pdf_sign.SignEditor(self.root, self.src, password, doc, needs_password=needs_pw,
                                     on_protect=self.protect_file, on_close=self._editor_closed)
        self.editors.append(editor)
        self.current.var.set("")
        self.set_status(f"Opened {shorten(os.path.basename(self.src), 40)} in the signing editor.", MUTED)

    def _editor_closed(self, editor):
        if editor in self.editors:
            self.editors.remove(editor)

    def protect_file(self, path: str):
        """Called from the editor: bring the signed copy here so a password can be added."""
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.replace_var.set(False)
        self.load_file(path)
        if self.info and not self.info["encrypted"]:
            self.set_mode("lock")
            self.set_status("Choose a password for the signed copy.", MUTED)
            self.new.entry.focus_set()

    def quit(self):
        if any(e.dirty for e in self.editors) and not messagebox.askyesno(
                APP_NAME, "The signing editor has changes that haven't been saved. Close anyway?",
                icon="warning", parent=self.root):
            return
        self.root.destroy()


def main():
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Novarima.PQCPDFLock")
        except Exception:
            pass
    root = make_root()
    if MISSING_DEPENDENCY is not None:
        root.withdraw()
        messagebox.showerror(
            APP_NAME,
            f"{APP_NAME} needs a few Python libraries. Run this once, then open the app again:\n\n"
            f"python -m pip install -r requirements.txt\n\n(Missing: {MISSING_DEPENDENCY.name})",
        )
        root.destroy()
        return
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
