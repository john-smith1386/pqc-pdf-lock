"""Signatures and initials: make them (type, draw or upload), remember them, and the window to adopt one."""

from __future__ import annotations

import functools
import os
import re
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont, ImageOps, ImageTk

from pdf_common import (
    ACCENT, APP_NAME, BG, BORDER, CARD, FIELD_BG, MUTED, SEG_BG, TEXT, FlatButton, PdfLockError, data_dir,
    enable_file_drop, get_fonts, load_settings, save_settings, ui_scale,
)

LANCZOS = Image.Resampling.LANCZOS
INKS = (("Black", "#1A1A1A"), ("Blue", "#1C3F94"))
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff")
IMAGE_TYPES = [("Pictures", " ".join("*" + e for e in IMAGE_EXTS)), ("All files", "*.*")]

# Handwriting fonts, best first. The first six that are installed become the "Type" styles.
STYLE_CANDIDATES = (
    ("Segoe Script", ("segoesc.ttf",)),
    ("Brush Script", ("BRUSHSCI.TTF",)),
    ("Freestyle Script", ("FREESCPT.TTF",)),
    ("Bradley Hand", ("BRADHITC.TTF",)),
    ("Mistral", ("MISTRAL.TTF",)),
    ("Lucida Handwriting", ("LHANDW.TTF",)),
    ("Ink Free", ("Inkfree.ttf",)),
    ("Vladimir Script", ("VLADIMIR.TTF",)),
    ("Edwardian Script", ("ITCEDSCR.TTF",)),
    ("Segoe Print", ("segoepr.ttf",)),
    ("Snell Roundhand", ("SnellRoundhand.ttc",)),
    ("Apple Chancery", ("Apple Chancery.ttf",)),
    ("Noteworthy", ("Noteworthy.ttc",)),
    ("Z003", ("Z003-MediumItalic.otf", "Z003-MediumItalic.t1")),
    ("DejaVu Serif Italic", ("DejaVuSerif-Italic.ttf",)),
)
MAX_STYLES = 6


# --------------------------------------------------------------------------
# Making signature pictures
# --------------------------------------------------------------------------


def _font_dirs():
    if sys.platform == "win32":
        dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")]
        if os.environ.get("LOCALAPPDATA"):
            dirs.append(os.path.join(os.environ["LOCALAPPDATA"], "Microsoft", "Windows", "Fonts"))
    elif sys.platform == "darwin":
        dirs = ["/System/Library/Fonts", "/System/Library/Fonts/Supplemental", "/Library/Fonts",
                os.path.expanduser("~/Library/Fonts")]
    else:
        dirs = ["/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.local/share/fonts"),
                os.path.expanduser("~/.fonts")]
    return [d for d in dirs if os.path.isdir(d)]


@functools.lru_cache(maxsize=1)
def find_styles() -> tuple:
    index = {}
    for folder in _font_dirs():
        for path, _dirs, files in os.walk(folder):
            for name in files:
                index.setdefault(name.lower(), os.path.join(path, name))
    styles = []
    for label, files in STYLE_CANDIDATES:
        path = next((index[n.lower()] for n in files if n.lower() in index), None)
        if not path:
            continue
        try:
            ImageFont.truetype(path, 20)
        except Exception:
            continue
        styles.append({"name": label, "path": path})
        if len(styles) == MAX_STYLES:
            break
    if not styles:
        styles.append({"name": "Default", "path": None})
    return tuple(styles)


def style_path(name: str | None):
    for style in find_styles():
        if style["name"] == name:
            return style["path"]
    return None


@functools.lru_cache(maxsize=64)
def _font(path, size):
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default(size)


def trim(img: Image.Image, pad: int | None = None):
    """Crop to the visible ink, leaving a small transparent margin. None if nothing is visible."""
    box = img.getchannel("A").getbbox()
    if not box:
        return None
    img = img.crop(box)
    pad = max(2, round(img.height * 0.04)) if pad is None else pad
    out = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
    out.paste(img, (pad, pad))
    return out


def _colored(mask: Image.Image, color: str) -> Image.Image:
    rgba = Image.new("RGBA", mask.size, ImageColor.getrgb(color) + (0,))
    rgba.putalpha(mask)
    return rgba


def render_typed(text: str, font_path, color: str, size: int = 200):
    """Text in a handwriting font, as a transparent picture cropped to the ink."""
    text = text.strip()
    if not text:
        return None
    font = _font(font_path, size)
    left, top, right, bottom = font.getbbox(text)
    margin = size // 2  # script fonts reach outside their box
    mask = Image.new("L", (right - left + 2 * margin, bottom - top + 2 * margin), 0)
    ImageDraw.Draw(mask).text((margin - left, margin - top), text, font=font, fill=255)
    return trim(_colored(mask, color))


def _smooth(points, rounds=2):
    for _ in range(rounds):
        if len(points) < 3:
            break
        out = [points[0]]
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            out += [(0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1), (0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1)]
        out.append(points[-1])
        points = out
    return points


def render_strokes(strokes, color: str, pen_width: float, scale: int = 3, supersample: int = 4):
    """Mouse strokes (lists of (x, y) in pad pixels) as a smooth, transparent picture."""
    strokes = [s for s in strokes if s]
    if not strokes:
        return None
    xs = [x for s in strokes for x, _ in s]
    ys = [y for s in strokes for _, y in s]
    pad = pen_width * 2
    k = scale * supersample
    width = int((max(xs) - min(xs) + 2 * pad) * k) + 1
    height = int((max(ys) - min(ys) + 2 * pad) * k) + 1
    mask = Image.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    line = max(1, round(pen_width * k))
    r = line / 2
    for stroke in strokes:
        pts = [((x - min(xs) + pad) * k, (y - min(ys) + pad) * k) for x, y in _smooth(stroke)]
        if len(pts) > 1:
            draw.line(pts, fill=255, width=line, joint="curve")
        for x, y in (pts[0], pts[-1]):  # round ends
            draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
    mask = mask.resize((max(1, width // supersample), max(1, height // supersample)), LANCZOS)
    return trim(_colored(mask, color))


def make_white_transparent(img: Image.Image) -> Image.Image:
    """Turn paper white (even greyish paper in a photo) transparent, keeping the ink."""
    lum = ImageOps.autocontrast(img.convert("L"), cutoff=1)
    lo, hi = 140, 225
    alpha = lum.point(lambda v: 0 if v >= hi else 255 if v <= lo else int((hi - v) * 255 / (hi - lo)))
    out = img.copy()
    out.putalpha(ImageChops.multiply(alpha, img.getchannel("A")))
    return out


def load_image_file(path: str, remove_white: bool = False, max_side: int = 1600) -> Image.Image:
    try:
        with Image.open(path) as im:
            img = ImageOps.exif_transpose(im).convert("RGBA")
    except Exception:
        raise PdfLockError("That file couldn't be opened as a picture.") from None
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side), LANCZOS)
    if remove_white:
        img = trim(make_white_transparent(img))
        if img is None:
            raise PdfLockError("That picture looks blank once the white background is removed.")
    return img


def fit_image(img: Image.Image, max_w: int, max_h: int, upscale: bool = False) -> Image.Image:
    ratio = min(max_w / img.width, max_h / img.height)
    if ratio >= 1 and not upscale:
        return img
    return img.resize((max(1, round(img.width * ratio)), max(1, round(img.height * ratio))), LANCZOS)


def initials_from(name: str) -> str:
    words = re.findall(r"[^\W\d_]+", name or "")
    if not words:
        return (name or "").strip()[:2].upper()
    return (words[0][0] + (words[-1][0] if len(words) > 1 else "")).upper()


# --------------------------------------------------------------------------
# Remembering the adopted signature and initials
# --------------------------------------------------------------------------


class SignatureStore:
    KINDS = ("signature", "initials")

    def __init__(self):
        self.settings = load_settings()
        self.images = {kind: None for kind in self.KINDS}
        if self.remember:
            for kind in self.KINDS:
                try:
                    with Image.open(self._path(kind)) as im:
                        self.images[kind] = im.convert("RGBA")
                except (OSError, ValueError):
                    pass

    @staticmethod
    def _path(kind):
        return os.path.join(data_dir(), f"{kind}.png")

    @property
    def remember(self) -> bool:
        return bool(self.settings.get("remember", True))

    def get(self, kind):
        return self.images.get(kind)

    def meta(self, kind) -> dict:
        return self.settings.get(f"{kind}_meta") or {}

    def adopt(self, kind, image, meta: dict, remember: bool):
        self.images[kind] = image
        self.settings[f"{kind}_meta"] = {k: meta.get(k) for k in ("method", "style", "color")}
        if meta.get("method") == "type" and meta.get("text"):
            self.settings["name" if kind == "signature" else "initials"] = meta["text"]
        self.settings["remember"] = remember
        self.persist()

    def set_name(self, name: str):
        self.settings["name"] = name
        self.save_prefs()

    def persist(self):
        """Save or delete the signature pictures to match the Remember choice, then the settings."""
        try:
            os.makedirs(data_dir(), exist_ok=True)
            for kind in self.KINDS:
                path, img = self._path(kind), self.images.get(kind)
                if self.remember and img is not None:
                    img.save(path, "PNG")
                elif os.path.exists(path):
                    os.remove(path)
        except OSError:
            pass  # remembering is a convenience; it must never block signing
        self.save_prefs()

    def save_prefs(self):
        data = dict(self.settings)
        if not self.remember:
            data.pop("name", None)
            data.pop("initials", None)
        try:
            save_settings(data)
        except OSError:
            pass


# --------------------------------------------------------------------------
# The "Adopt your signature" window
# --------------------------------------------------------------------------


class AdoptDialog:
    """Modal window to type, draw or upload a signature or initials. The picture ends up in .result."""

    current = None  # the open dialog, if any (lets tests and automation reach it)

    def __init__(self, parent, kind: str, store: SignatureStore):
        self.kind, self.store, self.result = kind, store, None
        self.f, self.scale = get_fonts(parent), ui_scale(parent)
        S = self.px
        self.styles = find_styles()
        meta = store.meta(kind)
        self.method = meta.get("method") if meta.get("method") in ("type", "draw", "upload") else "type"
        self.ink = meta.get("color") or store.settings.get("ink") or INKS[0][1]
        names = [s["name"] for s in self.styles]
        self.style_i = names.index(meta.get("style")) if meta.get("style") in names else 0
        self.strokes, self.stroke_items = [], []
        self.upload_src = self.upload_img = None
        self.pen_w = 2.6 * self.scale
        self._job = None
        self._photos = {}
        self.W = S(540)
        noun = "signature" if kind == "signature" else "initials"

        top = self.top = tk.Toplevel(parent)
        top.withdraw()
        top.title(f"Adopt your {noun}")
        top.configure(bg=BG)
        top.resizable(False, False)
        top.transient(parent.winfo_toplevel())
        body = tk.Frame(top, bg=BG, padx=S(24), pady=S(20))
        body.pack(fill="both", expand=True)
        tk.Label(body, text=f"Adopt your {noun}", font=self.f.title2, bg=BG, fg=TEXT).pack(anchor="w")
        field = "Signature" if kind == "signature" else "Initials"
        tk.Label(body, text=f"Type it, draw it, or upload a picture of it. It's used for every {field} "
                            "field you place.",
                 font=self.f.small, bg=BG, fg=MUTED, wraplength=self.W, justify="left").pack(anchor="w", pady=(S(2), S(14)))

        seg = tk.Frame(body, bg=SEG_BG, padx=S(3), pady=S(3))
        seg.pack(fill="x")
        seg.columnconfigure((0, 1, 2), weight=1, uniform="seg")
        self.tabs = {}
        for i, (method, label) in enumerate((("type", "Type"), ("draw", "Draw"), ("upload", "Upload"))):
            tab = tk.Label(seg, text=label, font=self.f.label, pady=S(6), cursor="hand2")
            tab.grid(row=0, column=i, sticky="ew")
            tab.bind("<Button-1>", lambda e, m=method: self.set_method(m))
            self.tabs[method] = tab

        card = tk.Frame(body, bg=CARD, highlightthickness=1, highlightbackground=BORDER, padx=S(18), pady=S(16))
        card.pack(fill="x", pady=(S(12), 0))
        self.holder = tk.Frame(card, bg=CARD)
        self.holder.pack(fill="both", expand=True)
        self.holder.columnconfigure(0, weight=1)
        self.holder.rowconfigure(0, weight=1)
        self.pages = {"type": self._build_type(self.holder), "draw": self._build_draw(self.holder),
                      "upload": self._build_upload(self.holder)}
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

        self.ink_row = tk.Frame(card, bg=CARD)
        tk.Label(self.ink_row, text="Ink", font=self.f.small_bold, bg=CARD, fg=TEXT).pack(side="left", padx=(0, S(10)))
        self.swatches = {}
        for name, color in INKS:
            sw = tk.Canvas(self.ink_row, width=S(24), height=S(24), bg=CARD, highlightthickness=0, cursor="hand2")
            sw.pack(side="left", padx=(0, S(6)))
            sw.bind("<Button-1>", lambda e, c=color: self.set_ink(c))
            self.swatches[color] = sw
        self._paint_swatches()

        bottom = tk.Frame(body, bg=BG)
        bottom.pack(fill="x", pady=(S(14), 0))
        self.remember = tk.BooleanVar(value=store.remember)
        tk.Checkbutton(bottom, text="Remember on this computer", variable=self.remember, font=self.f.small,
                       bg=BG, fg=TEXT, activebackground=BG, selectcolor=CARD, highlightthickness=0, bd=0,
                       cursor="hand2").pack(side="left")
        self.adopt_btn = FlatButton(bottom, "Adopt and sign", self.adopt, kind="primary", font=self.f.body_bold,
                                    padx=S(16), pady=S(7))
        self.adopt_btn.pack(side="right")
        FlatButton(bottom, "Cancel", self.cancel, kind="secondary", font=self.f.body, padx=S(14),
                   pady=S(7)).pack(side="right", padx=(0, S(8)))

        top.bind("<Escape>", lambda e: self.cancel())
        top.bind("<Return>", lambda e: self.adopt())
        top.protocol("WM_DELETE_WINDOW", self.cancel)
        self.set_method(self.method)
        self._update_previews()
        self._center(parent)
        top.deiconify()
        top.grab_set()
        if self.method == "type":
            self.text_entry.focus_set()
            self.text_entry.icursor("end")
        AdoptDialog.current = self
        try:
            top.wait_window()
        finally:
            AdoptDialog.current = None

    def px(self, n: float) -> int:
        return int(round(n * self.scale))

    def _center(self, parent):
        self.top.update_idletasks()
        owner = parent.winfo_toplevel()
        w, h = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        x = owner.winfo_rootx() + (owner.winfo_width() - w) // 2
        y = owner.winfo_rooty() + max(0, (owner.winfo_height() - h) // 3)
        self.top.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ---- tabs ------------------------------------------------------------

    def _entry(self, parent, var):
        S = self.px
        box = tk.Frame(parent, bg=FIELD_BG, highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT)
        entry = tk.Entry(box, textvariable=var, font=self.f.entry, relief="flat", bd=0, bg=FIELD_BG, fg=TEXT,
                         insertbackground=TEXT, highlightthickness=0)
        entry.pack(fill="x", padx=S(10), pady=S(7))
        return box, entry

    def _build_type(self, parent):
        S = self.px
        page = tk.Frame(parent, bg=CARD)
        signature = self.kind == "signature"
        tk.Label(page, text="Full name" if signature else "Initials", font=self.f.label, bg=CARD, fg=TEXT).pack(anchor="w")
        name = self.store.settings.get("name", "")
        default = name if signature else (self.store.settings.get("initials") or initials_from(name))
        self.text_var = tk.StringVar(value=default)
        box, self.text_entry = self._entry(page, self.text_var)
        box.pack(fill="x", pady=(S(6), S(14)))
        self.text_var.trace_add("write", lambda *_: self._schedule_previews())
        tk.Label(page, text="Style", font=self.f.label, bg=CARD, fg=TEXT).pack(anchor="w")
        grid = tk.Frame(page, bg=CARD)
        grid.pack(fill="x", pady=(S(6), 0))
        grid.columnconfigure((0, 1), weight=1, uniform="style")
        self.card_w, self.card_h = (self.W - S(48)) // 2, S(66)
        self.cards = []
        for i in range(len(self.styles)):
            card = tk.Frame(grid, bg="white", highlightthickness=2, highlightbackground="#E4E7EE", cursor="hand2",
                            width=self.card_w, height=self.card_h)
            card.grid(row=i // 2, column=i % 2, sticky="ew", pady=S(4),
                      padx=(0, S(5)) if i % 2 == 0 else (S(5), 0))
            card.pack_propagate(False)
            label = tk.Label(card, bg="white", cursor="hand2")
            label.pack(expand=True)
            for w in (card, label):
                w.bind("<Button-1>", lambda e, k=i: self.set_style(k))
            self.cards.append((card, label))
        return page

    def _build_draw(self, parent):
        S = self.px
        page = tk.Frame(parent, bg=CARD)
        pad = self.pad = tk.Canvas(page, width=self.W - S(38), height=S(180), bg="white", highlightthickness=1,
                                   highlightbackground=BORDER, cursor="pencil")
        row = tk.Frame(page, bg=CARD)
        row.pack(side="bottom", fill="x", pady=(S(8), 0))
        pad.pack(fill="both", expand=True)  # as tall as the Type tab
        self.pad_line = pad.create_line(0, 0, 1, 1, fill="#D3D7E0")
        self.pad_x = pad.create_text(0, 0, text="×", font=(self.f.family, 13), fill="#9AA0AE", anchor="s")
        self.pad_hint = pad.create_text(0, 0, fill="#A3A9B7", font=self.f.body,
                                        text="Sign here with your mouse, pen or finger")
        pad.bind("<Configure>", self._layout_pad)
        pad.bind("<ButtonPress-1>", self._pen_down)
        pad.bind("<B1-Motion>", self._pen_move)
        tk.Label(row, text="Draw it the way you sign on paper.", font=self.f.small, bg=CARD, fg=MUTED).pack(side="left")
        clear = tk.Label(row, text="Clear", font=self.f.small_link, bg=CARD, fg=ACCENT, cursor="hand2")
        clear.pack(side="right")
        clear.bind("<Button-1>", lambda e: self.clear_pad())
        return page

    def _build_upload(self, parent):
        S = self.px
        page = tk.Frame(parent, bg=CARD)
        self.zone_w, self.zone_h = self.W - S(38), S(180)
        self.zone = tk.Canvas(page, width=self.zone_w, height=self.zone_h, bg=FIELD_BG, highlightthickness=0,
                              cursor="hand2")
        self.remove_bg = tk.BooleanVar(value=True)
        tk.Checkbutton(page, text="Make a white background transparent", variable=self.remove_bg,
                       command=self._process_upload, font=self.f.small, bg=CARD, fg=TEXT, activebackground=CARD,
                       selectcolor=CARD, highlightthickness=0, bd=0,
                       cursor="hand2").pack(side="bottom", anchor="w", pady=(S(8), 0))
        self.zone.pack(fill="both", expand=True)
        self.zone.bind("<Configure>", self._layout_zone)
        self.zone.bind("<Button-1>", lambda e: self.choose_image())
        self.zone_drop = enable_file_drop(self.zone, self._on_image_drop, lambda: self._paint_zone(True),
                                          lambda: self._paint_zone(False))
        self._paint_zone()
        return page

    def set_method(self, method: str):
        self.method = method
        for m, tab in self.tabs.items():
            active = m == method
            tab.config(bg=CARD if active else SEG_BG, fg=TEXT if active else MUTED)
        self.pages[method].tkraise()
        if method == "upload":
            self.ink_row.pack_forget()
        else:
            self.ink_row.pack(fill="x", pady=(self.px(12), 0), after=self.holder)
        if method == "type":
            self.text_entry.focus_set()
        else:
            self.top.focus_set()
        self._update_adopt()

    # ---- type ------------------------------------------------------------

    def _schedule_previews(self):
        if self._job:
            self.top.after_cancel(self._job)
        self._job = self.top.after(120, self._update_previews)

    def _update_previews(self):
        self._job = None
        text = self.text_var.get().strip()
        shown = text or ("Your Name" if self.kind == "signature" else "YN")
        color = self.ink if text else "#B9BECB"
        max_w, max_h = self.card_w - self.px(20), self.card_h - self.px(12)
        for i, (style, (card, label)) in enumerate(zip(self.styles, self.cards)):
            img = render_typed(shown, style["path"], color, size=round(self.card_h * 0.6))
            if img is not None:
                photo = ImageTk.PhotoImage(fit_image(img, max_w, max_h), master=self.top)
                self._photos[f"style{i}"] = photo
                label.config(image=photo)
            card.config(highlightbackground=ACCENT if i == self.style_i else "#E4E7EE")
        self._update_adopt()

    def set_style(self, index: int):
        self.style_i = index
        for i, (card, _label) in enumerate(self.cards):
            card.config(highlightbackground=ACCENT if i == index else "#E4E7EE")

    def set_ink(self, color: str):
        self.ink = color
        self._paint_swatches()
        for item in self.stroke_items:
            self.pad.itemconfig(item, fill=color)
        self._update_previews()

    def _paint_swatches(self):
        S = self.px
        for color, sw in self.swatches.items():
            sw.delete("all")
            if color == self.ink:
                sw.create_oval(S(1), S(1), S(23), S(23), outline=ACCENT, width=max(1, S(2)))
            sw.create_oval(S(5), S(5), S(19), S(19), fill=color, outline=color)

    # ---- draw ------------------------------------------------------------

    def _layout_pad(self, event):
        S, w, h = self.px, event.width, event.height
        base = h * 0.70
        self.pad.coords(self.pad_line, S(40), base, w - S(24), base)
        self.pad.coords(self.pad_x, S(24), base - S(1))
        self.pad.coords(self.pad_hint, w / 2, h * 0.36)

    def _layout_zone(self, event):
        self.zone_w, self.zone_h = event.width, event.height
        self._paint_zone()

    def _pen_down(self, e):
        self.pad.itemconfig(self.pad_hint, state="hidden")
        self.strokes.append([(e.x, e.y)])
        self.stroke_items.append(self.pad.create_line(
            e.x, e.y, e.x + 0.1, e.y, fill=self.ink, width=self.pen_w, capstyle="round", joinstyle="round",
            smooth=True, splinesteps=10))
        self._update_adopt()

    def _pen_move(self, e):
        if not self.strokes:
            return
        points = self.strokes[-1]
        lx, ly = points[-1]
        if (e.x - lx) ** 2 + (e.y - ly) ** 2 < 4:
            return
        points.append((e.x, e.y))
        self.pad.coords(self.stroke_items[-1], *[v for p in points for v in p])

    def clear_pad(self):
        for item in self.stroke_items:
            self.pad.delete(item)
        self.strokes, self.stroke_items = [], []
        self.pad.itemconfig(self.pad_hint, state="normal")
        self._update_adopt()

    # ---- upload ----------------------------------------------------------

    def _paint_zone(self, active: bool = False):
        S, z = self.px, self.zone
        w, h = self.zone_w, self.zone_h
        z.delete("all")
        z.create_rectangle(S(3), S(3), w - S(3), h - S(3), outline=ACCENT if active else "#B4BACB", dash=(6, 4))
        if active:
            z.create_text(w / 2, h / 2, text="Release to use this picture", font=self.f.body_bold, fill=ACCENT)
        elif self.upload_img is not None:
            photo = ImageTk.PhotoImage(fit_image(self.upload_img, w - S(48), h - S(56)), master=self.top)
            self._photos["upload"] = photo
            z.create_image(w / 2, (h - S(22)) / 2, image=photo)
            z.create_text(w / 2, h - S(16), text="Click or drop to use a different picture", font=self.f.small,
                          fill=MUTED)
        else:
            first = "Drop a picture of your signature here" if self.zone_drop else "Click to choose a picture"
            z.create_text(w / 2, h / 2 - S(11), text=first, font=self.f.body_bold, fill=TEXT)
            z.create_text(w / 2, h / 2 + S(13), text="PNG or JPG, ideally dark ink on white paper",
                          font=self.f.small, fill=MUTED)

    def choose_image(self):
        path = filedialog.askopenfilename(parent=self.top, title="Choose a picture of your signature",
                                          filetypes=IMAGE_TYPES)
        if path:
            self.load_upload(path)

    def _on_image_drop(self, paths, _x, _y):
        pictures = [p for p in paths if p.lower().endswith(IMAGE_EXTS)]
        if pictures:
            self.load_upload(pictures[0])
        else:
            messagebox.showerror(APP_NAME, "Drop a picture file (PNG or JPG).", parent=self.top)

    def load_upload(self, path: str):
        try:
            self.upload_src = load_image_file(path)
        except PdfLockError as e:
            messagebox.showerror(APP_NAME, str(e), parent=self.top)
            return
        self._process_upload()

    def _process_upload(self):
        if self.upload_src is None:
            return
        img = self.upload_src
        self.upload_img = trim(make_white_transparent(img)) if self.remove_bg.get() else img
        self._paint_zone()
        self._update_adopt()

    # ---- finish ----------------------------------------------------------

    def _ready(self) -> bool:
        if self.method == "type":
            return bool(self.text_var.get().strip())
        if self.method == "draw":
            return bool(self.strokes)
        return self.upload_img is not None

    def _update_adopt(self):
        self.adopt_btn.set_enabled(self._ready())

    def adopt(self):
        if not self._ready():
            return
        if self.method == "type":
            text = self.text_var.get().strip()
            style = self.styles[self.style_i]
            img = render_typed(text, style["path"], self.ink, size=220)
            meta = {"method": "type", "style": style["name"], "color": self.ink, "text": text}
        elif self.method == "draw":
            img = render_strokes(self.strokes, self.ink, self.pen_w)
            meta = {"method": "draw", "color": self.ink}
        else:
            img = self.upload_img
            meta = {"method": "upload"}
        if img is None:
            return
        self.store.settings["ink"] = self.ink
        self.store.adopt(self.kind, img, meta, self.remember.get())
        self.result = img
        self.top.grab_release()
        self.top.destroy()

    def cancel(self):
        self.result = None
        self.top.grab_release()
        self.top.destroy()


def adopt(parent, kind: str, store: SignatureStore):
    """Open the adopt window and return the new picture, or None if it was cancelled."""
    return AdoptDialog(parent, kind, store).result
