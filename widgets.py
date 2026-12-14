"""Drawn widgets for PQC PDF Lock's windows: rounded boxes and buttons, tabs, a switch, text boxes and icons.

Tk draws curves without smoothing, so every rounded corner and icon here is drawn with Pillow at several
times its size and then shrunk, which smooths its edges. A box is drawn in nine pieces (four corner pictures,
four straight edges and the middle), so it can change size without anything being drawn again.
"""

from __future__ import annotations

import math
import os
import tkinter as tk
from tkinter import font as tkfont
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from pdf_common import (
    ACCENT, ACCENT_HOVER, ACCENT_PRESS, ACCENT_RING, ACCENT_SOFT, BORDER, BORDER_STRONG, CARD, DISABLED_BG,
    ERROR, ERROR_SOFT, FIELD_BG, FIELD_BORDER, MUTED, NOTE_BG, NOTE_FG, SEG_BG, SUBTLE, SUCCESS, SUCCESS_SOFT,
    TEXT, WARN, get_fonts, shorten, ui_scale,
)

SS = 4  # shapes are drawn this many times bigger, then shrunk
_KEEP = object()  # "leave this setting as it is"
ICON_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "packaging", "icons", "pqc-pdf-lock.ico")


# --------------------------------------------------------------------------
# Pictures
# --------------------------------------------------------------------------


def _store(widget) -> dict:
    """Pictures and fonts made for this window's Tk (a picture belongs to the Tk it was made in)."""
    root = widget._root()
    store = getattr(root, "_pqc_widget_store", None)
    if store is None:
        store = root._pqc_widget_store = {}
    return store


def _cached(widget, key, make):
    store = _store(widget)
    if key not in store:
        store[key] = make()
    return store[key]


def rgb(widget, color: str) -> tuple:
    r, g, b = widget.winfo_rgb(color)
    return r >> 8, g >> 8, b >> 8


def font_of(widget, spec) -> tkfont.Font:
    """A Font for measuring text, made once per font."""
    if isinstance(spec, tkfont.Font):
        return spec
    return _cached(widget, ("font", spec), lambda: tkfont.Font(widget._root(), font=spec))


def fit_text(widget, font, text: str, width: int) -> str:
    """text, shortened in the middle with an ellipsis if it's wider than width pixels."""
    f = font_of(widget, font)
    if f.measure(text) <= width:
        return text
    best, lo, hi = "…", 1, len(text) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = shorten(text, mid)
        if f.measure(candidate) <= width:
            best, lo = candidate, mid + 1
        else:
            hi = mid - 1
    return best


def _photo(widget, image: Image.Image) -> ImageTk.PhotoImage:
    return ImageTk.PhotoImage(image, master=widget._root())


def _shrink(big: Image.Image, w: int, h: int) -> Image.Image:
    return big.resize((w, h), Image.Resampling.BOX)  # averages each block of pixels: smooth, no halos


def _rounded(widget, w, h, r, fill, border=None, bw=0, outside=None) -> Image.Image:
    """A w x h rounded rectangle. Its corners are see-through unless outside is given."""
    W, H, R = w * SS, h * SS, r * SS
    f = rgb(widget, fill) + (255,)
    back = rgb(widget, outside) + (255,) if outside else f[:3] + (0,)
    big = Image.new("RGBA", (W, H), back)
    d = ImageDraw.Draw(big)
    if border and bw:
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=R, fill=rgb(widget, border) + (255,))
        i = bw * SS
        d.rounded_rectangle([i, i, W - 1 - i, H - 1 - i], radius=max(0, R - i), fill=f)
    else:
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=R, fill=f)
    return _shrink(big, w, h)


def rounded_image(widget, w, h, r, fill, border=None, bw=0, outside=None) -> ImageTk.PhotoImage:
    key = ("rounded", w, h, r, fill, border, bw, outside)
    return _cached(widget, key, lambda: _photo(widget, _rounded(widget, w, h, r, fill, border, bw, outside)))


def _corners(widget, r, fill, border, bw, outside):
    """The four corners of a rounded box, as pictures: top left, top right, bottom left, bottom right."""
    def make():
        n = 2 * r
        im = _rounded(widget, n, n, r, fill, border, bw, outside).convert("RGB")
        boxes = ((0, 0, r, r), (r, 0, n, r), (0, r, r, n), (r, r, n, n))
        return tuple(_photo(widget, im.crop(b)) for b in boxes)

    return _cached(widget, ("corners", r, fill, border, bw, outside), make)


def _with_shadow(widget, w, h, r, fill, border=None, bw=0, blur=1.6, drop=1.0, alpha=0.16):
    """A rounded rectangle on a soft shadow. Returns (picture, margin around the rectangle)."""
    S = ui_scale(widget)
    m = max(2, round(4 * S))
    W, H = w + 2 * m, h + 2 * m
    mask = Image.new("L", (W, H), 0)
    dy = round(drop * S)
    ImageDraw.Draw(mask).rounded_rectangle([m, m + dy, m + w - 1, m + h - 1 + dy], radius=r, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(blur * S)).point(lambda a: round(a * alpha))
    img = Image.new("RGBA", (W, H), (16, 24, 40, 0))
    img.putalpha(mask)
    img.alpha_composite(_rounded(widget, w, h, r, fill, border, bw), (m, m))
    return _photo(widget, img), m


def _bezier(p0, p1, p2, steps=10):
    return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
             (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1])
            for t in (i / steps for i in range(1, steps + 1))]


def _shield():
    top, side, low = 2.6, 5.7, 11.2
    pts = [(12, top), (19.6, side), (19.6, low)]
    pts += _bezier((19.6, low), (19.6, 17.8), (12, 21.4))
    pts += _bezier((12, 21.4), (4.4, 17.8), (4.4, low))
    pts += [(4.4, side)]
    return pts


def _draw_icon(name: str, n: int, color: tuple, weight: float) -> Image.Image:
    """Icon `name`, drawn on a 24 x 24 grid scaled to n x n pixels, in one color on a see-through background."""
    img = Image.new("RGBA", (n, n), color + (0,))
    d = ImageDraw.Draw(img)
    u = n / 24.0
    sw = weight * u
    width = max(1, round(sw))
    c = color + (255,)

    def at(x, y, r):  # a filled circle, in pixels
        d.ellipse([x - r, y - r, x + r, y + r], fill=c)

    def dot(x, y, r):
        at(x * u, y * u, r * u)

    def line(*pts, closed=False):
        p = [(x * u, y * u) for x, y in pts]
        if closed:
            p += p[:2]  # go round once more, so the first corner is rounded too
        d.line(p, fill=c, width=width, joint="curve")
        if not closed:
            for x, y in (p[0], p[-1]):
                at(x, y, sw / 2)

    def arc(cx, cy, r, a0, a1):
        R = r * u + sw / 2
        d.arc([cx * u - R, cy * u - R, cx * u + R, cy * u + R], a0, a1, fill=c, width=width)
        for a in (a0, a1):
            t = math.radians(a)
            at((cx + r * math.cos(t)) * u, (cy + r * math.sin(t)) * u, sw / 2)

    def ring(cx, cy, r):
        R = r * u + sw / 2
        d.ellipse([cx * u - R, cy * u - R, cx * u + R, cy * u + R], outline=c, width=width)

    def box(x0, y0, x1, y1, r):
        h = sw / 2
        d.rounded_rectangle([x0 * u - h, y0 * u - h, x1 * u + h, y1 * u + h], radius=r * u + h, outline=c,
                            width=width)

    def star(cx, cy, r):
        pts = []
        for i in range(8):
            a = math.radians(-90 + i * 45)
            rad = r if i % 2 == 0 else r * 0.32
            pts.append(((cx + rad * math.cos(a)) * u, (cy + rad * math.sin(a)) * u))
        d.polygon(pts, fill=c)

    def eye():
        top = [(12 + 10 * t, 12 - 7 * (1 - t * t)) for t in (i / 12 - 1 for i in range(25))]
        bottom = [(x, 24 - y) for x, y in reversed(top[1:-1])]
        line(*(top + bottom), closed=True)
        ring(12, 12, 3)

    if name == "lock":
        box(5, 11, 19, 20.5, 2.2)
        line((8, 11), (8, 7.5))
        line((16, 11), (16, 7.5))
        arc(12, 7.5, 4, 180, 360)
        dot(12, 15.75, 1.4)
    elif name == "unlock":
        box(5, 11, 19, 20.5, 2.2)
        line((8, 11), (8, 7))
        arc(12, 7, 4, 180, 330)
        dot(12, 15.75, 1.4)
    elif name == "pen":
        line((15.5, 4.5), (19.5, 8.5), (9, 19), (4.2, 19.8), (5, 15), closed=True)
        line((13.5, 6.5), (17.5, 10.5))
    elif name in ("file", "file-text"):
        line((14, 3), (6, 3), (6, 21), (18, 21), (18, 7), closed=True)
        line((14, 3), (14, 7), (18, 7))
        if name == "file-text":
            line((9.5, 12.5), (14.5, 12.5))
            line((9.5, 16.5), (14.5, 16.5))
    elif name in ("shield", "shield-check"):
        line(*_shield(), closed=True)
        if name == "shield-check":
            line((8.8, 12), (11, 14.2), (15.3, 9.9))
    elif name == "eye":
        eye()
    elif name == "eye-off":
        eye()
        line((4, 4), (20, 20))
    elif name == "sparkle":
        star(10, 13.5, 7.8)
        star(18.5, 5.5, 3.6)
    elif name == "check":
        line((5, 12.5), (10, 17.5), (19, 7))
    elif name == "check-circle":
        ring(12, 12, 9.5)
        line((8, 12.3), (11, 15.2), (16.2, 9.6))
    elif name == "info":
        ring(12, 12, 9.5)
        dot(12, 7.9, 1.3)
        line((12, 11), (12, 16.5))
    elif name == "alert":
        ring(12, 12, 9.5)
        line((12, 7.2), (12, 12.8))
        dot(12, 16.4, 1.3)
    elif name == "folder":
        line((3, 6), (9.5, 6), (11.5, 8.5), (21, 8.5), (21, 19), (3, 19), closed=True)
    elif name == "external":
        line((18.5, 13.5), (18.5, 19.5), (4.5, 19.5), (4.5, 5.5), (10.5, 5.5))
        line((14, 4), (20, 4), (20, 10))
        line((20, 4), (11, 13))
    elif name == "download":
        line((4, 15), (4, 19.5), (20, 19.5), (20, 15))
        line((12, 3.5), (12, 14.5))
        line((7.5, 10), (12, 14.5), (16.5, 10))
    elif name == "x":
        line((6.5, 6.5), (17.5, 17.5))
        line((17.5, 6.5), (6.5, 17.5))
    elif name == "undo":
        line((4.5, 9), (14.5, 9))
        arc(14.5, 13.75, 4.75, 270, 450)
        line((14.5, 18.5), (8.5, 18.5))
        line((8, 5.5), (4.5, 9), (8, 12.5))
    else:
        raise ValueError(f"no icon called {name!r}")
    return img


def icon(widget, name: str, size: int, color: str, weight: float = 1.9) -> ImageTk.PhotoImage:
    """An icon, size x size pixels, in color, on a see-through background."""
    def make():
        k = SS * (2 if size <= 24 else 1)
        big = _draw_icon(name, size * k, rgb(widget, color), weight)
        return _photo(widget, _shrink(big, size, size))

    return _cached(widget, ("icon", name, size, color, weight), make)


def icon_tile(widget, name: str, size: int, color: str, tile: str, radius=None) -> ImageTk.PhotoImage:
    """An icon on a small rounded tile (a circle when radius is half the size), on a see-through background."""
    def make():
        img = _rounded(widget, size, size, round(size * 0.26) if radius is None else radius, tile)
        isz = round(size * 0.56)
        k = SS * 2
        glyph = _shrink(_draw_icon(name, isz * k, rgb(widget, color), 1.8), isz, isz)
        off = (size - isz) // 2
        img.alpha_composite(glyph, (off, off))
        return _photo(widget, img)

    return _cached(widget, ("tile", name, size, color, tile, radius), make)


def radio_image(widget, size: int, on: bool) -> ImageTk.PhotoImage:
    """A round radio button, on or off, on a see-through background."""
    def make():
        n = size * SS * 2
        img = Image.new("RGBA", (n, n), rgb(widget, ACCENT) + (0,))
        d = ImageDraw.Draw(img)
        ring_w = max(1.3, size / 10) * SS * 2
        d.ellipse([0, 0, n - 1, n - 1], fill=rgb(widget, ACCENT if on else BORDER_STRONG) + (255,))
        d.ellipse([ring_w, ring_w, n - 1 - ring_w, n - 1 - ring_w], fill=(255, 255, 255, 255))
        if on:
            r = n * 0.24
            d.ellipse([n / 2 - r, n / 2 - r, n / 2 + r, n / 2 + r], fill=rgb(widget, ACCENT) + (255,))
        return _photo(widget, _shrink(img, size, size))

    return _cached(widget, ("radio", size, on), make)


def dashed_box_image(widget, w, h, r, border, fill, outside, dash=6, gap=4, bw=1) -> ImageTk.PhotoImage:
    """A w x h rounded box with a dashed edge (solid round corners), as one picture."""
    def make():
        W, H, R, k = w * SS, h * SS, r * SS, SS
        big = Image.new("RGB", (W, H), rgb(widget, outside))
        d = ImageDraw.Draw(big)
        d.rounded_rectangle([0, 0, W - 1, H - 1], radius=R, fill=rgb(widget, border))
        i = bw * k
        d.rounded_rectangle([i, i, W - 1 - i, H - 1 - i], radius=max(0, R - i), fill=rgb(widget, fill))
        f = rgb(widget, fill)
        for length, across in ((W - 2 * R, True), (H - 2 * R, False)):  # cut gaps into the straight edges
            count = max(1, round((length / k + gap) / (dash + gap)))
            step = (length - dash * k) / (count - 1) if count > 1 else length
            for n in range(count - 1):
                a = R + n * step + dash * k
                b = R + (n + 1) * step
                if across:
                    d.rectangle([a, 0, b - 1, i], fill=f)
                    d.rectangle([a, H - 1 - i, b - 1, H - 1], fill=f)
                else:
                    d.rectangle([0, a, i, b - 1], fill=f)
                    d.rectangle([W - 1 - i, a, W - 1, b - 1], fill=f)
        return _photo(widget, _shrink(big, w, h))

    return _cached(widget, ("dashed", w, h, r, border, fill, outside, dash, gap, bw), make)


def swatch_image(widget, size: int, color: str, chosen: bool) -> ImageTk.PhotoImage:
    """A round ink sample; a ring around it when it's the chosen one."""
    def make():
        n = size * SS * 2
        img = Image.new("RGBA", (n, n), rgb(widget, color) + (0,))
        d = ImageDraw.Draw(img)
        if chosen:
            ring = max(2, round(2 * ui_scale(widget))) * SS * 2
            d.ellipse([0, 0, n - 1, n - 1], fill=rgb(widget, ACCENT) + (255,))
            d.ellipse([ring, ring, n - 1 - ring, n - 1 - ring], fill=(0, 0, 0, 0))
        m = n * 5 / 24
        d.ellipse([m, m, n - 1 - m, n - 1 - m], fill=rgb(widget, color) + (255,))
        return _photo(widget, _shrink(img, size, size))

    return _cached(widget, ("swatch", size, color, chosen), make)


def app_logo(widget, size: int) -> ImageTk.PhotoImage:
    """The app's icon (the indigo tile with a padlock), for the window's header."""
    def make():
        try:
            with Image.open(ICON_FILE) as im:
                im.load()
                img = im.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        except (OSError, ValueError):  # running without the packaging folder: draw a plain one
            img = _rounded(widget, size, size, round(size * 0.24), ACCENT)
            isz = round(size * 0.62)
            glyph = _shrink(_draw_icon("lock", isz * SS, (255, 255, 255), 2.3), isz, isz)
            img.alpha_composite(glyph, ((size - isz) // 2, (size - isz) // 2))
        return _photo(widget, img)

    return _cached(widget, ("logo", size), make)


# --------------------------------------------------------------------------
# Rounded boxes
# --------------------------------------------------------------------------


def recolor(widget, old: str, new: str) -> None:
    """Give widget and everything in it the background new where it was old (other colors are kept)."""
    if isinstance(widget, RoundBox):  # a box inside: only the color around it changes, not its own
        if widget.outside.lower() == old.lower():
            widget.set_outside(new)
        return
    try:
        if str(widget.cget("bg")).lower() == old.lower():
            if isinstance(widget, tk.Canvas):
                tk.Canvas.configure(widget, bg=new)
            else:
                widget.configure(bg=new)
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        recolor(child, old, new)


def bind_tree(widget, sequence: str, func) -> None:
    """Bind func on widget and everything inside it, except buttons, text boxes and switches (which have their
    own clicks)."""
    widget.bind(sequence, func, add="+")
    for child in widget.winfo_children():
        if not isinstance(child, (Button, InputBox, Switch)):
            bind_tree(child, sequence, func)


class RoundBox(tk.Canvas):
    """A rounded rectangle that can change size and colors.

    Put content on it as canvas items, or in the frame body() returns: the box then grows and shrinks with
    that frame. fill=None means no fill of its own (the color around it shows through).
    """

    def __init__(self, master, *, fill=CARD, border=BORDER, border_width=1, radius=10, outside=None,
                 dash=None, width=1, height=1, cursor=""):
        outside = outside or master.cget("bg")
        super().__init__(master, width=width, height=height, bg=outside, highlightthickness=0, bd=0,
                         cursor=cursor, takefocus=0)
        self.outside = outside
        self.radius = radius
        self._style = [fill, border, border_width, dash]
        self._size = (0, 0)
        self._body = None
        self.bind("<Configure>", self._on_configure, add="+")

    @property
    def fill(self) -> str:
        return self._style[0] or self.outside

    def set_style(self, fill=_KEEP, border=_KEEP, border_width=_KEEP, dash=_KEEP):
        old = self.fill
        for i, value in enumerate((fill, border, border_width, dash)):
            if value is not _KEEP:
                self._style[i] = value
        if self._body is not None and self.fill.lower() != old.lower():
            recolor(self._body, old, self.fill)
        self._draw()

    def set_outside(self, color: str):
        old = self.fill
        self.outside = color
        tk.Canvas.configure(self, bg=color)
        if self._body is not None and self.fill.lower() != old.lower():
            recolor(self._body, old, self.fill)
        self._draw()

    def body(self, padx=0, pady=0) -> tk.Frame:
        """A frame inside the box, padx and pady in from its edges. The box grows and shrinks with it."""
        frame = tk.Frame(self, bg=self.fill)
        frame.pack(fill="both", expand=True, padx=padx, pady=pady)  # packed, so the box asks for its size
        self._body = frame
        return frame

    def _on_configure(self, event):
        self._size = (event.width, event.height)
        self._draw()
        self.on_resize(event.width, event.height)

    def on_resize(self, w: int, h: int):
        """For boxes that lay out their own canvas items."""

    def _rect(self, x0, y0, x1, y1, color):
        if x1 > x0 and y1 > y0:
            self.create_rectangle(x0, y0, x1, y1, fill=color, outline="", width=0, tags="box")

    def _draw(self):
        self.delete("box")
        w, h = self._size
        if w < 2 or h < 2:
            return
        fill, border, bw, dash = self._style
        fill = fill or self.outside
        bw = bw if border else 0
        r = max(0, min(self.radius, w // 2, h // 2))
        self._rect(r, 0, w - r, h, fill)
        self._rect(0, r, w, h - r, fill)
        if bw:
            edges = ((r, 0, w - r, bw), (r, h - bw, w - r, h), (0, r, bw, h - r), (w - bw, r, w, h - r))
            for x0, y0, x1, y1 in edges:
                if dash:
                    self._dashes(x0, y0, x1, y1, border, *dash)
                else:
                    self._rect(x0, y0, x1, y1, border)
        if r:
            tl, tr, bl, br = _corners(self, r, fill, border if bw else None, bw, self.outside)
            for img, x, y in ((tl, 0, 0), (tr, w - r, 0), (bl, 0, h - r), (br, w - r, h - r)):
                self.create_image(x, y, image=img, anchor="nw", tags="box")
        self.tag_lower("box")

    def _dashes(self, x0, y0, x1, y1, color, dash, gap):
        across = (x1 - x0) >= (y1 - y0)
        length = (x1 - x0) if across else (y1 - y0)
        count = max(1, round((length + gap) / (dash + gap)))
        step = (length - dash) / (count - 1) if count > 1 else 0
        for i in range(count):
            a = round(i * step)
            if across:
                self._rect(x0 + a, y0, min(x1, x0 + a + dash), y1, color)
            else:
                self._rect(x0, y0 + a, x1, min(y1, y0 + a + dash), color)


# --------------------------------------------------------------------------
# Buttons
# --------------------------------------------------------------------------


class Button(RoundBox):
    """A rounded button. kind: primary, secondary, toolbar (flat until pointed at), danger or link."""

    STYLES = {
        "primary": {"fill": ACCENT, "hover": ACCENT_HOVER, "press": ACCENT_PRESS, "fg": "#FFFFFF",
                    "off_fill": DISABLED_BG, "off_fg": "#FFFFFF", "ring": ACCENT_RING},
        "secondary": {"fill": CARD, "hover": "#F3F4F8", "press": "#E9EBF1", "fg": TEXT, "border": BORDER_STRONG,
                      "off_fill": CARD, "off_fg": SUBTLE, "ring": ACCENT},
        "toolbar": {"fill": None, "hover": "#ECEEF3", "press": "#E1E4EB", "fg": TEXT, "off_fg": SUBTLE,
                    "ring": ACCENT},
        "danger": {"fill": None, "hover": ERROR_SOFT, "press": "#F8D9D9", "fg": ERROR, "off_fg": SUBTLE,
                   "ring": ERROR},
        "link": {"fill": None, "hover": ACCENT_SOFT, "press": "#E0E4FF", "fg": ACCENT, "off_fg": SUBTLE,
                 "ring": ACCENT},
    }

    def __init__(self, master, text, command, kind="primary", font=None, padx=14, pady=6, icon=None,
                 radius=None, outside=None, icon_size=None):
        S = ui_scale(master)
        self._S = S
        self._st = self.STYLES[kind]
        self.kind = kind
        self._font = font or get_fonts(master).button
        self._fontobj = font_of(master, self._font)
        self._text = text
        self._icon = icon
        self._icon_size = icon_size or round(16 * S)
        self._padx, self._pady = padx, pady
        self._gap = round(7 * S)
        self._command = command
        self._enabled = True
        self._hover = self._pressed = self._focused = False
        line = self._fontobj.metrics("linespace")
        h = max(line, self._icon_size if icon else 0) + 2 * pady
        r = radius if radius is not None else min(h // 2, round(8 * S))
        super().__init__(master, fill=self._st["fill"], border=self._st.get("border"), radius=r,
                         outside=outside, width=self._natural_width(), height=h, cursor="hand2")
        tk.Canvas.configure(self, takefocus=1)
        self._text_id = self.create_text(0, 0, text=text, font=self._font, fill=self._st["fg"])
        self._icon_id = self.create_image(0, 0)
        self.bind("<Enter>", lambda e: self._set(hover=True), add="+")
        self.bind("<Leave>", lambda e: self._set(hover=False, pressed=False), add="+")
        self.bind("<ButtonPress-1>", self._press, add="+")
        self.bind("<ButtonRelease-1>", self._release, add="+")
        self.bind("<space>", self._key)
        self.bind("<Return>", self._key)
        self.bind("<FocusIn>", lambda e: self._set(focused=True), add="+")
        self.bind("<FocusOut>", lambda e: self._set(focused=False), add="+")
        self._paint()

    def _natural_width(self) -> int:
        tw = self._fontobj.measure(self._text) if self._text else 0
        iw = self._icon_size if self._icon else 0
        gap = self._gap if (self._text and self._icon) else 0
        return tw + iw + gap + 2 * self._padx

    def configure(self, cnf=None, **kw):
        if cnf is not None and not isinstance(cnf, dict):
            return tk.Canvas.configure(self, cnf)
        kw = {**(cnf or {}), **kw}
        text = kw.pop("text", None)
        new_icon = kw.pop("icon", _KEEP)
        if kw:
            tk.Canvas.configure(self, **kw)
        changed = False
        if text is not None and text != self._text:
            self._text = text
            self.itemconfigure(self._text_id, text=text)
            changed = True
        if new_icon is not _KEEP and new_icon != self._icon:
            self._icon = new_icon
            changed = True
        if changed:
            tk.Canvas.configure(self, width=self._natural_width())
            self._paint()
            self.on_resize(*self._size)

    config = configure

    def cget(self, key):
        return self._text if key == "text" else tk.Canvas.cget(self, key)

    __getitem__ = cget

    def on_resize(self, w, h):
        tw = self._fontobj.measure(self._text) if self._text else 0
        iw = self._icon_size if self._icon else 0
        gap = self._gap if (self._text and self._icon) else 0
        x = (w - (tw + iw + gap)) / 2
        self.coords(self._icon_id, round(x + iw / 2), round(h / 2))
        self.coords(self._text_id, round(x + iw + gap + tw / 2), round(h / 2))

    def _paint(self):
        st = self._st
        if not self._enabled:
            fill, fg = st.get("off_fill", st["fill"]), st["off_fg"]
        else:
            fill = st["press"] if self._pressed else st["hover"] if self._hover else st["fill"]
            fg = st["fg"]
        border, bw = st.get("border"), max(1, round(self._S))
        if self._focused and self._enabled:
            border, bw = st["ring"], max(2, round(2 * self._S))
        self.set_style(fill=fill, border=border, border_width=bw)
        self.itemconfigure(self._text_id, fill=fg)
        self.itemconfigure(self._icon_id, image=icon(self, self._icon, self._icon_size, fg) if self._icon else "")
        tk.Canvas.configure(self, cursor="hand2" if self._enabled else "arrow")

    def _set(self, **states):
        changed = False
        for name, value in states.items():
            if getattr(self, "_" + name) != value:
                setattr(self, "_" + name, value)
                changed = True
        if changed:
            self._paint()

    def _press(self, _event):
        if self._enabled:
            self._set(pressed=True)

    def _release(self, event):
        was = self._pressed
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        self._set(pressed=False)
        if was and inside:
            self._fire()

    def _key(self, _event):
        self._fire()
        return "break"

    def _fire(self):
        if self._enabled and self._command:
            self._command()
        return "break"

    def set_enabled(self, enabled: bool):
        enabled = bool(enabled)
        if enabled != self._enabled:
            self._enabled = enabled
            self._pressed = False
            self._paint()

    @property
    def enabled(self) -> bool:
        return self._enabled


FlatButton = Button  # the name the signing windows use


# --------------------------------------------------------------------------
# Tabs, switch, badge, notes
# --------------------------------------------------------------------------


class Segmented(tk.Canvas):
    """A row of options, one chosen, like tabs: a rounded track with a white pill under the chosen one.

    options: (key, label, icon name or None). command(key) is called when the person picks another one.
    """

    def __init__(self, master, options, command, width, font=None, height=None, outside=None):
        S = ui_scale(master)
        self._S = S
        self.options = list(options)
        self.command = command
        self._font = font or get_fonts(master).label
        h = height or round(40 * S)
        outside = outside or master.cget("bg")
        super().__init__(master, width=width, height=h, bg=outside, highlightthickness=0, bd=0, takefocus=1,
                         cursor="hand2")
        self.outside = outside
        self._box_w, self._box_h = width, h
        self._pad = max(2, round(3 * S))
        self._seg = (width - 2 * self._pad) / len(self.options)
        r = round(10 * S)
        self._track = rounded_image(self, width, h, r, SEG_BG, outside=outside)
        self.create_image(0, 0, image=self._track, anchor="nw")
        self._ring = _photo(self, self._ring_picture(width, h, r))
        self._ring_id = self.create_image(0, 0, image=self._ring, anchor="nw", state="hidden")
        pill_w, pill_h = round(self._seg), h - 2 * self._pad
        self._pill, self._m = _with_shadow(self, pill_w, pill_h, r - self._pad, CARD)
        self._pill_id = self.create_image(0, 0, image=self._pill, anchor="nw")
        self._isz = round(16 * S)
        self._items = []
        for key, label, icon_name in self.options:
            t = self.create_text(0, 0, text=label, font=self._font, fill=MUTED)
            ic = self.create_image(0, 0) if icon_name else None
            self._items.append((t, ic))
        self.index = 0
        self._hover = None
        self._anim = None
        self._pill_x = self._x_for(0)
        self.coords(self._pill_id, self._pill_x, self._pad - self._m)
        self._layout()
        self._paint()
        self.bind("<Button-1>", lambda e: self._pick(self._index_at(e.x)))
        self.bind("<Motion>", lambda e: self._set_hover(self._index_at(e.x)))
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self.bind("<Left>", lambda e: self._pick(max(0, self.index - 1)))
        self.bind("<Right>", lambda e: self._pick(min(len(self.options) - 1, self.index + 1)))
        self.bind("<FocusIn>", lambda e: self.itemconfigure(self._ring_id, state="normal"))
        self.bind("<FocusOut>", lambda e: self.itemconfigure(self._ring_id, state="hidden"))

    def _ring_picture(self, w, h, r):
        bw = max(2, round(2 * self._S))
        big = Image.new("RGBA", (w * SS, h * SS), rgb(self, ACCENT) + (0,))
        ImageDraw.Draw(big).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], radius=r * SS,
                                              outline=rgb(self, ACCENT) + (255,), width=bw * SS)
        return _shrink(big, w, h)

    def _x_for(self, index: int) -> float:
        return self._pad + self._seg * index - self._m

    def _index_at(self, x: int) -> int:
        return max(0, min(len(self.options) - 1, int((x - self._pad) // self._seg)))

    def _layout(self):
        f = font_of(self, self._font)
        gap = round(7 * self._S)
        for i, (t, ic) in enumerate(self._items):
            label = self.options[i][1]
            cx = self._pad + self._seg * (i + 0.5)
            tw = f.measure(label)
            iw = self._isz + gap if ic else 0
            x = cx - (tw + iw) / 2
            if ic:
                self.coords(ic, round(x + self._isz / 2), round(self._box_h / 2))
            self.coords(t, round(x + iw + tw / 2), round(self._box_h / 2))

    def _paint(self):
        for i, (t, ic) in enumerate(self._items):
            chosen = i == self.index
            color = TEXT if chosen or i == self._hover else MUTED
            self.itemconfigure(t, fill=color)
            if ic:
                name = self.options[i][2]
                self.itemconfigure(ic, image=icon(self, name, self._isz, ACCENT if chosen else color))

    def _set_hover(self, index):
        if index != self._hover:
            self._hover = index
            self._paint()

    def _pick(self, index: int):
        if index == self.index:
            return
        key = self.options[index][0]
        if self.command:
            self.command(key)  # the window decides; it calls select() if the change goes ahead
        else:
            self.select(key)

    def select(self, key, animate=True):
        index = next(i for i, o in enumerate(self.options) if o[0] == key)
        if index == self.index:
            return
        self.index = index
        self._paint()
        target = self._x_for(index)
        if self._anim:
            self.after_cancel(self._anim)
            self._anim = None
        if not animate:
            self._pill_x = target
            self.coords(self._pill_id, round(target), self._pad - self._m)
            return
        start, steps = self._pill_x, 9

        def step(i=1):
            t = i / steps
            ease = 1 - (1 - t) ** 3
            self._pill_x = start + (target - start) * ease
            self.coords(self._pill_id, round(self._pill_x), self._pad - self._m)
            self._anim = self.after(14, step, i + 1) if i < steps else None

        step()

    @property
    def value(self):
        return self.options[self.index][0]


class Switch(tk.Frame):
    """An on/off switch with its label. variable is a BooleanVar; command() runs after each change."""

    def __init__(self, master, text, variable, command=None, font=None):
        bg = master.cget("bg")
        super().__init__(master, bg=bg)
        S = ui_scale(master)
        self._S = S
        self.var = variable
        self.command = command
        self._box_w, self._box_h = round(36 * S), round(20 * S)
        self._inset = max(2, round(2 * S))
        self._c = tk.Canvas(self, width=self._box_w, height=self._box_h, bg=bg, highlightthickness=0, bd=0,
                            cursor="hand2", takefocus=1)
        self._c.pack(side="left")
        self.label = tk.Label(self, text=text, font=font or get_fonts(master).body, bg=bg, fg=TEXT,
                              cursor="hand2")
        self.label.pack(side="left", padx=(round(9 * S), 0))
        r = self._box_h // 2
        self._on = rounded_image(self, self._box_w, self._box_h, r, ACCENT)
        self._on_hover = rounded_image(self, self._box_w, self._box_h, r, ACCENT_HOVER)
        self._off = rounded_image(self, self._box_w, self._box_h, r, "#C5CAD5")
        self._off_hover = rounded_image(self, self._box_w, self._box_h, r, "#B3B9C6")
        d = self._box_h - 2 * self._inset
        self._knob, self._km = _with_shadow(self, d, d, d // 2, CARD, blur=1.0, drop=0.6, alpha=0.25)
        self._ring = _photo(self, self._ring_picture(r))
        self._track_id = self._c.create_image(0, 0, anchor="nw")
        self._ring_id = self._c.create_image(0, 0, image=self._ring, anchor="nw", state="hidden")
        self._knob_id = self._c.create_image(0, 0, image=self._knob, anchor="nw")
        self._hover = False
        self._anim = None
        self._x = self._knob_x(self.var.get())
        self._paint()
        for w in (self._c, self.label):
            w.bind("<Button-1>", lambda e: self.toggle())
            w.bind("<Enter>", lambda e: self._set_hover(True))
            w.bind("<Leave>", lambda e: self._set_hover(False))
        self._c.bind("<space>", lambda e: (self.toggle(), "break")[1])
        self._c.bind("<FocusIn>", lambda e: self._c.itemconfigure(self._ring_id, state="normal"))
        self._c.bind("<FocusOut>", lambda e: self._c.itemconfigure(self._ring_id, state="hidden"))
        self.var.trace_add("write", lambda *_: self._slide())

    def _ring_picture(self, r):
        w, h, bw = self._box_w, self._box_h, max(2, round(2 * self._S))
        big = Image.new("RGBA", (w * SS, h * SS), rgb(self, ACCENT_RING) + (0,))
        ImageDraw.Draw(big).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], radius=r * SS,
                                              outline=rgb(self, ACCENT_RING) + (255,), width=bw * SS)
        return _shrink(big, w, h)

    def _knob_x(self, on: bool) -> float:
        d = self._box_h - 2 * self._inset
        return (self._box_w - self._inset - d if on else self._inset) - self._km

    def _paint(self):
        on = self.var.get()
        track = (self._on_hover if self._hover else self._on) if on else (
            self._off_hover if self._hover else self._off)
        self._c.itemconfigure(self._track_id, image=track)
        self._c.coords(self._knob_id, round(self._x), self._inset - self._km)

    def _set_hover(self, hover):
        self._hover = hover
        self._paint()

    def toggle(self):
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def _slide(self):
        target, start, steps = self._knob_x(self.var.get()), self._x, 7
        if self._anim:
            self.after_cancel(self._anim)

        def step(i=1):
            t = i / steps
            self._x = start + (target - start) * (1 - (1 - t) ** 3)
            self._paint()
            self._anim = self.after(14, step, i + 1) if i < steps else None

        step()


class Badge(tk.Label):
    """A small pill with a word or two on it, like "PQC vault"."""

    def __init__(self, master, font=None):
        bg = master.cget("bg")
        super().__init__(master, bg=bg, bd=0, padx=0, pady=0, compound="center")
        self._font = font or get_fonts(master).small_bold
        self._S = ui_scale(master)

    def show(self, text: str, fg: str, fill: str):
        f = font_of(self, self._font)
        h = f.metrics("linespace") + round(4 * self._S)
        w = f.measure(text) + round(18 * self._S)
        self.configure(image=rounded_image(self, w, h, h // 2, fill), text=text, fg=fg, font=self._font)


class Callout(RoundBox):
    """A tinted note with an icon: kind is info, note, success or error. Buttons can go in .actions."""

    KINDS = {
        "info": (ACCENT_SOFT, ACCENT, TEXT, "info"),
        "note": (NOTE_BG, WARN, NOTE_FG, "alert"),
        "success": (SUCCESS_SOFT, SUCCESS, TEXT, "check-circle"),
        "error": (ERROR_SOFT, ERROR, "#7F1D1D", "alert"),
    }

    def __init__(self, master, width, kind="info", text="", font=None, button_pad=None):
        S = ui_scale(master)
        self._S = S
        super().__init__(master, fill=self.KINDS[kind][0], border=None, radius=round(9 * S), width=width)
        body = self.body(padx=round(12 * S), pady=round(10 * S))
        body.columnconfigure(1, weight=1)
        self._isz = round(18 * S)
        gap = round(10 * S)
        self.icon = tk.Label(body, bd=0, bg=self.fill)
        self.icon.grid(row=0, column=0, sticky="nw", padx=(0, gap))
        self.text = tk.Label(body, text=text, font=font or get_fonts(master).small, bg=self.fill, justify="left",
                             anchor="w", bd=0, padx=0)
        self.text.grid(row=0, column=1, sticky="w")
        # Buttons put in .actions sit under the text; button_pad is their padx, so their words line up with it.
        indent = max(0, self._isz + gap - (round(8 * S) if button_pad is None else button_pad))
        self.actions = tk.Frame(body, bg=self.fill)
        self.actions.grid(row=1, column=0, columnspan=2, sticky="w", padx=(indent, 0), pady=(round(6 * S), 0))
        self._width = width
        self.kind = None
        self.show(text, kind)

    def show(self, text: str, kind: str = None, actions: bool = False):
        """Show text; with actions=True, also the buttons put in .actions."""
        kind = kind or self.kind
        fill, accent, fg, icon_name = self.KINDS[kind]
        if kind != self.kind:
            self.set_style(fill=fill)
            self.kind = kind
        self.icon.configure(image=icon(self, icon_name, self._isz, accent))
        self.text.configure(text=text, fg=fg, wraplength=self._wrap(self._width))
        if actions:
            self.actions.grid()
        else:
            self.actions.grid_remove()
        # Line the icon up with the first line of text.
        line = font_of(self, self.text.cget("font")).metrics("linespace")
        self.icon.grid_configure(pady=(max(0, (line - self._isz) // 2), 0))

    def _wrap(self, width: int) -> int:
        return max(50, width - round(24 * self._S) - self._isz - round(10 * self._S))

    def set_width(self, width: int):
        """The width its words wrap to. (Set, not taken from the box: wrapping to the box's own width could
        only ever make it wider.)"""
        self._width = width
        self.text.configure(wraplength=self._wrap(width))


# --------------------------------------------------------------------------
# Text box
# --------------------------------------------------------------------------


class InputBox(RoundBox):
    """A rounded text box: an Entry, with room for small icons (like "show password") at its right end."""

    def __init__(self, master, variable=None, font=None, show="", width=1):
        S = ui_scale(master)
        self._S = S
        f = font or get_fonts(master).entry
        self._padx = round(12 * S)
        self._isz = round(18 * S)
        self._gap = round(8 * S)
        self._hover = self._focus = self._error = False
        line = font_of(master, f).metrics("linespace")
        h = line + 2 + 2 * round(9 * S)
        super().__init__(master, fill=FIELD_BG, border=FIELD_BORDER, radius=round(8 * S), width=width, height=h,
                         cursor="xterm")
        self.entry = tk.Entry(self, textvariable=variable, show=show, font=f, relief="flat", bd=0, bg=FIELD_BG,
                              fg=TEXT, insertbackground=TEXT, highlightthickness=0, disabledbackground=FIELD_BG,
                              readonlybackground=FIELD_BG, selectbackground="#C7CCFA", selectforeground=TEXT)
        self._entry_win = self.create_window(self._padx, h // 2, window=self.entry, anchor="w")
        self._icons = []
        self.bind("<Button-1>", self._click, add="+")
        for w in (self, self.entry):
            w.bind("<Enter>", lambda e: self._set(hover=True), add="+")
            w.bind("<Leave>", lambda e: self.after_idle(self._check_hover), add="+")
        self.entry.bind("<FocusIn>", lambda e: self._set(focus=True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._set(focus=False), add="+")
        self._paint()

    def add_icon(self, name, command=None, color=MUTED, tip=None):
        """An icon at the right end. With a command it's a button. Returns a handle for set_icon()."""
        item = self.create_image(0, 0, anchor="center")
        handle = SimpleNamespace(id=item, name=name, color=color, command=command, hover=False, shown=True)
        self._icons.append(handle)
        if command:
            def enter(_e):
                handle.hover = True
                tk.Canvas.configure(self, cursor="hand2")
                self._paint_icon(handle)

            def leave(_e):
                handle.hover = False
                tk.Canvas.configure(self, cursor="xterm")
                self._paint_icon(handle)

            self.tag_bind(item, "<Enter>", enter)
            self.tag_bind(item, "<Leave>", leave)
            self.tag_bind(item, "<ButtonRelease-1>", lambda e: command())
            if tip:
                Tooltip(self, tip, item=item)
        self._paint_icon(handle)
        self.on_resize(*self._size)
        return handle

    def set_icon(self, handle, name=None, color=None, shown=None):
        if name is not None:
            handle.name = name
        if color is not None:
            handle.color = color
        if shown is not None:
            handle.shown = shown
        self._paint_icon(handle)

    def _paint_icon(self, handle):
        color = TEXT if handle.hover else handle.color
        self.itemconfigure(handle.id, image=icon(self, handle.name, self._isz, color),
                           state="normal" if handle.shown else "hidden")

    def _click(self, _event):
        current = self.find_withtag("current")
        if current and any(h.id == current[0] and h.command for h in self._icons):
            return  # an icon button: it does its own thing
        self.entry.focus_set()

    def on_resize(self, w, h):
        if w < 2:
            return
        room = len(self._icons) * (self._isz + self._gap)
        self.itemconfigure(self._entry_win, width=max(20, w - 2 * self._padx - room))
        self.coords(self._entry_win, self._padx, h // 2)
        x = w - self._padx - self._isz / 2
        for handle in reversed(self._icons):
            self.coords(handle.id, round(x), h // 2)
            x -= self._isz + self._gap

    def _check_hover(self):
        try:
            x, y = self.winfo_pointerxy()
            inside = (self.winfo_rootx() <= x < self.winfo_rootx() + self.winfo_width()
                      and self.winfo_rooty() <= y < self.winfo_rooty() + self.winfo_height())
        except tk.TclError:
            return
        self._set(hover=inside)

    def _set(self, **states):
        changed = False
        for name, value in states.items():
            if getattr(self, "_" + name) != value:
                setattr(self, "_" + name, value)
                changed = True
        if changed:
            self._paint()

    def set_error(self, error: bool):
        self._set(error=bool(error))

    def _paint(self):
        thin, thick = max(1, round(self._S)), max(2, round(2 * self._S))
        if self._error:
            border, bw = ERROR, thick if self._focus else thin
        elif self._focus:
            border, bw = ACCENT, thick
        elif self._hover:
            border, bw = BORDER_STRONG, thin
        else:
            border, bw = FIELD_BORDER, thin
        fill = CARD if self._focus else FIELD_BG
        self.set_style(fill=fill, border=border, border_width=bw)
        self.entry.configure(bg=fill, disabledbackground=fill, readonlybackground=fill)


# --------------------------------------------------------------------------
# Tooltip
# --------------------------------------------------------------------------


class Tooltip:
    """A short dark label under the pointer, after it rests on a widget (or a canvas item) for a moment."""

    def __init__(self, widget, text, item=None, delay=450):
        self.widget, self.text, self.delay = widget, text, delay
        self._after = None
        self._tip = None
        if item is None:
            widget.bind("<Enter>", self._schedule, add="+")
            widget.bind("<Leave>", self._hide, add="+")
            widget.bind("<ButtonPress>", self._hide, add="+")
        else:
            widget.tag_bind(item, "<Enter>", self._schedule, add="+")
            widget.tag_bind(item, "<Leave>", self._hide, add="+")
            widget.tag_bind(item, "<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self._after = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self._after:
            self.widget.after_cancel(self._after)
            self._after = None

    def _show(self):
        self._after = None
        if self._tip or not self.text:
            return
        S = ui_scale(self.widget)
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        tk.Label(tip, text=self.text, font=get_fonts(self.widget).small, bg="#1E2230", fg="#FFFFFF",
                 padx=round(8 * S), pady=round(4 * S)).pack()
        tip.geometry(f"+{self.widget.winfo_pointerx() + round(10 * S)}+{self.widget.winfo_pointery() + round(18 * S)}")
        self._tip = tip

    def _hide(self, _event=None):
        self._cancel()
        if self._tip:
            self._tip.destroy()
            self._tip = None


class ScrollBar(tk.Canvas):
    """A slim scrollbar: a rounded thumb that darkens when pointed at. Use like tk.Scrollbar."""

    def __init__(self, master, command, orient="vertical"):
        S = ui_scale(master)
        self._S = S
        self._vertical = orient == "vertical"
        bg = master.cget("bg")
        thick = round(12 * S)
        super().__init__(master, width=thick if self._vertical else 1, height=1 if self._vertical else thick,
                         bg=bg, highlightthickness=0, bd=0)
        self.bg = bg
        self._command = command
        self._first, self._last = 0.0, 1.0
        self._hover = False
        self._grab = None  # where on the thumb it was grabbed, while dragging
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<ButtonRelease-1>", lambda e: self._release())

    def set(self, first, last):
        self._first, self._last = float(first), float(last)
        self._draw()

    def _length(self) -> int:
        return self.winfo_height() if self._vertical else self.winfo_width()

    def _thumb(self):
        length = self._length()
        return self._first * length, self._last * length

    def _draw(self):
        self.delete("all")
        if self._last - self._first >= 1:
            return
        across = self.winfo_width() if self._vertical else self.winfo_height()
        a0, a1 = self._thumb()
        active = self._hover or self._grab is not None
        tw = round((7 if active else 5) * self._S)
        r = max(1, tw // 2)
        color = "#A8AEBB" if active else "#C7CCD6"
        off = (across - 2 * r) // 2
        a0, a1 = round(a0) + round(2 * self._S), round(a1) - round(2 * self._S)
        if a1 - a0 < 2 * r:
            a1 = a0 + 2 * r
        tl, tr, bl, br = _corners(self, r, color, None, 0, self.bg)
        if self._vertical:
            spots = ((tl, off, a0), (tr, off + r, a0), (bl, off, a1 - r), (br, off + r, a1 - r))
            middle = (off, a0 + r, off + 2 * r, a1 - r)
        else:
            spots = ((tl, a0, off), (tr, a1 - r, off), (bl, a0, off + r), (br, a1 - r, off + r))
            middle = (a0 + r, off, a1 - r, off + 2 * r)
        for img, x, y in spots:
            self.create_image(x, y, image=img, anchor="nw")
        self.create_rectangle(*middle, fill=color, outline="", width=0)

    def _set_hover(self, hover):
        self._hover = hover
        self._draw()

    def _press(self, event):
        a0, a1 = self._thumb()
        at = event.y if self._vertical else event.x
        if a0 <= at <= a1:
            self._grab = at - a0
            self._draw()
        else:
            self._command("scroll", -1 if at < a0 else 1, "pages")

    def _drag(self, event):
        at = event.y if self._vertical else event.x
        if self._grab is not None and self._length():
            self._command("moveto", (at - self._grab) / self._length())

    def _release(self):
        self._grab = None
        self._draw()
