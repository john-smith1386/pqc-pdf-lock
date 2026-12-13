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
    ACCENT, ACCENT_SOFT, APP_NAME, BG, BORDER, BULLET, CARD, ERROR, FIELD_BG, MUTED, NOTE_BG, NOTE_FG, SEG_BG,
    SUCCESS, TEXT, VAULT_SUFFIX, WARN, FlatButton, PdfLockError, enable_file_drop, get_fonts, human_size,
    load_settings, make_root, open_path, read_file_bytes, reveal_in_folder, save_settings, shorten,
    suggest_output, ui_scale, write_file_atomic,
)

try:
    from pypdf import PdfReader, PdfWriter
    import cryptography  # noqa: F401  (pypdf uses it for AES-256)
    import vault

    MISSING_DEPENDENCY = None
except ImportError as exc:  # shown to the person in a dialog instead
    PdfReader = PdfWriter = vault = None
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


def vault_note() -> str:
    mb = vault.DEFAULT_PARAMS.memory_kib // 1024 if vault else 512
    return (f"Every guess at the passphrase takes {mb} MB of memory, so cracking it is slow and costly. "
            "If you forget it, nobody can open the vault.")


def _radio_image(master, size: int, on: bool, bg: str) -> tk.PhotoImage:
    """A smooth radio-button circle. (Tk's canvas draws circles without smoothing.)"""
    def rgb(color):
        return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))

    back, ring, fill, dot = rgb(bg), rgb(ACCENT if on else "#A3A9B8"), rgb("#FFFFFF"), rgb(ACCENT)
    r_out = size / 2 - 0.5
    r_in = r_out - max(1.3, size / 11)
    r_dot = size * 0.24
    n = 4  # samples per pixel side
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            acc = [0, 0, 0]
            for sy in range(n):
                for sx in range(n):
                    d = ((x + (sx + 0.5) / n - size / 2) ** 2 + (y + (sy + 0.5) / n - size / 2) ** 2) ** 0.5
                    c = back if d > r_out else ring if d > r_in else dot if (on and d <= r_dot) else fill
                    for i in range(3):
                        acc[i] += c[i]
            row.append("#%02x%02x%02x" % tuple(round(a / (n * n)) for a in acc))
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(" ".join(rows))
    return img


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
        self._auto_shown = False  # "Show passwords" was turned on by Suggest, not by the person
        self.lock_type = load_settings().get("lock_type")
        if self.lock_type not in ("standard", "vault"):
            self.lock_type = "standard"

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

        # Password fields, with the kind of lock between the current password and the new one
        self.current = self._password_field(card, "Current password", inner_w)
        self.current.frame.grid(row=2, column=0, sticky="ew", pady=(S(16), 0))
        self.lock_sec = self._build_lock_type(card, inner_w)
        self.lock_sec.grid(row=3, column=0, sticky="ew", pady=(S(16), 0))
        self.new = self._password_field(card, "New password", inner_w)
        self.new.frame.grid(row=4, column=0, sticky="ew", pady=(S(16), 0))
        self.confirm = self._password_field(card, "Confirm new password", inner_w)
        self.confirm.frame.grid(row=5, column=0, sticky="ew", pady=(S(12), 0))
        self.new.var.trace_add("write", self._on_password_typed)
        self.confirm.var.trace_add("write", self._on_password_typed)

        self.show_row = tk.Frame(card, bg=CARD)
        self.show_row.grid(row=6, column=0, sticky="ew", pady=(S(10), 0))
        self.show_var = tk.BooleanVar(value=False)
        self.show_cb = tk.Checkbutton(
            self.show_row, text="Show passwords", variable=self.show_var, command=self._toggle_show,
            font=f.small, bg=CARD, fg=TEXT, activebackground=CARD, selectcolor=CARD,
            highlightthickness=0, bd=0, cursor="hand2",
        )
        self.show_cb.pack(side="left")
        self.suggest_link = tk.Label(self.show_row, text="Suggest a strong passphrase", font=f.small_link,
                                     bg=CARD, fg=ACCENT, cursor="hand2")
        self.suggest_link.bind("<Button-1>", lambda e: self.suggest_passphrase())

        self.note = tk.Label(
            card, text=STANDARD_NOTE, font=f.small, bg=NOTE_BG, fg=NOTE_FG, justify="left",
            wraplength=inner_w - S(20), padx=S(10), pady=S(7), anchor="w",
        )
        self.note.grid(row=7, column=0, sticky="ew", pady=(S(12), 0))

        self.divider = tk.Frame(card, bg=BORDER, height=1)
        self.divider.grid(row=8, column=0, sticky="ew", pady=(S(18), 0))

        # Output
        osec = self.osec = tk.Frame(card, bg=CARD)
        osec.grid(row=9, column=0, sticky="ew", pady=(S(16), 0))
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
        self.replace_cb = tk.Checkbutton(
            osec, text="Replace the original file instead", variable=self.replace_var,
            command=self.refresh_output, font=f.small, bg=CARD, fg=TEXT, activebackground=CARD,
            selectcolor=CARD, highlightthickness=0, bd=0, cursor="hand2",
        )
        self.replace_cb.grid(row=2, column=0, sticky="w", pady=(S(8), 0))

        # Action + status
        self.action = FlatButton(outer, "Lock PDF", self.run, kind="primary", font=f.button, pady=S(10))
        self.action.pack(fill="x", pady=(S(16), 0))
        status_row = tk.Frame(outer, bg=BG)
        status_row.pack(fill="x", pady=(S(10), 0))
        self.status = tk.Label(status_row, text="", font=f.body, bg=BG, fg=MUTED, justify="left",
                               anchor="w", wraplength=self.content_w)
        self.status.pack(side="left", anchor="w")
        self.links = tk.Frame(status_row, bg=BG)
        self.show_link = tk.Label(self.links, text="Show in folder", font=f.link, bg=BG, fg=ACCENT, cursor="hand2")
        self.show_link.bind("<Button-1>", lambda e: reveal_in_folder(self.last_output))
        self.open_link = tk.Label(self.links, text="Open", font=f.link, bg=BG, fg=ACCENT, cursor="hand2")
        self.open_link.bind("<Button-1>", lambda e: open_path(self.last_output))

    def _build_lock_type(self, parent, width):
        """Two cards to pick from: a standard PDF password, or a PQC vault."""
        S, f = self.px, self.f
        sec = tk.Frame(parent, bg=CARD)
        sec.columnconfigure((0, 1), weight=1, uniform="lock")
        tk.Label(sec, text="Lock type", font=f.label, bg=CARD, fg=TEXT).grid(row=0, column=0, columnspan=2,
                                                                            sticky="w")
        size, gap = S(16), S(5)
        self._radio = {(True, ACCENT_SOFT): _radio_image(self.root, size, True, ACCENT_SOFT),
                       (False, FIELD_BG): _radio_image(self.root, size, False, FIELD_BG)}
        text_w = (width - 2 * gap) // 2 - S(22) - size - S(8)
        self.lock_cards = {}
        choices = (("standard", "Standard password", "Opens in any PDF reader"),
                   ("vault", "PQC vault", "Far harder to crack. Opens only in PQC PDF Lock"))
        for i, (kind, title, desc) in enumerate(choices):
            box = tk.Frame(sec, highlightthickness=1, padx=S(10), pady=S(9), cursor="hand2")
            box.grid(row=1, column=i, sticky="nsew", pady=(S(6), 0), padx=(0, gap) if i == 0 else (gap, 0))
            box.columnconfigure(1, weight=1)
            dot = tk.Label(box, bd=0, cursor="hand2")
            dot.grid(row=0, column=0, sticky="w", padx=(0, S(8)))
            name = tk.Label(box, text=title, font=f.body_bold, fg=TEXT, anchor="w", cursor="hand2")
            name.grid(row=0, column=1, sticky="w")
            sub = tk.Label(box, text=desc, font=f.small, fg=MUTED, anchor="w", justify="left",
                           wraplength=text_w, cursor="hand2")
            sub.grid(row=1, column=1, sticky="w", pady=(S(1), 0))
            for w in (box, dot, name, sub):
                w.bind("<Button-1>", lambda e, k=kind: self.set_lock_type(k))
            self.lock_cards[kind] = SimpleNamespace(box=box, dot=dot, name=name, sub=sub)
        return sec

    def _paint_lock_cards(self):
        for kind, c in self.lock_cards.items():
            on = kind == self.lock_type
            bg = ACCENT_SOFT if on else FIELD_BG
            edge = ACCENT if on else BORDER
            c.box.config(bg=bg, highlightbackground=edge, highlightcolor=edge)
            c.dot.config(image=self._radio[(on, bg)], bg=bg)
            c.name.config(bg=bg)
            c.sub.config(bg=bg)

    def _password_field(self, parent, label, width):
        S = self.px
        frame = tk.Frame(parent, bg=CARD)
        frame.columnconfigure(0, weight=1)
        head = tk.Frame(frame, bg=CARD)
        head.grid(row=0, column=0, sticky="ew")
        title = tk.Label(head, text=label, font=self.f.label, bg=CARD, fg=TEXT)
        title.pack(side="left")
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
        return SimpleNamespace(frame=frame, var=var, entry=entry, side=side, hint=hint, title=title)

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
            self.open_editor()  # in Sign & fill, dropping a PDF goes straight to the editor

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
        for m, tab in self.segs.items():
            active = m == mode
            tab.config(bg=CARD if active else SEG_BG, fg=TEXT if active else MUTED)

        info = self.info
        encrypted = bool(info and info["encrypted"])
        needs_pw = bool(info and info["needs_password"])
        src_vault = self._src_is_vault()
        to_vault = self._output_is_vault()
        word = "passphrase" if to_vault else "password"
        show_current = (needs_pw or (mode == "unlock" and info is None)) and not (sign and src_vault)
        self._show(self.current.frame, show_current)
        self.current.title.config(text="Vault passphrase" if src_vault else "Current password")
        for w in (self.lock_sec, self.new.frame, self.confirm.frame, self.note):
            self._show(w, lock)
        self.new.title.config(text=f"New {word}")
        self.confirm.title.config(text=f"Confirm new {word}")
        self.note.config(text=vault_note() if to_vault else STANDARD_NOTE)
        self._paint_lock_cards()
        self._show(self.show_row, lock or show_current)
        if lock:
            self.suggest_link.pack(side="right")
        else:
            self.suggest_link.pack_forget()
        for w in (self.divider, self.osec):
            self._show(w, not sign)
        if not self._replace_allowed():
            self.replace_var.set(False)
        self._show(self.replace_cb, self._replace_allowed())

        note = ""
        if sign and src_vault:
            note = "This is a PQC vault. Open it in Remove password first, then sign the PDF it saves."
        elif sign and needs_pw:
            note = "This PDF is protected. Enter its password to open it; the signed copy keeps the same password."
        elif sign:
            note = ("Drop your signature, initials, the date or any text onto the pages, then save a signed copy. "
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
            note = "This PDF doesn't have a password, so there's nothing to remove."
        elif info and not lock and not needs_pw:
            note = "This PDF opens without a password. Unlocking removes its editing and printing restrictions."
        self.context.config(text=note)
        self._show(self.context, bool(note))

        if sign:
            label = "Open the signing editor"
        elif lock:
            label = "Lock in a vault" if to_vault else "Lock PDF"
        else:
            label = "Open vault" if src_vault else "Unlock PDF"
        self.action.config(text=label)
        self.action.set_enabled(not self._busy() and not (mode == "unlock" and info is not None and not encrypted)
                                and not (sign and src_vault))

    def _show_no_file(self):
        self.file_name.config(text="No file chosen")
        self.badge.pack_forget()
        self._detail = ("Drop a PDF here, or click to choose one." if self.dnd
                        else "Click to choose the PDF you want to work with.")
        self.file_detail.config(text=self._detail)

    def load_file(self, path: str, keep_status: bool = False):
        path = os.path.abspath(path.strip().strip('"'))
        try:
            info = inspect_file(path)
        except PdfLockError as e:
            self.set_status(str(e), ERROR)
            return
        self.src, self.info, self.custom_dst = path, info, None
        self.file_name.config(text=shorten(os.path.basename(path), 38))

        if info.get("vault"):
            badge = ("PQC vault", "#DCFCE7", "#166534")
        elif info["needs_password"]:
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
        if info.get("vault"):
            parts.append("AES-256 + Argon2id")
        self._detail = "  ·  ".join(parts) + "\n" + shorten(os.path.dirname(path), 46)
        self.file_detail.config(text=self._detail, fg=MUTED)

        for field in (self.current, self.new, self.confirm):
            field.var.set("")
        if self.mode != "sign":  # pick the useful one: protected PDFs and vaults open in Remove, others in Add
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
        replace = self.replace_var.get() and self._replace_allowed()
        if replace:
            self.dst = self.src
        elif self.custom_dst:
            self.dst = self.custom_dst
        elif self._output_is_vault():
            self.dst = suggest_output(self.src, "vault")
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
            # A vault opens only in this app, so "Open" (which uses the PDF viewer) is left out for one.
            for link in (self.show_link, self.open_link):
                link.pack_forget()
            self.show_link.pack(side="right", padx=(self.px(12), 0))
            if not (self.last_output or "").lower().endswith(VAULT_SUFFIX):
                self.open_link.pack(side="right", padx=(self.px(12), 0))
            self.links.pack(side="right", anchor="n")
        else:
            self.links.pack_forget()

    def _on_password_typed(self, *_):
        new, confirm = self.new.var.get(), self.confirm.var.get()
        label, color = password_strength(new)
        self.new.side.config(text=label, fg=color)
        words = "Passphrases" if self._output_is_vault() else "Passwords"
        hint, color = "", MUTED
        if confirm and confirm == new:
            hint, color = f"{words} match", SUCCESS
        elif confirm and not new.startswith(confirm):
            hint, color = f"{words} don't match", ERROR
        self.confirm.hint.config(text=hint, fg=color)
        self._show(self.confirm.hint, bool(hint))

    def _toggle_show(self):
        self._auto_shown = False
        char = "" if self.show_var.get() else BULLET
        for field in (self.current, self.new, self.confirm):
            field.entry.config(show=char)

    def suggest_passphrase(self):
        if self._busy():
            return
        phrase = passphrase.suggest()
        for field in (self.new, self.confirm):
            field.var.set(phrase)
        if not self.show_var.get():  # it has to be seen to be written down
            self.show_var.set(True)
            self._toggle_show()
            self._auto_shown = True
        self.new.entry.focus_set()
        self.new.entry.icursor("end")
        self.set_status(f"That's {passphrase.DEFAULT_WORDS} random words. Write them down or save them in your "
                        "password manager before you lock the file.", MUTED)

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
            self.set_status("Enter the vault's passphrase." if src_vault else "Enter the PDF's current password.",
                            ERROR)
            self.current.entry.focus_set()
            return
        if lock:
            if not new:
                self.set_status(f"Enter a new {word}.", ERROR)
                self.new.entry.focus_set()
                return
            if new != self.confirm.var.get():
                self.set_status(f"The two new {word}s don't match.", ERROR)
                self.confirm.entry.focus_set()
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
            self.set_status(r.value, ERROR)
            if "isn't right" in r.value:
                self.current.entry.focus_set()
                self.current.entry.select_range(0, "end")

    # ---- signing ---------------------------------------------------------

    def open_editor(self):
        if self._src_is_vault():
            self.set_status("A vault can't be signed directly. Open it in Remove password first, then sign the PDF "
                            "it saves.", ERROR)
            return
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
