#!/usr/bin/env python3
"""PQC PDF Lock: add or remove a password on a PDF, lock it in a PQC vault, or sign and fill it in.

Everything happens on this computer. No file is uploaded anywhere.

Needs:  pip install -r requirements.txt
Run:    python pqc_pdf_lock.py              (or double-click "PQC PDF Lock.bat")
        python pqc_pdf_lock.py file.pdf     (opens with that file, or a .pqcvault, already chosen)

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

import passphrase
from pdf_common import (
    ACCENT, ACCENT_RING, ACCENT_SOFT, APP_NAME, BG, BORDER, BORDER_STRONG, BULLET, CARD, ERROR, FIELD_BG, MUTED,
    SUCCESS, TEXT, VAULT_SUFFIX, WARN, PdfLockError, enable_file_drop, get_fonts, human_size, load_settings,
    make_root, match_title_bar, open_path, read_file_bytes, reveal_in_folder, save_settings, shorten,
    suggest_output, ui_scale, write_file_atomic,
)

try:
    from pypdf import PdfReader, PdfWriter
    import cryptography  # noqa: F401  (pypdf uses it for AES-256)
    import vault
    import widgets as W  # the window's drawn widgets (needs Pillow)

    MISSING_DEPENDENCY = None
except ImportError as exc:  # shown to the person in a dialog instead
    PdfReader = PdfWriter = vault = W = None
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


def _inspect_pdf_data(data: bytes) -> dict:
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


def inspect_pdf(path: str) -> dict:
    """Return size, page count and protection status of a PDF."""
    return _inspect_pdf_data(read_file_bytes(path))


def inspect_file(path: str) -> dict:
    """Like inspect_pdf, but also knows PQC vaults: for those, info["vault"] is True."""
    data = read_file_bytes(path)
    if vault.is_vault(data):
        header = vault.read_header(data)
        return {"size": len(data), "pages": None, "encrypted": True, "needs_password": True,
                "vault": True, "kdf": header.params}
    return _inspect_pdf_data(data)


def _unlocked(path: str, password: str):
    """Open a PDF, or the PDF inside a vault, with its password. Returns (reader, pdf_bytes, from_vault)."""
    data = read_file_bytes(path)
    from_vault = vault.is_vault(data)
    if from_vault:
        if not password:
            raise PdfLockError("This vault is locked. Enter its passphrase.")
        data = vault.unseal(data, password)
        password = ""  # the PDF inside has no password of its own
    reader = _open_reader(data)
    if reader.is_encrypted and not _try_password(reader, password or ""):
        if from_vault:
            raise PdfLockError("The PDF inside this vault has a password of its own, which this app can't open.")
        if password:
            raise PdfLockError("That password isn't right.")
        raise PdfLockError("This PDF is protected. Enter its current password.")
    return reader, data, from_vault


def _decrypted_bytes(reader, data: bytes) -> bytes:
    """The PDF without any password or restrictions. One that has none comes back byte for byte."""
    if not reader.is_encrypted:
        return data
    buf = io.BytesIO()
    PdfWriter(clone_from=reader).write(buf)
    return buf.getvalue()


def _save(writer, dst: str) -> None:
    buf = io.BytesIO()
    writer.write(buf)
    write_file_atomic(dst, buf.getvalue())


def lock_pdf(src: str, dst: str, new_password: str, current_password: str = "") -> None:
    """Save a copy of src at dst that needs new_password to open (AES-256).

    If src already has a password, pass it as current_password: the old one is replaced. src may also
    be a vault (current_password is then its passphrase): the copy is a normal password-protected PDF.
    """
    if not new_password:
        raise PdfLockError("Choose a password.")
    reader, _, _ = _unlocked(src, current_password)
    writer = PdfWriter(clone_from=reader)
    writer.encrypt(user_password=new_password, owner_password=new_password, algorithm="AES-256")
    _save(writer, dst)


def seal_pdf(src: str, dst: str, new_passphrase: str, current_password: str = "",
             params: vault.KdfParams | None = None) -> None:
    """Save src at dst as a PQC vault that needs new_passphrase to open (Argon2id + AES-256-GCM).

    Any password or restrictions src has are taken off first, so the passphrase is the only lock.
    src may itself be a vault: that's how a vault's passphrase is changed.
    """
    if not new_passphrase:
        raise PdfLockError("Choose a passphrase.")
    reader, data, _ = _unlocked(src, current_password)
    sealed = vault.seal(_decrypted_bytes(reader, data), new_passphrase, params or vault.DEFAULT_PARAMS)
    write_file_atomic(dst, sealed)


def unlock_pdf(src: str, dst: str, password: str) -> None:
    """Save a copy of src at dst with its password (and restrictions) removed.

    For a vault, password is its passphrase and the PDF inside is saved exactly as it was locked.
    """
    reader, data, from_vault = _unlocked(src, password)
    if from_vault:
        write_file_atomic(dst, _decrypted_bytes(reader, data))
        return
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

STANDARD_NOTE = "Keep this password somewhere safe. If it's forgotten, there's no way to open the locked file again."
STRENGTH_LEVELS = {"Weak": 1, "Fair": 2, "Strong": 3}  # bars lit in the meter under the new password
PDF_TILE = ("file-text", "#DC2626", "#FDECEC")  # icon, its color, the tile's color
VAULT_TILE = ("shield-check", ACCENT, ACCENT_SOFT)


def vault_note() -> str:
    mb = vault.DEFAULT_PARAMS.memory_kib // 1024 if vault else 512
    return (f"Every guess at the passphrase takes {mb} MB of memory, so cracking it is slow and costly. "
            "If you forget it, nobody can open the vault.")


class App:
    MODES = (("lock", "Lock", "lock"), ("unlock", "Unlock", "unlock"), ("sign", "Sign & fill", "pen"))
    DROP_TEXT = {  # the drop zone's words for each tab, before a file is chosen
        "lock": ("Drop a PDF here to lock it", "Or a PQC vault, to change its passphrase"),
        "unlock": ("Drop a locked PDF or vault here", "Takes a password off, or opens a PQC vault"),
        "sign": ("Drop a PDF here to sign it", "Add your signature, initials, the date or any text"),
    }

    def __init__(self, root: tk.Tk, initial: str | None = None):
        self.root = root
        self.scale = ui_scale(root)
        self.f = get_fonts(root)
        self.content_w = self.px(480)
        self.inner_w = self.content_w - self.px(40)  # inside the options card

        self.mode = "lock"
        self.src: str | None = None
        self.info: dict | None = None
        self.dst: str | None = None
        self.custom_dst: str | None = None
        self.last_output: str | None = None
        self.worker: threading.Thread | None = None
        self.result = None
        self.editors: list = []
        self.dnd = False
        self._detail = ""
        self._auto_shown = False  # passwords were shown by Suggest, not by the person
        self._suggested = ""
        self._dragging = False  # a file is being dragged over the window
        self._drop_hover = False
        self.lock_type = load_settings().get("lock_type")
        if self.lock_type not in ("standard", "vault"):
            self.lock_type = "standard"

        root.title(APP_NAME)
        root.configure(bg=BG)
        root.resizable(False, False)
        self._set_icon()
        self._build()
        self.dnd = enable_file_drop(root, self._on_drop, self._drop_enter, self._drop_leave)
        self._apply_mode()
        self.refresh_output()
        if initial:
            self.load_file(initial)
        root.bind("<Return>", lambda e: self.run())
        root.bind("<Control-o>", lambda e: self.choose_file())
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self._center()
        match_title_bar(root, BG)

    # ---- helpers ---------------------------------------------------------

    def px(self, n: float) -> int:
        return int(round(n * self.scale))

    def _center(self):
        self.root.update_idletasks()
        self._fit_to_screen()
        self.root.update_idletasks()
        w = self.root.winfo_reqwidth()
        tall = min(self.px(880), self.root.winfo_screenheight() - self.px(120))  # its height with a file chosen
        x = max(0, (self.root.winfo_screenwidth() - w) // 2)
        y = max(0, (self.root.winfo_screenheight() - tall) // 3)
        self.root.geometry(f"+{x}+{y}")

    def _set_icon(self):
        if sys.platform == "win32" and os.path.exists(W.ICON_FILE):
            try:
                self.root.iconbitmap(default=W.ICON_FILE)  # sharp at every size, in every window
                return
            except tk.TclError:
                pass
        if sys.platform == "darwin" and getattr(sys, "frozen", False):
            return  # the app's own icon is already in the Dock
        try:
            self._icon = W.app_logo(self.root, 64)
            self.root.iconphoto(True, self._icon)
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
        self.root.after_idle(self._keep_on_screen)

    def _keep_on_screen(self):
        """When the window grows (say, a file was chosen), move it up if its bottom would be off the screen."""
        try:
            geometry = self.root.geometry()  # "WxH+X+Y", the position of the window's frame
            _, x, y = geometry.split("+")
            x, y = int(x), int(y)
            bottom = self.root.winfo_rooty() + self.root.winfo_height()
        except (tk.TclError, ValueError):
            return
        limit = self.root.winfo_screenheight() - self.px(56)  # above the taskbar
        if bottom > limit:
            self.root.geometry(f"+{x}+{max(0, y - (bottom - limit))}")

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
        self.vbar = W.ScrollBar(holder, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        page = tk.Frame(self.canvas, bg=BG, padx=S(24), pady=S(20))
        self.canvas.create_window(0, 0, window=page, anchor="nw")
        page.bind("<Configure>", self._fit_to_screen)
        self.root.bind("<MouseWheel>", self._on_wheel)  # this window only, not the signing editor
        self.page = page
        page.columnconfigure(0, weight=1)
        tk.Frame(page, bg=BG, width=self.content_w, height=0).grid(row=9, column=0)  # fixes the width

        # The app's icon, its name and what it does
        head = tk.Frame(page, bg=BG)
        head.grid(row=0, column=0, sticky="ew")
        self._logo = W.app_logo(self.root, S(44))
        tk.Label(head, image=self._logo, bg=BG, bd=0).pack(side="left", padx=(0, S(12)))
        names = tk.Frame(head, bg=BG)
        names.pack(side="left")
        tk.Label(names, text=APP_NAME, font=f.title, bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(names, text="Lock, unlock and sign PDFs. Nothing leaves this computer.", font=f.small,
                 bg=BG, fg=MUTED).pack(anchor="w")

        # What to do
        self.tabs = W.Segmented(page, self.MODES, self.set_mode, width=self.content_w, font=f.label)
        self.tabs.grid(row=1, column=0, sticky="ew", pady=(S(16), 0))

        # The file: a drop zone until one is chosen, then a card about it
        self.drop_zone = self._build_drop_zone(page)
        self.drop_zone.grid(row=2, column=0, sticky="ew", pady=(S(12), 0))
        self.file_card = self._build_file_card(page)
        self.file_card.grid(row=2, column=0, sticky="ew", pady=(S(12), 0))

        # What to do with it
        self.opts = W.RoundBox(page, fill=CARD, border=BORDER, radius=S(14), width=self.content_w)
        self.opts.grid(row=3, column=0, sticky="ew", pady=(S(12), 0))
        self._opts_pad = (S(20), S(16))
        self._opts_plain = False
        body = self.opts.body(*self._opts_pad)
        body.columnconfigure(0, weight=1)
        w = self.inner_w
        self.context = W.Callout(body, width=w, kind="info")  # e.g. "this PDF has no password"
        self.context_btn = W.Button(self.context.actions, "", lambda: self.set_mode(self._context_goto),
                                    kind="link", font=f.small_bold, padx=S(8), pady=S(3), icon_size=S(15))
        self.context_btn.pack(side="left")
        self._context_goto = None
        self.current = self._password_field(body, "Current password", w)
        self.lock_sec = self._build_lock_type(body, w)
        self.new = self._password_field(body, "New password", w, meter=True)
        self.confirm = self._password_field(body, "Confirm new password", w, match=True)
        self.note = W.Callout(body, width=w, kind="note", text=STANDARD_NOTE)
        self.osec = self._build_output(body, w)
        # Each row, with the space above it when another row is shown above it
        self._rows = [(self.context, 0), (self.current.frame, S(16)), (self.lock_sec, S(16)),
                      (self.new.frame, S(16)), (self.confirm.frame, S(12)), (self.note, S(14)), (self.osec, S(18))]
        for i, (widget, _gap) in enumerate(self._rows):
            widget.grid(row=i, column=0, sticky="ew")
        self.new.var.trace_add("write", self._on_password_typed)
        self.confirm.var.trace_add("write", self._on_password_typed)
        self.show_var = tk.BooleanVar(value=False)
        self.suggest_link = W.Button(self.new.side, "Suggest a strong passphrase", self.suggest_passphrase,
                                     kind="link", font=f.small_bold, padx=S(7), pady=S(2), icon="sparkle",
                                     icon_size=S(14))
        self.suggest_link.pack(side="right")

        # Go
        self.action = W.Button(page, "Lock PDF", self.run, kind="primary", font=f.button, pady=S(11), icon="lock",
                               icon_size=S(18), radius=S(10))
        self.action.grid(row=4, column=0, sticky="ew", pady=(S(14), 0))

        # What happened, with links to the saved file
        self.banner = W.Callout(page, width=self.content_w, kind="info", font=f.body)
        self.banner.grid(row=5, column=0, sticky="ew", pady=(S(12), 0))
        self.banner.grid_remove()
        link = dict(kind="link", font=f.small_bold, padx=S(8), pady=S(3), icon_size=S(15))
        self.open_link = W.Button(self.banner.actions, "Open", lambda: open_path(self.last_output),
                                  icon="external", **link)
        self.show_link = W.Button(self.banner.actions, "Show in folder", lambda: reveal_in_folder(self.last_output),
                                  icon="folder", **link)

    def _build_drop_zone(self, parent):
        S, f = self.px, self.f
        zone = W.RoundBox(parent, fill=CARD, border=BORDER_STRONG, radius=S(14), dash=(S(7), S(5)),
                          width=self.content_w, cursor="hand2")
        body = zone.body(padx=S(20), pady=S(28))
        body.columnconfigure(0, weight=1)
        self.drop_icon = tk.Label(body, bd=0, bg=CARD)
        self.drop_icon.grid(row=0, column=0)
        self.drop_title = tk.Label(body, text="", font=f.heading, bg=CARD, fg=TEXT)
        self.drop_title.grid(row=1, column=0, pady=(S(12), 0))
        self.drop_sub = tk.Label(body, text="", font=f.small, bg=CARD, fg=MUTED)
        self.drop_sub.grid(row=2, column=0, pady=(S(3), 0))
        self.choose_btn = W.Button(body, "Choose a file", self.choose_file, kind="secondary", font=f.body_bold,
                                   padx=S(16), pady=S(6))
        self.choose_btn.grid(row=3, column=0, pady=(S(16), 0))
        W.bind_tree(zone, "<Button-1>", lambda e: self.choose_file())
        W.bind_tree(zone, "<Enter>", lambda e: self._set_drop_hover(True))
        W.bind_tree(zone, "<Leave>", lambda e: self._set_drop_hover(False))
        return zone

    def _build_file_card(self, parent):
        S, f = self.px, self.f
        card = W.RoundBox(parent, fill=CARD, border=BORDER, radius=S(14), width=self.content_w)
        body = card.body(padx=S(16), pady=S(13))
        body.columnconfigure(1, weight=1)
        self.file_icon = tk.Label(body, bd=0, bg=CARD)
        self.file_icon.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, S(12)))
        self.namerow = tk.Frame(body, bg=CARD)
        self.namerow.grid(row=0, column=1, sticky="w")
        self.file_name = tk.Label(self.namerow, text="", font=f.body_bold, bg=CARD, fg=TEXT, bd=0, padx=0)
        self.file_name.pack(side="left")
        self.badge = W.Badge(self.namerow)
        self.badge.pack(side="left", padx=(S(8), 0))
        self.file_detail = tk.Label(body, text="", font=f.small, bg=CARD, fg=MUTED, justify="left", anchor="w",
                                    bd=0, padx=0)
        self.file_detail.grid(row=1, column=1, sticky="w", pady=(S(2), 0))
        self.change_file_btn = W.Button(body, "Change", self.choose_file, kind="secondary", font=f.body,
                                        padx=S(12), pady=S(4))
        self.change_file_btn.grid(row=0, column=2, rowspan=2, sticky="e", padx=(S(10), 0))
        W.Tooltip(self.change_file_btn, "Choose another file (Ctrl+O)")
        # room for the name and details: the card, less its padding, the icon and the button
        self._file_text_w = (self.content_w - 2 * S(16) - S(40) - S(12) - S(10)
                             - self.change_file_btn.winfo_reqwidth())
        return card

    def _build_lock_type(self, parent, width):
        """Two cards to pick from: a standard PDF password, or a PQC vault."""
        S, f = self.px, self.f
        sec = tk.Frame(parent, bg=CARD)
        sec.columnconfigure((0, 1), weight=1, uniform="lock")
        tk.Label(sec, text="Lock type", font=f.label, bg=CARD, fg=TEXT, bd=0, padx=0).grid(
            row=0, column=0, columnspan=2, sticky="w")
        gap, self._radio_size = S(10), S(18)
        text_w = (width - gap) // 2 - 2 * S(14) - self._radio_size - S(10)
        self.lock_cards = {}
        choices = (("standard", "Standard password", "Opens in any PDF reader"),
                   ("vault", "PQC vault", "Far harder to crack. Opens only in PQC PDF Lock"))
        for i, (kind, title, desc) in enumerate(choices):
            box = W.RoundBox(sec, fill=CARD, border=BORDER, radius=S(10), cursor="hand2")
            box.grid(row=1, column=i, sticky="nsew", pady=(S(8), 0), padx=(0, gap // 2) if i == 0 else (gap // 2, 0))
            tk.Canvas.configure(box, takefocus=1)
            inner = box.body(padx=S(14), pady=S(12))
            inner.columnconfigure(1, weight=1)
            dot = tk.Label(inner, bd=0, bg=CARD, cursor="hand2")
            dot.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, S(10)), pady=(S(2), 0))
            tk.Label(inner, text=title, font=f.body_bold, bg=CARD, fg=TEXT, anchor="w",
                     cursor="hand2").grid(row=0, column=1, sticky="w")
            tk.Label(inner, text=desc, font=f.small, bg=CARD, fg=MUTED, anchor="w", justify="left", bd=0, padx=0,
                     wraplength=text_w, cursor="hand2").grid(row=1, column=1, sticky="w", pady=(S(2), 0))
            card = SimpleNamespace(box=box, dot=dot, hover=False, focus=False)
            W.bind_tree(box, "<Button-1>", lambda e, k=kind: self.set_lock_type(k))
            W.bind_tree(box, "<Enter>", lambda e, c=card: self._lock_card_state(c, hover=True))
            W.bind_tree(box, "<Leave>", lambda e, c=card: self._lock_card_state(c, hover=False))
            box.bind("<FocusIn>", lambda e, c=card: self._lock_card_state(c, focus=True))
            box.bind("<FocusOut>", lambda e, c=card: self._lock_card_state(c, focus=False))
            box.bind("<space>", lambda e, k=kind: self.set_lock_type(k))
            self.lock_cards[kind] = card
        return sec

    def _lock_card_state(self, card, **states):
        for name, value in states.items():
            setattr(card, name, value)
        self._paint_lock_cards()

    def _paint_lock_cards(self):
        thin, thick = max(1, round(self.scale)), max(2, round(2 * self.scale))
        for kind, c in self.lock_cards.items():
            on = kind == self.lock_type
            if on:
                fill, border, bw = ACCENT_SOFT, ACCENT, thick
            elif c.focus:
                fill, border, bw = CARD, ACCENT_RING, thick
            elif c.hover:
                fill, border, bw = "#FBFBFE", BORDER_STRONG, thin
            else:
                fill, border, bw = CARD, BORDER, thin
            c.box.set_style(fill=fill, border=border, border_width=bw)
            c.dot.config(image=W.radio_image(self.root, self._radio_size, on))

    def _password_field(self, parent, label, width, meter=False, match=False):
        S, f = self.px, self.f
        frame = tk.Frame(parent, bg=CARD)
        frame.columnconfigure(0, weight=1)
        head = tk.Frame(frame, bg=CARD)
        head.grid(row=0, column=0, sticky="ew")
        title = tk.Label(head, text=label, font=f.label, bg=CARD, fg=TEXT, bd=0, padx=0)
        title.pack(side="left")
        side = tk.Frame(head, bg=CARD)
        side.pack(side="right")
        var = tk.StringVar()
        box = W.InputBox(frame, var, font=f.entry, show=BULLET, width=width)
        box.grid(row=1, column=0, sticky="ew", pady=(S(7), 0))
        ok = box.add_icon("check", color=SUCCESS) if match else None
        if ok:
            box.set_icon(ok, shown=False)
        eye = box.add_icon("eye", self._flip_show, tip="Show or hide what you type")
        strength = self._strength_meter(frame) if meter else None
        if strength:
            strength.frame.grid(row=2, column=0, sticky="w", pady=(S(9), 0))
            strength.frame.grid_remove()
        hint = tk.Label(frame, text="", font=f.small, bg=CARD, fg=MUTED, justify="left", anchor="w", bd=0,
                        padx=0, wraplength=width)
        hint.grid(row=3, column=0, sticky="w", pady=(S(6), 0))
        hint.grid_remove()
        field = SimpleNamespace(frame=frame, var=var, entry=box.entry, box=box, side=side, hint=hint, title=title,
                                eye=eye, ok=ok, meter=strength, error="", hint_kind="")
        var.trace_add("write", lambda *_: self._clear_error(field))
        return field

    def _strength_meter(self, parent):
        S, f = self.px, self.f
        frame = tk.Frame(parent, bg=CARD)
        bw, bh, gap = S(40), S(4), S(4)
        canvas = tk.Canvas(frame, width=3 * bw + 2 * gap, height=bh, bg=CARD, highlightthickness=0, bd=0)
        canvas.pack(side="left")
        items = [canvas.create_image(i * (bw + gap), 0, anchor="nw") for i in range(3)]
        label = tk.Label(frame, text="", font=f.small_bold, bg=CARD, fg=MUTED)
        label.pack(side="left", padx=(S(10), 0))
        return SimpleNamespace(frame=frame, canvas=canvas, items=items, label=label, size=(bw, bh))

    def _build_output(self, parent, width):
        S, f = self.px, self.f
        sec = tk.Frame(parent, bg=CARD)
        sec.columnconfigure(0, weight=1)
        tk.Frame(sec, bg=BORDER, height=1).grid(row=0, column=0, sticky="ew")
        tk.Label(sec, text="Save as", font=f.label, bg=CARD, fg=TEXT, bd=0, padx=0).grid(row=1, column=0, sticky="w",
                                                                                        pady=(S(16), 0))
        box = W.RoundBox(sec, fill=FIELD_BG, border=BORDER, radius=S(10), width=width)
        box.grid(row=2, column=0, sticky="ew", pady=(S(8), 0))
        inner = box.body(padx=S(12), pady=S(9))
        inner.columnconfigure(1, weight=1)
        self.out_icon = tk.Label(inner, bd=0, bg=FIELD_BG)
        self.out_icon.grid(row=0, column=0, rowspan=2, padx=(0, S(10)))
        self.out_name = tk.Label(inner, text="", font=f.body_bold, bg=FIELD_BG, fg=TEXT, anchor="w", bd=0, padx=0)
        self.out_name.grid(row=0, column=1, sticky="w")
        self.out_dir = tk.Label(inner, text="", font=f.small, bg=FIELD_BG, fg=MUTED, anchor="w", bd=0, padx=0)
        self.out_dir.grid(row=1, column=1, sticky="w", pady=(S(1), 0))
        self.change_btn = W.Button(inner, "Change", self.choose_output, kind="secondary", font=f.body,
                                   padx=S(12), pady=S(4))
        self.change_btn.grid(row=0, column=2, rowspan=2, padx=(S(10), 0))
        self._out_text_w = width - 2 * S(12) - S(20) - S(10) - S(10) - self.change_btn.winfo_reqwidth()
        self.replace_var = tk.BooleanVar(value=False)
        self.replace_cb = W.Switch(sec, "Replace the original file instead", self.replace_var,
                                   command=self.refresh_output, font=f.body)
        self.replace_cb.grid(row=3, column=0, sticky="w", pady=(S(12), 0))
        return sec

    def _set_opts_plain(self, plain: bool):
        """With only a note to show, the options card steps back: no card around it, just the note."""
        if plain == self._opts_plain:
            return
        self._opts_plain = plain
        self.opts.set_style(fill=BG if plain else CARD, border=None if plain else BORDER)
        padx, pady = (0, 0) if plain else self._opts_pad
        self.opts._body.pack_configure(padx=padx, pady=pady)
        self.context.set_width(self.content_w if plain else self.inner_w)

    def _space_rows(self):
        """The options card's rows get their gaps only between rows that are shown."""
        first = True
        for widget, gap in self._rows:
            if widget.winfo_manager():
                widget.grid_configure(pady=(0 if first else gap, 0))
                first = False

    # ---- dropping files --------------------------------------------------

    def _drop_enter(self):
        self._dragging = True
        self._paint_drop_zone()
        self._paint_file_card()

    def _drop_leave(self):
        self._dragging = False
        self._paint_drop_zone()
        self._paint_file_card()

    def _set_drop_hover(self, hover: bool):
        if hover != self._drop_hover:
            self._drop_hover = hover
            self._paint_drop_zone()

    def _paint_drop_zone(self):
        title, sub = self.DROP_TEXT[self.mode]
        if not self.dnd:
            title = "Choose a PDF to get started"
        elif self._dragging:
            title = "Release to open it"
        active, hover = self._dragging, self._drop_hover and not self._dragging
        fill = ACCENT_SOFT if active else "#FBFBFE" if hover else CARD
        self.drop_zone.set_style(fill=fill, border=ACCENT if (active or hover) else BORDER_STRONG)
        self.drop_title.config(text=title)
        self.drop_sub.config(text=sub)
        self.drop_icon.config(image=W.icon_tile(self.root, "download", self.px(52), ACCENT,
                                                "#DDE1FF" if active else ACCENT_SOFT, radius=self.px(26)))

    def _paint_file_card(self):
        active = self._dragging and self.info is not None
        self.file_card.set_style(fill=ACCENT_SOFT if active else CARD, border=ACCENT if active else BORDER)
        self.file_detail.config(text="Release to open this file instead" if active else self._detail,
                                fg=ACCENT if active else MUTED)

    def _on_drop(self, paths, _x=0, _y=0):
        if self._busy():
            return
        pdfs = [p for p in paths if p.lower().endswith((".pdf", VAULT_SUFFIX))]
        if not pdfs:
            self.set_status(f"That isn't a PDF. Drop a file whose name ends in .pdf (or {VAULT_SUFFIX}).", ERROR)
            return
        self.root.lift()
        self.load_file(pdfs[0])
        if self.src != os.path.abspath(pdfs[0]):
            return  # it couldn't be opened; load_file said why
        if len(pdfs) > 1:
            self.set_status(f"Opened the first of the {len(pdfs)} files you dropped.", MUTED)
        if self.mode == "sign" and not self.info["needs_password"]:
            self.open_editor()  # in Sign & fill, a PDF goes straight to the editor

    # ---- state -----------------------------------------------------------

    def _src_is_vault(self) -> bool:
        return bool(self.info and self.info.get("vault"))

    def _output_is_vault(self) -> bool:
        return self.mode == "lock" and self.lock_type == "vault"

    def _replace_allowed(self) -> bool:
        """Only when the copy is the same kind of file: a PDF for a PDF, a vault for a vault."""
        return self.mode != "sign" and self._src_is_vault() == self._output_is_vault()

    def set_mode(self, mode: str):
        if self._busy() or mode == self.mode:
            return
        self.mode = mode
        self.custom_dst = None
        self._apply_mode()
        self.refresh_output()
        self.set_status("")

    def set_lock_type(self, kind: str):
        if self._busy() or kind == self.lock_type:
            return
        self.lock_type = kind
        self.custom_dst = None
        self._apply_mode()
        self.refresh_output()
        self._on_password_typed()
        self.set_status("")
        try:  # remember the choice for next time
            settings = load_settings()
            settings["lock_type"] = kind
            save_settings(settings)
        except OSError:
            pass

    def _apply_mode(self):
        mode = self.mode
        lock, sign = mode == "lock", mode == "sign"
        self.tabs.select(mode)
        info = self.info
        has_file = info is not None
        encrypted = bool(info and info["encrypted"])
        needs_pw = bool(info and info["needs_password"])
        src_vault = self._src_is_vault()
        to_vault = self._output_is_vault()
        word = "passphrase" if to_vault else "password"

        # Until a file is chosen, the drop zone is all there is.
        self._show(self.drop_zone, not has_file)
        for w in (self.file_card, self.opts, self.action):
            self._show(w, has_file)
        self._paint_drop_zone()

        show_current = needs_pw and not (sign and src_vault)
        self._show(self.current.frame, show_current)
        self.current.title.config(text="Vault passphrase" if src_vault else "Current password")
        for w in (self.lock_sec, self.new.frame, self.confirm.frame, self.note):
            self._show(w, lock)
        self.new.title.config(text=f"New {word}")
        self.confirm.title.config(text=f"Confirm new {word}")
        self.note.show(vault_note() if to_vault else STANDARD_NOTE)
        self._paint_lock_cards()
        nothing_to_do = mode == "unlock" and has_file and not encrypted
        self._show(self.osec, not sign and not nothing_to_do)
        if not self._replace_allowed():
            self.replace_var.set(False)
        self._show(self.replace_cb, self._replace_allowed())

        note, kind, goto = "", "info", None
        if sign and src_vault:
            note, kind = "This is a PQC vault. Unlock it first, then sign the PDF that comes out of it.", "note"
            goto = ("unlock", "Unlock it", "unlock")
        elif sign and needs_pw:
            note = "This PDF is protected. Enter its password to open it; the signed copy keeps the same password."
        elif sign:
            note = ("Place your signature, initials, the date or any text on the pages, then save a signed copy. "
                    "The original isn't changed.")
        elif src_vault and lock:
            note = ("This is a PQC vault. Enter its passphrase, then choose the new lock. This is also how you "
                    "change a vault's passphrase.")
        elif src_vault:
            note = "This is a PQC vault. Enter its passphrase to save the PDF inside, without a password."
        elif info and lock and needs_pw:
            note = "This PDF already has a password. Enter it, then choose the new one."
        elif info and lock and encrypted:
            note = "This PDF has editing or printing restrictions but no open password. Locking replaces them."
        elif info and not lock and not encrypted:
            note, kind = "This PDF doesn't have a password, so there's nothing to remove.", "note"
            goto = ("lock", "Add a password", "lock")
        elif info and not lock and not needs_pw:
            note = "This PDF opens without a password. Unlocking removes its editing and printing restrictions."
        self._context_goto = goto[0] if goto else None
        if goto:
            self.context_btn.config(text=goto[1], icon=goto[2])
        if note:
            self.context.show(note, kind, actions=bool(goto))
        self._show(self.context, bool(note))
        self._space_rows()
        self._set_opts_plain(sign and not show_current)

        if sign:
            label, icon_name = "Open in the signing editor", "pen"
        elif lock:
            label, icon_name = ("Lock in a vault", "shield-check") if to_vault else ("Lock PDF", "lock")
        else:
            label, icon_name = ("Open vault", "unlock") if src_vault else ("Unlock PDF", "unlock")
        self.action.config(text=label, icon=icon_name)
        self.action.set_enabled(not self._busy() and not (mode == "unlock" and has_file and not encrypted)
                                and not (sign and src_vault))

    def load_file(self, path: str, keep_status: bool = False):
        path = os.path.abspath(path.strip().strip('"'))
        try:
            info = inspect_file(path)
        except PdfLockError as e:
            self.set_status(str(e), ERROR)
            return
        self.src, self.info, self.custom_dst = path, info, None

        if info.get("vault"):
            badge, tile = ("PQC vault", "#166534", "#DCFCE7"), VAULT_TILE
        else:
            tile = PDF_TILE
            if info["needs_password"]:
                badge = ("Password protected", "#92400E", "#FEF3C7")
            elif info["encrypted"]:
                badge = ("Restrictions only", "#3730A3", "#E0E7FF")
            else:
                badge = ("No password", "#4B5563", "#ECEEF2")
        self.badge.show(*badge)
        self.file_icon.config(image=W.icon_tile(self.root, tile[0], self.px(40), tile[1], tile[2]))
        name_w = self._file_text_w - self.badge.winfo_reqwidth() - self.px(8)
        self.file_name.config(text=W.fit_text(self.root, self.f.body_bold, os.path.basename(path), name_w))

        parts = []
        if info["pages"] is not None:
            parts.append(f"{info['pages']} page{'s' if info['pages'] != 1 else ''}")
        parts.append(human_size(info["size"]))
        if info.get("vault"):
            parts.append("AES-256 + Argon2id")
        facts = "  ·  ".join(parts) + "  ·  "
        room = self._file_text_w - W.font_of(self.root, self.f.small).measure(facts)
        self._detail = facts + W.fit_text(self.root, self.f.small, os.path.dirname(path), room)
        self._paint_file_card()

        for field in (self.current, self.new, self.confirm):
            field.var.set("")
            self._clear_error(field)
        self._hint(self.new, "")
        if self.mode != "sign":  # pick the useful one: protected PDFs and vaults open in Unlock, others in Lock
            self.mode = "unlock" if info["encrypted"] else "lock"
        self._apply_mode()
        self.refresh_output()
        if not keep_status:
            self.set_status("")
        for field in (self.current, self.new):
            if field.frame.winfo_manager():
                field.entry.focus_set()
                break

    def refresh_output(self):
        if not self.src:
            self.dst = None
            return
        replace = self.replace_var.get() and self._replace_allowed()
        if replace:
            self.dst = self.src
        elif self.custom_dst:
            self.dst = self.custom_dst
        elif self._output_is_vault():
            self.dst = suggest_output(self.src, "vault")
        else:
            self.dst = suggest_output(self.src, "lock" if self.mode == "sign" else self.mode)
        f, room = self.f, self._out_text_w
        self.out_name.config(text=W.fit_text(self.root, f.body_bold, os.path.basename(self.dst), room))
        if replace:
            self.out_dir.config(text="Overwrites the original file", fg=WARN)
        else:
            self.out_dir.config(text=W.fit_text(self.root, f.small, f"in {os.path.dirname(self.dst)}", room),
                                fg=MUTED)
        self.change_btn.set_enabled(not replace)
        to_vault = self.dst.lower().endswith(VAULT_SUFFIX)
        self.out_icon.config(image=W.icon(self.root, "shield-check" if to_vault else "file-text", self.px(20),
                                          ACCENT if to_vault else MUTED))

    def set_status(self, text: str, color: str = MUTED, links: bool = False):
        """Show a message under the button (green for done, red for a problem), or hide it."""
        if not text:
            self.banner.grid_remove()
            return
        kind = "success" if color == SUCCESS else "error" if color == ERROR else "info"
        if links:
            # A vault opens only in this app, so "Open" (which uses the PDF viewer) is left out for one.
            for link in (self.open_link, self.show_link):
                link.pack_forget()
            if not (self.last_output or "").lower().endswith(VAULT_SUFFIX):
                self.open_link.pack(side="left", padx=(0, self.px(4)))
            self.show_link.pack(side="left")
        self.banner.show(text, kind, actions=links)
        self.banner.grid()

    def _hint(self, field, text: str, color: str = MUTED, kind: str = ""):
        field.hint.config(text=text, fg=color)
        field.hint_kind = kind if text else ""
        self._show(field.hint, bool(text))

    def _field_error(self, field, message: str, select: bool = False):
        """Show a problem under the field it's about, and put the cursor there."""
        field.error = message
        field.box.set_error(True)
        self._hint(field, message, ERROR, "error")
        field.entry.focus_set()
        if select:
            field.entry.select_range(0, "end")
        self.set_status("")

    def _clear_error(self, field):
        if field.error:
            field.error = ""
            field.box.set_error(False)
            self._hint(field, "")
            if field is not self.current:
                self._on_password_typed()

    def _on_password_typed(self, *_):
        new, confirm = self.new.var.get(), self.confirm.var.get()
        label, color = password_strength(new)
        meter = self.new.meter
        if new:
            bw, bh = meter.size
            lit = STRENGTH_LEVELS[label]
            for i, item in enumerate(meter.items):
                meter.canvas.itemconfigure(item, image=W.rounded_image(self.root, bw, bh, bh // 2,
                                                                       color if i < lit else "#E3E6ED"))
            meter.label.config(text=label, fg=color)
        self._show(meter.frame, bool(new))
        if self.new.hint_kind == "suggest" and new != self._suggested:
            self._hint(self.new, "")  # the note about the suggestion goes once it's changed by hand
        words = "Passphrases" if self._output_is_vault() else "Passwords"
        matches = bool(confirm) and confirm == new
        self.confirm.box.set_icon(self.confirm.ok, shown=matches)
        if not self.confirm.error:
            if matches:
                self._hint(self.confirm, f"{words} match", SUCCESS)
            elif confirm and not new.startswith(confirm):
                self._hint(self.confirm, f"{words} don't match", ERROR)
            else:
                self._hint(self.confirm, "")

    def _flip_show(self):
        self.show_var.set(not self.show_var.get())
        self._toggle_show()

    def _toggle_show(self):
        """Show or hide what's typed in the password boxes, as show_var says."""
        self._auto_shown = False
        shown = self.show_var.get()
        for field in (self.current, self.new, self.confirm):
            field.entry.config(show="" if shown else BULLET)
            field.box.set_icon(field.eye, name="eye-off" if shown else "eye")

    def suggest_passphrase(self):
        if self._busy():
            return
        phrase = passphrase.suggest()
        self._suggested = phrase
        for field in (self.new, self.confirm):
            field.var.set(phrase)
        if not self.show_var.get():  # it has to be seen to be written down
            self.show_var.set(True)
            self._toggle_show()
            self._auto_shown = True
        self.new.entry.focus_set()
        self.new.entry.icursor("end")
        self._hint(self.new, f"That's {passphrase.DEFAULT_WORDS} random words. Write them down or save them in "
                             "your password manager before you lock the file.", MUTED, "suggest")

    # ---- actions ---------------------------------------------------------

    def choose_file(self):
        if self._busy():
            return
        start = os.path.dirname(self.src) if self.src else os.path.expanduser("~")
        path = filedialog.askopenfilename(
            parent=self.root, title="Choose a PDF", initialdir=start,
            filetypes=[("PDFs and vaults", f"*.pdf *{VAULT_SUFFIX}"), ("PDF files", "*.pdf"),
                       ("PQC vaults", f"*{VAULT_SUFFIX}"), ("All files", "*.*")],
        )
        if path:
            self.load_file(path)
            if self.mode == "sign" and self.src == os.path.abspath(path) and not self.info["needs_password"]:
                self.open_editor()  # as when one is dropped

    def choose_output(self):
        if not self.src or self.replace_var.get() or self._busy():
            return
        ext, kind = (VAULT_SUFFIX, "PQC vaults") if self._output_is_vault() else (".pdf", "PDF files")
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Save as", defaultextension=ext,
            initialdir=os.path.dirname(self.dst), initialfile=os.path.basename(self.dst),
            filetypes=[(kind, f"*{ext}")],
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
        to_vault = self._output_is_vault()
        src_vault = self._src_is_vault()
        word = "passphrase" if to_vault else "password"
        current = self.current.var.get() if self.info["needs_password"] else ""
        new = self.new.var.get()

        if self.info["needs_password"] and not current:
            self._field_error(self.current, "Enter the vault's passphrase." if src_vault
                              else "Enter the PDF's current password.")
            return
        if lock:
            if not new:
                self._field_error(self.new, f"Enter a new {word}.")
                return
            if new != self.confirm.var.get():
                self._field_error(self.confirm, f"The two new {word}s don't match.")
                return
        elif not self.info["encrypted"]:
            self.set_status("This PDF doesn't have a password, so there's nothing to remove.", ERROR)
            return

        src, dst = self.src, self.dst
        replacing = os.path.normcase(os.path.abspath(dst)) == os.path.normcase(src)
        if replacing:
            name = os.path.basename(src)
            if to_vault:
                msg = (f"Replace {name} with a vault locked with the new passphrase?\n\nIf the passphrase is "
                       "forgotten, the vault can't be opened again.")
            elif lock:
                msg = (f"Replace {name} with a password-protected version?\n\nIf the password is forgotten, "
                       "the file can't be opened again.")
            else:
                msg = f"Replace {name} with a version that has no password?"
            if not messagebox.askyesno(APP_NAME, msg, icon="warning", parent=self.root):
                return

        if to_vault:
            done, busy_text = "Locked in a vault", "Locking…"
        elif lock:
            done, busy_text = "Locked", "Locking…"
        elif src_vault:
            done, busy_text = "Opened the vault", "Opening…"
        else:
            done, busy_text = "Unlocked", "Unlocking…"

        def work():
            try:
                if to_vault:
                    seal_pdf(src, dst, new, current)
                elif lock:
                    lock_pdf(src, dst, new, current)
                else:
                    unlock_pdf(src, dst, current)
                self.result = SimpleNamespace(ok=True, value=dst, replacing=replacing, done=done)
            except PdfLockError as e:
                self.result = SimpleNamespace(ok=False, value=str(e), replacing=replacing, done=done)
            except Exception as e:  # unexpected: still tell the person something useful
                self.result = SimpleNamespace(ok=False, value=f"Something went wrong: {e}", replacing=replacing,
                                              done=done)

        self.result = None
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.action.config(text=busy_text)
        self.action.set_enabled(False)
        self.set_status("")
        self.root.after(60, self._poll)

    def _poll(self):
        if self._busy():
            self.root.after(60, self._poll)
            return
        r = self.result
        if r.ok:
            for field in (self.current, self.new, self.confirm):
                field.var.set("")
            self._hint(self.new, "")
            if self._auto_shown:  # hide typing again, as it was before Suggest
                self.show_var.set(False)
                self._toggle_show()
            self.last_output = r.value
            message = f"{r.done}. Saved as {shorten(os.path.basename(r.value), 40)}"
            if r.replacing:
                self.replace_var.set(False)
                self.load_file(r.value, keep_status=True)
            else:
                self.custom_dst = None
                self._apply_mode()
                self.refresh_output()
            self.set_status(message, SUCCESS, links=True)
        else:
            self._apply_mode()
            if "isn't right" in r.value:
                self._field_error(self.current, r.value, select=True)
            else:
                self.set_status(r.value, ERROR)

    # ---- signing ---------------------------------------------------------

    def open_editor(self):
        if self._src_is_vault():
            self.set_status("A vault can't be signed directly. Unlock it first, then sign the PDF that comes out "
                            "of it.", ERROR)
            return
        needs_pw = self.info["needs_password"]
        password = self.current.var.get() if needs_pw else ""
        if needs_pw and not password:
            self._field_error(self.current, "Enter the PDF's password to open it for signing.")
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
            if "password isn't right" in str(e):
                self._field_error(self.current, str(e), select=True)
            else:
                self.set_status(str(e), ERROR)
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
    app = App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    if sys.platform == "darwin":
        root.createcommand("::tk::mac::Quit", app.quit)  # Cmd+Q asks about unsaved changes too
        root.createcommand("::tk::mac::OpenDocument", lambda *paths: paths and app.load_file(paths[0]))
    root.mainloop()


if __name__ == "__main__":
    main()
