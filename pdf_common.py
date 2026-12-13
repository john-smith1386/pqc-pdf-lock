"""Look, widgets and small helpers shared by PQC PDF Lock's windows."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

try:  # optional: lets people drop files onto the windows
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:
    DND_FILES = TkinterDnD = None

APP_NAME = "PQC PDF Lock"
VAULT_SUFFIX = ".pqcvault"

BG = "#F4F5F9"
CARD = "#FFFFFF"
FIELD_BG = "#F8F9FC"
SEG_BG = "#E6E8F0"
BORDER = "#DFE2EA"
TEXT = "#1C2130"
MUTED = "#687082"
ACCENT = "#4F46E5"
ACCENT_HOVER = "#4338CA"
ACCENT_SOFT = "#EEF0FF"
DISABLED_BG = "#B9BDCB"
SUCCESS = "#047857"
ERROR = "#B91C1C"
WARN = "#B45309"
NOTE_BG = "#FFF7E8"
NOTE_FG = "#8A5300"
CANVAS_BG = "#E5E7ED"
BULLET = "•"


class PdfLockError(Exception):
    """A problem whose message can be shown to the person as-is."""


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------


def read_file_bytes(path: str) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        raise PdfLockError("That file doesn't exist anymore.") from None
    except PermissionError:
        raise PdfLockError("This app isn't allowed to read that file. Is it open in another app?") from None
    except OSError as e:
        raise PdfLockError(f"Couldn't read the file: {e.strerror or e}") from None


def write_file_atomic(dst: str, data: bytes) -> None:
    """Write to a temp file next to dst, then swap it in (safe even when dst is the file being read)."""
    dst = os.path.abspath(dst)
    folder = os.path.dirname(dst)
    try:
        fd, tmp = tempfile.mkstemp(prefix=".pdflock-", suffix=".tmp", dir=folder)
    except OSError as e:
        raise PdfLockError(f"Can't save in {folder}: {e.strerror or e}") from None
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if os.path.exists(dst):
            try:
                import shutil

                shutil.copymode(dst, tmp)
            except OSError:
                pass
        os.replace(tmp, dst)
    except PermissionError:
        _discard(tmp)
        raise PdfLockError(
            f"Couldn't save {os.path.basename(dst)}. If it's open in another app, close it and try again."
        ) from None
    except BaseException:
        _discard(tmp)
        raise


def _discard(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def suggest_output(src: str, mode: str) -> str:
    """report.pdf -> report_locked.pdf / report_unlocked.pdf / report_signed.pdf / report.pqcvault,
    never overwriting a file."""
    folder, name = os.path.split(os.path.abspath(src))
    stem = os.path.splitext(name)[0]
    strip = ("_signed",) if mode == "sign" else ("_unlocked", "_locked")
    for suffix in strip:
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    tag, ext = {"lock": ("_locked", ".pdf"), "unlock": ("_unlocked", ".pdf"), "sign": ("_signed", ".pdf"),
                "vault": ("", VAULT_SUFFIX)}[mode]
    candidate = os.path.join(folder, f"{stem}{tag}{ext}")
    n = 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, f"{stem}{tag} ({n}){ext}")
        n += 1
    return candidate


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n} bytes"
    for unit in ("KB", "MB", "GB"):
        n /= 1024
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
    return f"{n:.1f} GB"


def shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = (limit - 1) // 2
    return text[:head] + "…" + text[-(limit - 1 - head):]


def reveal_in_folder(path: str) -> None:
    if not path or not os.path.exists(path):
        return
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


def open_path(path: str) -> None:
    if not path or not os.path.exists(path):
        return
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606  (opens in the person's PDF viewer)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# --------------------------------------------------------------------------
# Remembered settings (signature, date format...), kept in the person's profile
# --------------------------------------------------------------------------


def data_dir() -> str:
    override = os.environ.get("PDF_LOCK_DATA_DIR")
    if override:
        return override
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    path = os.path.join(base, APP_NAME)
    old = os.path.join(base, "PDF Lock")  # the app's earlier name
    if not os.path.exists(path) and os.path.isdir(old):
        try:
            import shutil

            shutil.copytree(old, path)  # keep a signature remembered before the rename
        except OSError:
            pass
    return path


def load_settings() -> dict:
    try:
        with open(os.path.join(data_dir(), "settings.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(settings: dict) -> None:
    folder = data_dir()
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=folder)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)
    os.replace(tmp, os.path.join(folder, "settings.json"))


# --------------------------------------------------------------------------
# Tk helpers
# --------------------------------------------------------------------------


def make_root() -> tk.Tk:
    """A Tk root that accepts dropped files when tkinterdnd2 is installed."""
    if TkinterDnD is not None:
        try:
            return TkinterDnD.Tk()
        except Exception:
            pass
    return tk.Tk()


def enable_file_drop(widget, on_drop, on_enter=None, on_leave=None) -> bool:
    """Accept files dropped on widget or anything inside it. on_drop(paths, x_root, y_root)."""
    if DND_FILES is None:
        return False
    try:
        widget.drop_target_register(DND_FILES)
    except Exception:  # the root wasn't made by make_root()
        return False

    def enter(_event):
        if on_enter:
            on_enter()
        return "copy"

    def leave(_event):
        if on_leave:
            on_leave()
        return "copy"

    def drop(event):
        if on_leave:
            on_leave()
        try:
            paths = [p for p in widget.tk.splitlist(event.data) if p]
        except tk.TclError:
            paths = [event.data]
        try:
            x, y = int(event.x_root), int(event.y_root)
        except (TypeError, ValueError, AttributeError):
            x = y = 0
        on_drop(paths, x, y)
        return "copy"  # never "move": that would make Explorer delete the original

    widget.dnd_bind("<<DropEnter>>", enter)
    widget.dnd_bind("<<DropPosition>>", lambda _e: "copy")
    widget.dnd_bind("<<DropLeave>>", leave)
    widget.dnd_bind("<<Drop>>", drop)
    return True


def ui_scale(widget) -> float:
    return max(1.0, widget.winfo_fpixels("1i") / 96.0)


def get_fonts(widget):
    root = widget._root()
    cached = getattr(root, "_pdf_lock_fonts", None)
    if cached is not None:
        return cached
    family = "Segoe UI" if sys.platform == "win32" else tkfont.nametofont("TkDefaultFont").actual("family")
    fonts = SimpleNamespace(
        family=family,
        title=(family, 17, "bold"),
        title2=(family, 14, "bold"),
        sub=(family, 10),
        label=(family, 10, "bold"),
        body=(family, 10),
        body_bold=(family, 10, "bold"),
        small=(family, 9),
        small_bold=(family, 9, "bold"),
        tiny_bold=(family, 8, "bold"),
        entry=(family, 11),
        button=(family, 11, "bold"),
        link=tkfont.Font(root, family=family, size=10, underline=True),
        small_link=tkfont.Font(root, family=family, size=9, underline=True),
    )
    root._pdf_lock_fonts = fonts
    return fonts


class FlatButton(tk.Label):
    """A label that behaves like a button, so its colors look the same everywhere."""

    STYLES = {
        "primary": {"bg": ACCENT, "fg": "#FFFFFF", "hover": ACCENT_HOVER, "border": ACCENT},
        "secondary": {"bg": CARD, "fg": TEXT, "hover": "#EFF0F5", "border": BORDER},
        "toolbar": {"bg": CARD, "fg": TEXT, "hover": "#ECEEF5", "border": CARD},
        "danger": {"bg": CARD, "fg": ERROR, "hover": "#FDECEC", "border": CARD},
    }

    def __init__(self, master, text, command, kind="primary", font=None, padx=14, pady=6):
        self._st = self.STYLES[kind]
        self._kind = kind
        super().__init__(
            master, text=text, font=font, padx=padx, pady=pady, cursor="hand2", takefocus=1,
            bg=self._st["bg"], fg=self._st["fg"], highlightthickness=1,
            highlightbackground=self._st["border"], highlightcolor=ACCENT,
        )
        self._command = command
        self._enabled = True
        self._hover = False
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", self._on_click)
        self.bind("<Key-space>", lambda e: self._fire())

    def _set_hover(self, hover):
        self._hover = hover
        self._paint()

    def _paint(self):
        if not self._enabled:
            if self._kind == "primary":
                self.config(bg=DISABLED_BG, fg="#FFFFFF", highlightbackground=DISABLED_BG, cursor="arrow")
            else:
                self.config(bg=self._st["bg"], fg="#A9AEBB", highlightbackground=self._st["border"], cursor="arrow")
        else:
            self.config(bg=self._st["hover"] if self._hover else self._st["bg"], fg=self._st["fg"],
                        highlightbackground=self._st["border"], cursor="hand2")

    def _on_click(self, event):
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self._fire()

    def _fire(self):
        if self._enabled and self._command:
            self._command()
        return "break"

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        self._paint()
