"""Sign & fill: drop signature, initials, date, name, text, checkmark or picture fields onto a PDF's pages.

The fields are stamped into the pages of a new copy (like a pen on paper); the original is never changed.
"""

from __future__ import annotations

import datetime as _dt
import io
import os
import tkinter as tk
from tkinter import filedialog, messagebox

import pypdfium2 as pdfium  # shows the pages (PDFium, BSD/Apache licensed)
from PIL import Image, ImageFont, ImageTk
from pypdf import PdfReader, PdfWriter, Transformation
from reportlab.lib.utils import ImageReader  # draws the fields that get stamped onto the pages
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

import signatures as sig
import widgets as W
from pdf_common import (
    ACCENT, ACCENT_SOFT, APP_NAME, BG, BORDER, CANVAS_BG, CARD, ERROR, FIELD_BG, MUTED, SUCCESS, TEXT,
    PdfLockError, enable_file_drop, get_fonts, match_title_bar, open_path, read_file_bytes, reveal_in_folder,
    shorten, suggest_output, ui_scale, write_file_atomic,
)
from widgets import FlatButton

LANCZOS = Image.Resampling.LANCZOS

FIELD_ORDER = ("signature", "initials", "date", "name", "text", "check", "image")
KINDS = {
    "signature": {"label": "Signature", "icon": "✒", "tint": "#FFF3D1", "color": "#9A6700"},
    "initials": {"label": "Initials", "icon": "AB", "tint": "#E6EFFF", "color": "#1D4ED8"},
    "date": {"label": "Date signed", "icon": "31", "tint": "#E3F6EC", "color": "#047857"},
    "name": {"label": "Name", "icon": "Aa", "tint": "#F2E8FF", "color": "#7E22CE"},
    "text": {"label": "Text", "icon": "T", "tint": "#ECEEF3", "color": "#374151"},
    "check": {"label": "Checkmark", "icon": "✓", "tint": "#E0F2FE", "color": "#0369A1"},
    "image": {"label": "Picture", "icon": "▣", "tint": "#FCE7F3", "color": "#BE185D"},
}
IMAGE_KINDS = {"signature", "initials", "image"}
TEXT_KINDS = {"date", "name", "text"}
IMAGE_BOX = {"signature": (220, 38), "initials": (110, 28), "image": (170, 120)}  # max width, height (points)
CHECK_POINTS = ((0.14, 0.55), (0.40, 0.80), (0.88, 0.20))
INK_TEXT = "#141414"
INK_TEXT_RGB = (0x14 / 255, 0x14 / 255, 0x14 / 255)
PLACEHOLDER = "#9AA0AE"
HOVER = "#A5B4FC"
TEXT_SIZE = 11.0
ZOOM_STEPS = (25, 33, 50, 67, 75, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
DATE_FORMATS = {
    "mdy": ("MM/DD/YYYY", lambda d: f"{d.month:02d}/{d.day:02d}/{d.year}"),
    "dmy": ("DD/MM/YYYY", lambda d: f"{d.day:02d}/{d.month:02d}/{d.year}"),
    "iso": ("YYYY-MM-DD", lambda d: d.isoformat()),
    "long": ("Month D, YYYY", lambda d: f"{MONTHS[d.month - 1]} {d.day}, {d.year}"),
    "short": ("Mon D, YYYY", lambda d: f"{MONTHS[d.month - 1][:3]} {d.day}, {d.year}"),
    "intl": ("D Month YYYY", lambda d: f"{d.day} {MONTHS[d.month - 1]} {d.year}"),
}


def format_date(key: str, day: _dt.date | None = None) -> str:
    return DATE_FORMATS.get(key, DATE_FORMATS["mdy"])[1](day or _dt.date.today())


def _find_text_font():
    windir = os.environ.get("WINDIR", r"C:\Windows")
    for path, family in ((os.path.join(windir, "Fonts", "arial.ttf"), "Arial"),
                         ("/System/Library/Fonts/Supplemental/Arial.ttf", "Arial"),
                         ("/Library/Fonts/Arial.ttf", "Arial"),
                         ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVu Sans"),
                         ("/usr/share/fonts/TTF/DejaVuSans.ttf", "DejaVu Sans")):
        if os.path.exists(path):
            return path, family
    return None, "Helvetica"


TEXT_FONT_PATH, TEXT_FAMILY = _find_text_font()
PDF_FONT = "Helvetica"
ASCENT, DESCENT = pdfmetrics.getAscentDescent("Helvetica", 1)
if TEXT_FONT_PATH:
    try:
        pdfmetrics.registerFont(TTFont("PQCSignText", TEXT_FONT_PATH))  # embedded as a subset
        PDF_FONT = "PQCSignText"
        # The same ascent the on-screen preview (Tk) uses, so stamped text lands where it was shown.
        _asc, _desc = ImageFont.truetype(TEXT_FONT_PATH, 1000).getmetrics()
        ASCENT, DESCENT = _asc / 1000, -_desc / 1000
    except Exception:
        TEXT_FONT_PATH = None


def text_width(text: str, size: float) -> float:
    return pdfmetrics.stringWidth(text, PDF_FONT, size)


def text_box(text: str, size: float) -> tuple[float, float]:
    """Width and height (points) of one line of text at this size."""
    return max(text_width(text or " ", size), size * 0.6), (ASCENT - DESCENT) * size


# --------------------------------------------------------------------------
# Opening and saving (no UI here)
# --------------------------------------------------------------------------


def _open_pdfium(data: bytes, password=None):
    """A PDFium document, or None when it needs a (different) password."""
    try:
        return pdfium.PdfDocument(data, password=password)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            return None
        raise PdfLockError("This file couldn't be opened as a PDF. It may be damaged.") from None


def open_for_signing(path: str, password: str = ""):
    """Open a PDF for the editor. Returns (document, needs_password)."""
    data = read_file_bytes(path)
    doc = _open_pdfium(data)
    needs_password = doc is None
    if needs_password:
        doc = _open_pdfium(data, password) if password else None
        if doc is None:
            raise PdfLockError("That password isn't right." if password else
                               "This PDF is protected. Enter its current password.")
    if len(doc) == 0:
        doc.close()
        raise PdfLockError("This PDF doesn't have any pages.")
    try:
        doc.init_forms()  # show filled-in form fields too
    except Exception:
        pass
    return doc, needs_password


def _overlay_pages(pages) -> PdfReader:
    """One PDF page per (width, height, fields), drawn the way the page is displayed (y grows downward in fields)."""
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pageCompression=1)
    images = {}
    for width, height, fields in pages:
        c.setPageSize((width, height))
        for f in fields:
            x, top, w, h, kind = f["x"], f["y"], f["w"], f["h"], f["kind"]
            if kind in IMAGE_KINDS:
                key = id(f["image"])
                if key not in images:  # the same signature on several pages is stored once
                    images[key] = ImageReader(f["image"])
                c.drawImage(images[key], x, height - top - h, width=w, height=h, mask="auto")
            elif kind == "check":
                c.setStrokeColorRGB(*INK_TEXT_RGB)
                c.setLineWidth(max(0.6, w * 0.12))
                c.setLineCap(1)
                c.setLineJoin(1)
                path = c.beginPath()
                for i, (a, b) in enumerate(CHECK_POINTS):
                    (path.lineTo if i else path.moveTo)(x + a * w, height - (top + b * h))
                c.drawPath(path, stroke=1, fill=0)
            else:
                text = f["text"].strip()
                if text:
                    c.setFillColorRGB(*INK_TEXT_RGB)
                    c.setFont(PDF_FONT, f["size"])
                    c.drawString(x, height - (top + ASCENT * f["size"]), text)
        c.showPage()
    c.save()
    return PdfReader(io.BytesIO(buf.getvalue()))


def _display_to_page(rotation: int, box) -> tuple:
    """Matrix taking points of the page as displayed (rotation applied) into the page's own coordinates."""
    llx, lly, w, h = float(box.left), float(box.bottom), float(box.width), float(box.height)
    r = rotation % 360
    if r == 90:
        return 0, 1, -1, 0, llx + w, lly
    if r == 180:
        return -1, 0, 0, -1, llx + w, lly + h
    if r == 270:
        return 0, -1, 1, 0, llx, lly + h
    return 1, 0, 0, 1, llx, lly


def save_signed(src: str, password: str, fields, dst: str, keep_password: bool = False) -> None:
    """Stamp the fields into a fresh copy of src and save it as dst. The original file is never changed."""
    try:
        reader = PdfReader(io.BytesIO(read_file_bytes(src)))
    except PdfLockError:
        raise
    except Exception:
        raise PdfLockError("This file couldn't be opened as a PDF. It may be damaged.") from None
    if reader.is_encrypted and not reader.decrypt(password or ""):
        raise PdfLockError("That password isn't right.")
    writer = PdfWriter(clone_from=reader)
    by_page = {}
    for f in fields:
        by_page.setdefault(f["page"], []).append(f)
    plans = []
    for index in sorted(by_page):
        page = writer.pages[index]
        rotation, box = page.rotation % 360, page.cropbox
        size = (float(box.width), float(box.height)) if rotation in (0, 180) else (float(box.height), float(box.width))
        plans.append((index, rotation, box, size))
    overlay = _overlay_pages([(w, h, by_page[index]) for index, _r, _b, (w, h) in plans])
    for (index, rotation, box, _size), stamp in zip(plans, overlay.pages):
        # The page keeps its own rotation, annotations and form fields; the stamp is turned to match.
        writer.pages[index].merge_transformed_page(stamp, Transformation(_display_to_page(rotation, box)))
    try:
        writer.compress_identical_objects()  # removes duplicates and orphans (both on by default)
    except Exception:
        pass
    if keep_password and password:
        writer.encrypt(user_password=password, owner_password=password, algorithm="AES-256")
    buf = io.BytesIO()
    writer.write(buf)
    write_file_atomic(dst, buf.getvalue())


_STORE = None


def get_store() -> sig.SignatureStore:
    global _STORE
    if _STORE is None:
        _STORE = sig.SignatureStore()
    return _STORE


# --------------------------------------------------------------------------
# The editor window
# --------------------------------------------------------------------------


class SignEditor:
    def __init__(self, root, src, password, doc, needs_password=False, on_protect=None, on_close=None):
        self.root, self.src, self.password, self.doc = root, src, password, doc
        self.needs_password = needs_password
        self.on_protect, self.on_close = on_protect, on_close
        self.store = get_store()
        self.f = get_fonts(root)
        self.scale = ui_scale(root)
        self.z100 = root.winfo_fpixels("1i") / 72.0  # screen pixels per PDF point at 100%
        self.page_sizes = []  # as displayed (PDFium applies each page's rotation)
        for i in range(len(doc)):
            page = doc[i]
            self.page_sizes.append(tuple(float(v) for v in page.get_size()))
            page.close()
        self.fields: list[dict] = []
        self.history: list = []
        self.next_id = 1
        self.selected = self.hover = None
        self.zoom, self.fit = self.z100, True
        self.layout: list = []
        self.total = (1, 1)
        self.cache, self.page_items, self.photos, self.side_photos = {}, {}, {}, {}
        self.drag = self.edit = self.placing = self.ghost = None
        self.toolbar = self.toolbar_win = self.toolbar_for = None
        self.dirty = self.modal = False
        self.last_saved = None
        self._render_job = self._resize_job = self._msg_job = None
        self._canvas_w = 0
        self._wheel = self._zoom_wheel = 0.0
        self.date_fmt = self.store.settings.get("date_format", "mdy")
        if self.date_fmt not in DATE_FORMATS:
            self.date_fmt = "mdy"

        win = self.win = tk.Toplevel(root)
        win.title(f"Sign & fill — {os.path.basename(src)}")
        win.configure(bg=BG)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = min(int(sw * 0.86), self.px(1320)), min(int(sh * 0.86), self.px(940))
        win.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}")
        win.minsize(self.px(820), self.px(520))
        win.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._bind_keys()
        match_title_bar(win, CARD)  # the toolbar under it is white too
        enable_file_drop(win, self._on_files_dropped)
        self._refresh_sidebar()
        win.after(250, lambda: self.layout or self._first_layout())
        self.canvas.focus_set()

    def px(self, n: float) -> int:
        return int(round(n * self.scale))

    # ---- layout ----------------------------------------------------------

    def _build(self):
        S, f = self.px, self.f
        top = tk.Frame(self.win, bg=CARD)
        top.pack(fill="x")
        tk.Frame(self.win, bg=BORDER, height=1).pack(fill="x")
        top.columnconfigure(1, weight=1)

        left = tk.Frame(top, bg=CARD)
        left.grid(row=0, column=0, sticky="w", padx=(S(18), S(12)), pady=S(9))
        tk.Label(left, text=shorten(os.path.basename(self.src), 44), font=f.body_bold, bg=CARD, fg=TEXT).pack(anchor="w")
        n = len(self.page_sizes)
        about = f"{n} page{'s' if n != 1 else ''}" + ("  ·  password protected" if self.needs_password else "")
        tk.Label(left, text=about, font=f.small, bg=CARD, fg=MUTED).pack(anchor="w")

        mid = tk.Frame(top, bg=CARD)
        mid.grid(row=0, column=1)
        self.undo_btn = FlatButton(mid, "Undo", self.undo, kind="toolbar", font=f.body, padx=S(10), pady=S(4),
                                   icon="undo")
        self.undo_btn.pack(side="left", padx=(0, S(10)))
        self.undo_btn.set_enabled(False)
        tk.Frame(mid, bg=BORDER, width=1, height=S(22)).pack(side="left", padx=S(6))
        FlatButton(mid, "−", self.zoom_out, kind="toolbar", font=f.button, padx=S(10), pady=S(1)).pack(side="left")
        self.zoom_label = tk.Label(mid, text="100%", font=f.body, bg=CARD, fg=TEXT, width=5)
        self.zoom_label.pack(side="left")
        FlatButton(mid, "+", self.zoom_in, kind="toolbar", font=f.button, padx=S(10), pady=S(1)).pack(side="left")
        FlatButton(mid, "Fit width", self.fit_width, kind="toolbar", font=f.body, padx=S(10),
                   pady=S(4)).pack(side="left", padx=(S(4), 0))
        tk.Frame(mid, bg=BORDER, width=1, height=S(22)).pack(side="left", padx=S(12))
        self.page_label = tk.Label(mid, text="", font=f.body, bg=CARD, fg=MUTED)
        self.page_label.pack(side="left")

        right = tk.Frame(top, bg=CARD)
        right.grid(row=0, column=2, sticky="e", padx=(S(12), S(18)))
        self.save_btn = FlatButton(right, "Save signed copy", self.save, kind="primary", font=f.body_bold,
                                   padx=S(16), pady=S(7))
        self.save_btn.pack(side="right")

        # Message bar (shown only when there is something to say)
        self.msg_bar = tk.Frame(self.win, bg=ACCENT_SOFT)
        self.msg_label = tk.Label(self.msg_bar, text="", font=f.body, bg=ACCENT_SOFT, fg=TEXT, anchor="w")
        self.msg_label.pack(side="left", padx=(S(18), S(12)), pady=S(7))
        self.msg_links = tk.Frame(self.msg_bar, bg=ACCENT_SOFT)
        self.msg_links.pack(side="left")
        self.msg_close = tk.Label(self.msg_bar, text="✕", font=f.body, bg=ACCENT_SOFT, fg=MUTED, cursor="hand2")
        self.msg_close.pack(side="right", padx=S(14))
        self.msg_close.bind("<Button-1>", lambda e: self.hide_message())

        body = self.body = tk.Frame(self.win, bg=BG)
        body.pack(fill="both", expand=True)
        side = tk.Frame(body, bg=CARD, width=S(240))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(body, bg=BORDER, width=1).pack(side="left", fill="y")
        self._build_sidebar(side)

        view = tk.Frame(body, bg=CANVAS_BG)
        view.pack(side="left", fill="both", expand=True)
        view.rowconfigure(0, weight=1)
        view.columnconfigure(0, weight=1)
        c = self.canvas = tk.Canvas(view, bg=CANVAS_BG, highlightthickness=0, bd=0, takefocus=1,
                                    xscrollincrement=S(20), yscrollincrement=S(20))
        c.grid(row=0, column=0, sticky="nsew")
        self.vbar = W.ScrollBar(view, command=c.yview)
        self.vbar.grid(row=0, column=1, sticky="ns")
        self.hbar = W.ScrollBar(view, command=c.xview, orient="horizontal")
        self.hbar.grid(row=1, column=0, sticky="ew")
        self.hbar.grid_remove()
        c.configure(yscrollcommand=self._yscroll, xscrollcommand=self._xscroll)
        c.bind("<Configure>", self._on_resize)
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_drag)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Double-Button-1>", self._on_double)
        c.bind("<Motion>", self._on_hover)
        c.bind("<Leave>", lambda e: (c.delete("ghost"), self._set_hover(None)))

    def _build_sidebar(self, side):
        S, f = self.px, self.f
        tk.Label(side, text="FIELDS", font=f.tiny_bold, bg=CARD, fg=MUTED).pack(anchor="w", padx=S(16), pady=(S(16), S(2)))
        tk.Label(side, text="Drag a field onto the page, or click it and then click where it goes.",
                 font=f.small, bg=CARD, fg=MUTED, wraplength=S(206), justify="left").pack(anchor="w", padx=S(16),
                                                                                         pady=(0, S(10)))
        for kind in FIELD_ORDER:
            self._palette_item(side, kind).pack(fill="x", padx=S(16), pady=(0, S(6)))
        tk.Frame(side, bg=BORDER, height=1).pack(fill="x", padx=S(16), pady=(S(10), 0))
        self.adopted_labels = {}
        for kind, title in (("signature", "YOUR SIGNATURE"), ("initials", "YOUR INITIALS")):
            head = tk.Frame(side, bg=CARD)
            head.pack(fill="x", padx=S(16), pady=(S(12), S(4)))
            tk.Label(head, text=title, font=f.tiny_bold, bg=CARD, fg=MUTED).pack(side="left")
            link = FlatButton(head, "Change", lambda k=kind: self.change_adopted(k), kind="link", font=f.small_bold,
                              padx=S(6), pady=S(1))
            link.pack(side="right")
            box = W.RoundBox(side, fill=FIELD_BG, border=BORDER, radius=S(8), height=S(54))
            box.pack(fill="x", padx=S(16))
            inner = box.body(S(3), S(3))
            box.pack_propagate(False)  # keeps its height whatever the picture's
            label = tk.Label(inner, bg=FIELD_BG, fg=MUTED, font=f.small)
            label.pack(expand=True)
            self.adopted_labels[kind] = (label, link)
        tk.Label(side, text="Double-click a field to edit it. Delete removes the selected field. Ctrl+Z undoes.",
                 font=f.small, bg=CARD, fg=MUTED, wraplength=S(206), justify="left").pack(side="bottom", anchor="w",
                                                                                         padx=S(16), pady=S(14))

    def _palette_icon(self, parent, kind):
        """Small drawn icon: crisper than symbol-font glyphs at this size."""
        S, k = self.px, KINDS[kind]
        w, h, col = S(30), S(24), k["color"]
        c = tk.Canvas(parent, width=w, height=h, bg=parent.cget("bg"), highlightthickness=0, cursor="fleur")
        c.create_image(0, 0, anchor="nw", image=W.rounded_image(c, w, h, S(6), k["tint"]))  # a rounded tile
        if kind == "signature":  # a scribble on a line
            c.create_line(S(6), S(15), S(9), S(7), S(12), S(15), S(15), S(8), S(18), S(14), S(21), S(9), S(24), S(13),
                          fill=col, width=max(1, S(1.6)), smooth=True, capstyle="round", joinstyle="round")
            c.create_line(S(5), S(19), S(25), S(19), fill=col)
        elif kind == "image":  # a framed landscape
            c.create_rectangle(S(6), S(5), S(24), S(19), outline=col, width=max(1, S(1.4)))
            c.create_polygon(S(7), S(18), S(12), S(11), S(15), S(15), S(18), S(12), S(23), S(18), fill=col, outline="")
            c.create_oval(S(17), S(7), S(20), S(10), fill=col, outline="")
        elif kind == "check":
            c.create_line(S(8), S(12), S(13), S(17), S(22), S(7), fill=col, width=max(1, S(2.2)), capstyle="round",
                          joinstyle="round")
        else:
            c.create_text(w / 2, h / 2, text=k["icon"], fill=col, font=(self.f.family, 10, "bold"))
        return c

    def _palette_item(self, parent, kind):
        S, k = self.px, KINDS[kind]
        item = W.RoundBox(parent, fill=CARD, border=BORDER, radius=S(8), cursor="fleur")
        inner = item.body(S(6), S(5))
        icon = self._palette_icon(inner, kind)
        icon.pack(side="left", padx=(0, S(10)))
        label = tk.Label(inner, text=k["label"], font=self.f.body, bg=CARD, fg=TEXT, anchor="w", cursor="fleur")
        label.pack(side="left", fill="x", expand=True)

        def paint(hover):
            item.set_style(fill="#F6F7FC" if hover else CARD, border="#C7CCF9" if hover else BORDER)

        W.bind_tree(item, "<ButtonPress-1>", lambda e, kd=kind: self._palette_press(kd, e))
        W.bind_tree(item, "<B1-Motion>", self._palette_motion)
        W.bind_tree(item, "<ButtonRelease-1>", self._palette_release)
        W.bind_tree(item, "<Enter>", lambda e: paint(True))
        W.bind_tree(item, "<Leave>", lambda e: paint(False))
        item.kind = kind
        return item

    def _refresh_sidebar(self):
        for kind, (label, link) in self.adopted_labels.items():
            img = self.store.get(kind)
            if img is None:
                label.config(image="", text="Not set yet")
                link.config(text="Create")
            else:
                photo = ImageTk.PhotoImage(sig.fit_image(img, self.px(196), self.px(44)), master=self.win)
                self.side_photos[kind] = photo
                label.config(image=photo, text="")
                link.config(text="Change")

    # ---- page layout & rendering -----------------------------------------

    def _first_layout(self):
        self._canvas_w = self.canvas.winfo_width()
        self.zoom = self._fit_zoom()
        self.relayout()
        self.redraw()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.zoom_label.config(text=f"{round(self._pct())}%")
        self._update_page_label()

    def relayout(self):
        S, z = self.px, self.zoom
        cw = max(self.canvas.winfo_width(), S(200))
        margin, gap = S(28), S(20)
        total_w = max(cw, max(w for w, _ in self.page_sizes) * z + 2 * margin)
        y, layout = margin, []
        for w, h in self.page_sizes:
            layout.append(((total_w - w * z) / 2, y, w * z, h * z))
            y += h * z + gap
        self.layout = layout
        self.total = (total_w, y - gap + margin)
        self.canvas.config(scrollregion=(0, 0, *self.total))
        if total_w > cw + 1:
            self.hbar.grid()
        else:
            self.hbar.grid_remove()

    def redraw(self):
        self.commit_edit()
        S, c = self.px, self.canvas
        c.delete("all")
        self._destroy_toolbar()
        self.page_items.clear()
        for i, (x, y, w, h) in enumerate(self.layout):
            c.create_rectangle(x + S(1), y + S(2), x + w + S(1), y + h + S(3), fill="#C9CDD7", outline="")
            c.create_rectangle(x, y, x + w, y + h, fill="white", outline="#D3D7E0", tags=("page", f"pagebg{i}"))
            if self.cache.get(i) is not None:
                self.page_items[i] = c.create_image(x, y, image=self.cache[i], anchor="nw", tags="page")
        for f in self.fields:
            self.draw_field(f)
        self._draw_selection()
        self.schedule_render()

    def schedule_render(self):
        if self._render_job is None:
            self._render_job = self.win.after(10, self._render_next)

    def _visible_pages(self):
        c = self.canvas
        top = c.canvasy(0)
        bottom = top + c.winfo_height()
        mid = (top + bottom) / 2
        pages = [i for i, (x, y, w, h) in enumerate(self.layout) if y + h >= top - h * 0.25 and y <= bottom + h * 0.25]
        return sorted(pages, key=lambda i: abs(self.layout[i][1] + self.layout[i][3] / 2 - mid))

    def _render_next(self):
        self._render_job = None
        if not self.layout:
            return
        visible = self._visible_pages()
        for i in visible:
            if i not in self.cache:
                self._render_page(i)
                self.schedule_render()  # one page at a time keeps the window responsive
                return
        if len(self.cache) > 10:  # forget pages far away
            for i in [i for i in self.cache if i not in visible][: len(self.cache) - 10]:
                del self.cache[i]
                item = self.page_items.pop(i, None)
                if item:
                    self.canvas.delete(item)

    def _render_page(self, i):
        x, y, w, h = self.layout[i]
        pw, ph = self.page_sizes[i]
        z = min(self.zoom, (30e6 / max(1.0, pw * ph)) ** 0.5)  # cap very large renders
        try:
            page = self.doc[i]
            try:
                img = page.render(scale=z).to_pil().convert("RGB")
            finally:
                page.close()
            if z < self.zoom:
                img = img.resize((max(1, round(w)), max(1, round(h))), LANCZOS)
        except Exception:
            self.cache[i] = None
            self.canvas.create_text(x + w / 2, y + h / 2, text="This page couldn't be shown", fill=MUTED,
                                    font=self.f.body, tags="page")
            return
        photo = ImageTk.PhotoImage(img, master=self.win)
        self.cache[i] = photo
        item = self.canvas.create_image(x, y, image=photo, anchor="nw", tags="page")
        self.canvas.tag_raise(item, f"pagebg{i}")
        self.page_items[i] = item

    def _yscroll(self, first, last):
        self.vbar.set(first, last)
        self._update_page_label()
        self.schedule_render()

    def _xscroll(self, first, last):
        self.hbar.set(first, last)
        self.schedule_render()

    def _update_page_label(self):
        if not self.layout:
            return
        cy = self.canvas.canvasy(self.canvas.winfo_height() / 2)
        current = max([i for i, (x, y, w, h) in enumerate(self.layout) if y <= cy] or [0])
        self.page_label.config(text=f"Page {current + 1} of {len(self.layout)}")

    def _on_resize(self, event):
        if not self.layout:
            self._first_layout()
            return
        if abs(event.width - self._canvas_w) < 2:
            self.schedule_render()
            return
        self._canvas_w = event.width
        if self._resize_job:
            self.win.after_cancel(self._resize_job)
        self._resize_job = self.win.after(80, self._apply_resize)

    def _apply_resize(self):
        self._resize_job = None
        if self.fit:
            self.set_zoom(self._fit_zoom())
        else:
            anchor = self._view_anchor()
            self.relayout()
            self.redraw()
            self._restore_anchor(anchor)

    # ---- zoom ------------------------------------------------------------

    def _pct(self) -> float:
        return self.zoom / self.z100 * 100

    def _fit_zoom(self) -> float:
        cw = max(self.canvas.winfo_width(), self.px(300))
        return (cw - 2 * self.px(28)) / max(w for w, _ in self.page_sizes)

    def set_zoom(self, z: float):
        z = max(self.z100 * 0.25, min(self.z100 * 4.0, z))
        anchor = self._view_anchor()
        self.zoom = z
        self.cache.clear()
        self.photos.clear()
        self.relayout()
        self.redraw()
        self._restore_anchor(anchor)
        self.zoom_label.config(text=f"{round(self._pct())}%")

    def zoom_in(self):
        self.fit = False
        self.set_zoom(next((s for s in ZOOM_STEPS if s > self._pct() + 1), ZOOM_STEPS[-1]) * self.z100 / 100)

    def zoom_out(self):
        self.fit = False
        self.set_zoom(next((s for s in reversed(ZOOM_STEPS) if s < self._pct() - 1), ZOOM_STEPS[0]) * self.z100 / 100)

    def fit_width(self):
        self.fit = True
        self.set_zoom(self._fit_zoom())

    def _view_anchor(self):
        if not self.layout:
            return None
        c = self.canvas
        return self._canvas_to_page(c.canvasx(c.winfo_width() / 2), c.canvasy(c.winfo_height() / 2), nearest=True)

    def _restore_anchor(self, anchor):
        if not anchor:
            return
        cx, cy = self._to_canvas(*anchor)
        c = self.canvas
        c.xview_moveto(max(0.0, (cx - c.winfo_width() / 2) / self.total[0]))
        c.yview_moveto(max(0.0, (cy - c.winfo_height() / 2) / self.total[1]))

    # ---- coordinates -----------------------------------------------------

    def _to_canvas(self, page, x, y):
        x0, y0 = self.layout[page][:2]
        return x0 + x * self.zoom, y0 + y * self.zoom

    def _canvas_to_page(self, cx, cy, nearest=False):
        best, best_d = None, None
        for i, (x, y, w, h) in enumerate(self.layout):
            if x <= cx <= x + w and y <= cy <= y + h:
                return i, (cx - x) / self.zoom, (cy - y) / self.zoom
            dx = max(x - cx, 0, cx - x - w)
            dy = max(y - cy, 0, cy - y - h)
            d = dx * dx + dy * dy
            if best_d is None or d < best_d:
                best, best_d = i, d
        if not nearest or best is None:
            return None
        x, y, w, h = self.layout[best]
        cx, cy = min(max(cx, x), x + w), min(max(cy, y), y + h)
        return best, (cx - x) / self.zoom, (cy - y) / self.zoom

    def _root_to_page(self, xr, yr):
        c = self.canvas
        lx, ly = xr - c.winfo_rootx(), yr - c.winfo_rooty()
        if not (0 <= lx < c.winfo_width() and 0 <= ly < c.winfo_height()):
            return None
        return self._canvas_to_page(c.canvasx(lx), c.canvasy(ly), nearest=True)

    def _field(self, fid):
        return next((f for f in self.fields if f["id"] == fid), None)

    def _field_rect(self, f, pad=0):
        x0, y0 = self._to_canvas(f["page"], f["x"], f["y"])
        return x0 - pad, y0 - pad, x0 + f["w"] * self.zoom + pad, y0 + f["h"] * self.zoom + pad

    def _hit(self, cx, cy):
        for f in reversed(self.fields):
            x0, y0, x1, y1 = self._field_rect(f, self.px(3))
            if x0 <= cx <= x1 and y0 <= cy <= y1:
                return f
        return None

    def _on_handle(self, f, cx, cy):
        _x0, _y0, x1, y1 = self._field_rect(f, self.px(3))
        return abs(cx - x1) <= self.px(7) and abs(cy - y1) <= self.px(7)

    def _clamp(self, f):
        pw, ph = self.page_sizes[f["page"]]
        f["x"] = min(max(0.0, f["x"]), max(0.0, pw - f["w"]))
        f["y"] = min(max(0.0, f["y"]), max(0.0, ph - f["h"]))

    # ---- drawing fields --------------------------------------------------

    def draw_field(self, f):
        c, tag = self.canvas, f"f{f['id']}"
        c.delete(tag)
        if not self.layout:
            return
        x0, y0, x1, y1 = self._field_rect(f)
        w, h = x1 - x0, y1 - y0
        kind = f["kind"]
        if kind in IMAGE_KINDS:
            size = (max(1, round(w)), max(1, round(h)))
            key = (id(f["image"]), size)
            cached = self.photos.get(f["id"])
            if not cached or cached[0] != key:
                cached = (key, ImageTk.PhotoImage(f["image"].resize(size, LANCZOS), master=self.win))
                self.photos[f["id"]] = cached
            c.create_image(x0, y0, image=cached[1], anchor="nw", tags=(tag, "field"))
        elif kind == "check":
            points = [v for a, b in CHECK_POINTS for v in (x0 + a * w, y0 + b * h)]
            c.create_line(*points, fill=INK_TEXT, width=max(1.0, 0.12 * w), capstyle="round", joinstyle="round",
                          tags=(tag, "field"))
        elif not (self.edit and self.edit["id"] == f["id"]):
            text, color = (f["text"], INK_TEXT) if f["text"] else (KINDS[kind]["label"], PLACEHOLDER)
            c.create_text(x0, y0, text=text, anchor="nw", fill=color,
                          font=(TEXT_FAMILY, -max(1, round(f["size"] * self.zoom))), tags=(tag, "field"))
        c.tag_raise("hover")
        c.tag_raise("sel")

    def _set_hover(self, fid):
        if fid == self.hover:
            return
        self.hover = fid
        self.canvas.delete("hover")
        f = self._field(fid)
        if f and fid != self.selected:
            self.canvas.create_rectangle(*self._field_rect(f, self.px(3)), outline=HOVER, tags="hover")

    def _draw_selection(self):
        c, S = self.canvas, self.px
        c.delete("sel")
        f = self._field(self.selected)
        if not f or not self.layout:
            self._destroy_toolbar()
            return
        x0, y0, x1, y1 = self._field_rect(f, S(3))
        c.create_rectangle(x0, y0, x1, y1, outline=ACCENT, width=max(1, S(1.5)), tags="sel")
        r = S(4.5)
        c.create_rectangle(x1 - r, y1 - r, x1 + r, y1 + r, fill=CARD, outline=ACCENT, width=max(1, S(1.5)),
                           tags=("sel", "handle"))
        if self.toolbar is None or self.toolbar_for != f["id"]:
            self._build_toolbar(f)
        height = self.toolbar.winfo_reqheight()
        if y0 - height - S(8) >= c.canvasy(0):
            c.coords(self.toolbar_win, x0, y0 - S(6))
            c.itemconfig(self.toolbar_win, anchor="sw")
        else:
            c.coords(self.toolbar_win, x0, y1 + S(6))
            c.itemconfig(self.toolbar_win, anchor="nw")

    def _build_toolbar(self, f):
        self._destroy_toolbar()
        S, fid, kind = self.px, f["id"], f["kind"]
        bar = tk.Frame(self.canvas, bg=CARD, highlightthickness=1, highlightbackground="#CBD0DC")

        def button(text, command, style="toolbar"):
            b = FlatButton(bar, text, command, kind=style, font=self.f.small_bold, padx=S(8), pady=S(3))
            b.pack(side="left", padx=S(1), pady=S(1))
            return b

        if kind in ("signature", "initials"):
            button("Change", lambda: self.change_adopted(kind))
        if kind == "initials" and len(self.page_sizes) > 1:
            button("Every page", lambda: self.copy_to_all_pages(fid))
        if kind == "image":
            button("Replace", lambda: self.replace_image(fid))
        if kind == "date":
            fmt = button("Format ▾", None)
            fmt._command = lambda: self.date_menu(fid, fmt)
        if kind in TEXT_KINDS:
            button("Edit", lambda: self.start_edit(fid))
        if kind in TEXT_KINDS:
            button("A−", lambda: self.bump_size(fid, -1))
            button("A+", lambda: self.bump_size(fid, +1))
        button("Delete", lambda: self.delete_field(fid), style="danger")
        bar.update_idletasks()  # so its height is known when deciding above or below the field
        self.toolbar, self.toolbar_for = bar, fid
        self.toolbar_win = self.canvas.create_window(0, 0, window=bar, anchor="sw", tags="toolbar")

    def _destroy_toolbar(self):
        if self.toolbar is not None:
            try:
                self.canvas.delete(self.toolbar_win)
                self.toolbar.destroy()
            except tk.TclError:
                pass
        self.toolbar = self.toolbar_win = self.toolbar_for = None

    def select(self, fid):
        if fid != self.selected:
            self._destroy_toolbar()
        self.selected = fid
        self.canvas.delete("hover")
        self.hover = None
        self._draw_selection()

    # ---- palette: drag a field onto the page, or click then click ---------

    def _image_box(self, kind, image):
        max_w, max_h = IMAGE_BOX[kind]
        ratio = image.width / image.height
        w, h = max_h * ratio, max_h
        if w > max_w:
            w, h = max_w, max_w / ratio
        return w, h

    def _default_text(self, kind):
        if kind == "date":
            return format_date(self.date_fmt)
        if kind == "name":
            return self.store.settings.get("name", "")
        return ""

    def _ghost_size(self, kind):
        """Size (points) and preview (picture or text) of a new field, before it's placed."""
        if kind in ("signature", "initials"):
            img = self.store.get(kind)
            if img is not None:
                return (*self._image_box(kind, img), img)
            return (IMAGE_BOX[kind][1] * (4.0 if kind == "signature" else 1.8), IMAGE_BOX[kind][1], None)
        if kind == "image":
            return 140.0, 90.0, None
        if kind == "check":
            return 16.0, 16.0, None
        text = self._default_text(kind)
        return (*text_box(text or KINDS[kind]["label"], TEXT_SIZE), text)

    def _palette_press(self, kind, event):
        self.commit_edit()
        self.cancel_placing()
        self.drag = {"mode": "palette", "kind": kind, "x0": event.x_root, "y0": event.y_root, "moved": False}

    def _palette_motion(self, event):
        d = self.drag
        if not d or d["mode"] != "palette":
            return
        if not d["moved"]:
            if abs(event.x_root - d["x0"]) + abs(event.y_root - d["y0"]) < 6:
                return
            d["moved"] = True
            self._make_ghost(d["kind"])
        self._move_ghost(event.x_root, event.y_root)

    def _palette_release(self, event):
        d, self.drag = self.drag, None
        if not d or d["mode"] != "palette":
            return
        if not d["moved"]:
            self.start_placing(d["kind"])
            return
        self._destroy_ghost()
        target = self._root_to_page(event.x_root, event.y_root)
        if target is not None:
            self.add_field(d["kind"], *target)

    def _make_ghost(self, kind):
        self._destroy_ghost()
        S, z, k = self.px, self.zoom, KINDS[kind]
        w_pt, h_pt, preview = self._ghost_size(kind)
        w, h = max(S(40), round(w_pt * z)), max(S(18), round(h_pt * z))
        g = tk.Toplevel(self.win)
        g.overrideredirect(True)
        try:
            g.attributes("-alpha", 0.86)
            g.attributes("-topmost", True)
        except tk.TclError:
            pass
        box = tk.Frame(g, width=w, height=h, bg=k["tint"], highlightthickness=1, highlightbackground=ACCENT)
        box.pack()
        box.pack_propagate(False)
        if isinstance(preview, Image.Image):
            photo = ImageTk.PhotoImage(sig.fit_image(preview, w - 4, h - 4, upscale=True), master=g)
            label = tk.Label(box, image=photo, bg=k["tint"])
            label.image = photo
        elif kind == "check":
            label = tk.Label(box, text="✓", bg=k["tint"], fg=INK_TEXT, font=(self.f.family, -max(10, round(h * 0.8)), "bold"))
        elif preview:
            label = tk.Label(box, text=preview, bg=k["tint"], fg=INK_TEXT,
                             font=(TEXT_FAMILY, -max(8, round(TEXT_SIZE * z))))
        else:
            label = tk.Label(box, text=k["label"], bg=k["tint"], fg=k["color"], font=self.f.small_bold)
        label.pack(expand=True, fill="both")
        self.ghost = (g, w, h)

    def _move_ghost(self, xr, yr):
        if self.ghost:
            g, w, h = self.ghost
            g.geometry(f"+{xr - w // 2}+{yr - h // 2}")

    def _destroy_ghost(self):
        if self.ghost:
            try:
                self.ghost[0].destroy()
            except tk.TclError:
                pass
        self.ghost = None

    def start_placing(self, kind):
        self.placing = kind
        self.canvas.config(cursor="crosshair")
        self.show_message(f"Click on the page where the {KINDS[kind]['label'].lower()} should go. Esc cancels.")

    def cancel_placing(self):
        if self.placing:
            self.placing = None
            self.canvas.config(cursor="")
            self.canvas.delete("ghost")
            self.hide_message()

    # ---- adding, changing and removing fields ------------------------------

    def add_field(self, kind, page, cx, cy, image=None):
        """Add a field of this kind centred on (cx, cy), in points on that page."""
        self.commit_edit()
        if kind in ("signature", "initials"):
            image = self.adopted_image(kind)
            if image is None:
                return None
        elif kind == "image" and image is None:
            image = self.ask_image()
            if image is None:
                return None
        f = {"id": self.next_id, "kind": kind, "page": page}
        self.next_id += 1
        if kind in TEXT_KINDS:
            f["size"] = TEXT_SIZE
            f["text"] = self._default_text(kind)
            if kind == "date":
                f["fmt"] = self.date_fmt
            f["w"], f["h"] = text_box(f["text"] or KINDS[kind]["label"], f["size"])
        elif kind == "check":
            f["w"] = f["h"] = 16.0
        else:
            f["image"] = image
            f["w"], f["h"] = self._image_box(kind, image)
        f["x"], f["y"] = cx - f["w"] / 2, cy - f["h"] / 2
        self._clamp(f)
        before = self._snapshot()
        self.fields.append(f)
        self.draw_field(f)
        self.select(f["id"])
        if kind in TEXT_KINDS and not f["text"]:
            self.start_edit(f["id"], new=True, before=before)
        else:
            self._push_history(before)
        return f

    def adopted_image(self, kind):
        img = self.store.get(kind)
        if img is not None:
            return img
        meta, name = self.store.meta("signature"), self.store.settings.get("name", "")
        if kind == "initials" and meta.get("method") == "type" and name and sig.style_path(meta.get("style")):
            # Like DocuSign: a typed signature brings matching initials with it.
            text = sig.initials_from(name)
            color = meta.get("color") or sig.INKS[0][1]
            img = sig.render_typed(text, sig.style_path(meta.get("style")), color, size=220)
            if img is not None:
                self.store.adopt("initials", img, {"method": "type", "style": meta.get("style"), "color": color,
                                                   "text": text}, self.store.remember)
                self._refresh_sidebar()
                self.show_message("Your initials were made from your typed signature. "
                                  "Select them and choose Change to use different ones.", timeout=7000)
                return img
        self.modal = True
        try:
            img = sig.adopt(self.win, kind, self.store)
        finally:
            self.modal = False
        self._refresh_sidebar()
        return img

    def change_adopted(self, kind):
        self.commit_edit()
        self.modal = True
        try:
            img = sig.adopt(self.win, kind, self.store)
        finally:
            self.modal = False
        self._refresh_sidebar()
        if img is None:
            return
        before, changed = self._snapshot(), False
        for f in self.fields:
            if f["kind"] == kind:  # every Signature (or Initials) field shows the new one
                f["image"] = img
                f["w"] = f["h"] * img.width / img.height
                self._clamp(f)
                self.draw_field(f)
                changed = True
        if changed:
            self._push_history(before)
            self._draw_selection()

    def ask_image(self):
        self.modal = True
        try:
            path = filedialog.askopenfilename(parent=self.win, title="Choose a picture", filetypes=sig.IMAGE_TYPES)
        finally:
            self.modal = False
        if not path:
            return None
        try:
            return sig.load_image_file(path)
        except PdfLockError as e:
            self.show_message(str(e), "error", timeout=6000)
            return None

    def replace_image(self, fid):
        f = self._field(fid)
        img = self.ask_image() if f else None
        if img is None:
            return
        before = self._snapshot()
        f["image"] = img
        f["w"] = f["h"] * img.width / img.height
        self._clamp(f)
        self.draw_field(f)
        self._draw_selection()
        self._push_history(before)

    def delete_field(self, fid):
        f = self._field(fid)
        if not f:
            return
        before = self._snapshot()
        self.fields.remove(f)
        self.canvas.delete(f"f{fid}")
        self.photos.pop(fid, None)
        if self.selected == fid:
            self.select(None)
        if self.hover == fid:
            self._set_hover(None)
        self._push_history(before)

    def bump_size(self, fid, delta):
        f = self._field(fid)
        if not f or f["kind"] not in TEXT_KINDS:
            return
        before = self._snapshot()
        f["size"] = min(48.0, max(6.0, round(f["size"]) + delta))
        f["w"], f["h"] = text_box(f["text"] or KINDS[f["kind"]]["label"], f["size"])
        self._clamp(f)
        self.draw_field(f)
        self._draw_selection()
        self._push_history(before)

    def date_menu(self, fid, widget):
        f = self._field(fid)
        if not f:
            return
        menu = tk.Menu(self.win, tearoff=0, font=self.f.body)
        today = _dt.date.today()
        for key, (pattern, fn) in DATE_FORMATS.items():
            mark = "✓  " if f.get("fmt") == key else "     "
            menu.add_command(label=f"{mark}{fn(today)}    ({pattern})", command=lambda k=key: self.set_date_format(fid, k))
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def set_date_format(self, fid, key):
        f = self._field(fid)
        if not f or key not in DATE_FORMATS:
            return
        before = self._snapshot()
        f["fmt"], f["text"] = key, format_date(key)
        f["w"], f["h"] = text_box(f["text"], f["size"])
        self._clamp(f)
        self.draw_field(f)
        self._draw_selection()
        self._push_history(before)
        self.date_fmt = key  # new date fields use it too
        self.store.settings["date_format"] = key
        self.store.save_prefs()

    def copy_to_all_pages(self, fid):
        f = self._field(fid)
        if not f:
            return
        before, added = self._snapshot(), 0
        ow, oh = self.page_sizes[f["page"]]
        for i, (pw, ph) in enumerate(self.page_sizes):
            if i == f["page"] or any(o["kind"] == f["kind"] and o["page"] == i for o in self.fields):
                continue
            copy = dict(f, id=self.next_id, page=i, x=f["x"] * pw / ow, y=f["y"] * ph / oh)
            self.next_id += 1
            self._clamp(copy)
            self.fields.append(copy)
            self.draw_field(copy)
            added += 1
        if added:
            self._push_history(before)
            self.show_message(f"Added your initials to {added} more page{'s' if added != 1 else ''}.", "success",
                              timeout=5000)
        else:
            self.show_message("Every page already has initials.", timeout=4000)

    # ---- typing into Text, Name and Date fields ----------------------------

    def _edit_width(self, f, text):
        return max(self.px(130), text_width(text or "", f["size"]) * self.zoom + self.px(26))

    def start_edit(self, fid, new=False, before=None):
        f = self._field(fid)
        if not f or f["kind"] not in TEXT_KINDS or not self.layout:
            return
        self.commit_edit()
        self.select(fid)
        x0, y0 = self._to_canvas(f["page"], f["x"], f["y"])
        var = tk.StringVar(value=f["text"])
        entry = tk.Entry(self.canvas, textvariable=var, font=(TEXT_FAMILY, -max(6, round(f["size"] * self.zoom))),
                         relief="flat", bd=0, bg="#FFFBE6", fg=INK_TEXT, insertbackground=INK_TEXT,
                         highlightthickness=1, highlightbackground=ACCENT, highlightcolor=ACCENT)
        win_id = self.canvas.create_window(x0 - 2, y0 - 1, window=entry, anchor="nw", width=self._edit_width(f, f["text"]))
        self.edit = {"id": fid, "entry": entry, "var": var, "win": win_id, "new": new,
                     "before": before or self._snapshot(), "old": f["text"]}
        var.trace_add("write", lambda *_: self.canvas.itemconfig(win_id, width=self._edit_width(f, var.get())))
        entry.bind("<Return>", lambda e: (self.commit_edit(), "break")[1])
        entry.bind("<Escape>", lambda e: (self.cancel_edit(), "break")[1])
        entry.bind("<FocusOut>", lambda e: self.commit_edit())
        self.draw_field(f)
        entry.focus_set()
        entry.select_range(0, "end")
        entry.icursor("end")

    def _close_entry(self, e):
        try:
            self.canvas.delete(e["win"])
            e["entry"].destroy()
        except tk.TclError:
            pass

    def commit_edit(self):
        e, self.edit = self.edit, None
        if not e:
            return
        text = e["var"].get().strip()
        self._close_entry(e)
        f = self._field(e["id"])
        if not f:
            return
        if not text:  # an empty field isn't worth keeping
            self.fields.remove(f)
            self.canvas.delete(f"f{f['id']}")
            if self.selected == f["id"]:
                self.select(None)
            if not e["new"]:
                self._push_history(e["before"])
            return
        if e["new"] or text != e["old"]:
            f["text"] = text
            if f["kind"] == "name" and not self.store.settings.get("name"):
                self.store.set_name(text)
            f["w"], f["h"] = text_box(text, f["size"])
            self._clamp(f)
            self._push_history(e["before"])
        self.draw_field(f)
        self._draw_selection()
        self.canvas.focus_set()

    def cancel_edit(self):
        e, self.edit = self.edit, None
        if not e:
            return
        self._close_entry(e)
        f = self._field(e["id"])
        if f and e["new"]:
            self.fields.remove(f)
            self.canvas.delete(f"f{f['id']}")
            self.select(None)
        elif f:
            self.draw_field(f)
            self._draw_selection()
        self.canvas.focus_set()

    def edit_field(self, fid):
        f = self._field(fid)
        if not f:
            return
        if f["kind"] in ("signature", "initials"):
            self.change_adopted(f["kind"])
        elif f["kind"] == "image":
            self.replace_image(fid)
        elif f["kind"] in TEXT_KINDS:
            self.start_edit(fid)

    # ---- mouse on the pages ------------------------------------------------

    def _canvas_xy(self, event):
        return self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)

    def _on_press(self, event):
        self.canvas.focus_set()  # also finishes any typing in progress
        cx, cy = self._canvas_xy(event)
        if self.placing:
            kind = self.placing
            self.cancel_placing()
            target = self._canvas_to_page(cx, cy, nearest=True)
            if target:
                self.add_field(kind, *target)
            return
        f = self._field(self.selected)
        if f and self._on_handle(f, cx, cy):
            self.drag = {"mode": "resize", "id": f["id"], "before": self._snapshot(), "changed": False,
                         "w": f["w"], "h": f["h"], "size": f.get("size")}
            return
        hit = self._hit(cx, cy)
        self.select(hit["id"] if hit else None)
        if hit:
            x0, y0 = self._to_canvas(hit["page"], hit["x"], hit["y"])
            self.drag = {"mode": "move", "id": hit["id"], "dx": cx - x0, "dy": cy - y0, "before": self._snapshot(),
                         "changed": False}

    def _on_drag(self, event):
        d = self.drag
        f = self._field(d["id"]) if d and d["mode"] in ("move", "resize") else None
        if not f:
            return
        cx, cy = self._canvas_xy(event)
        z = self.zoom
        if d["mode"] == "move":
            x0, y0 = self.layout[f["page"]][:2]
            f["x"], f["y"] = (cx - d["dx"] - x0) / z, (cy - d["dy"] - y0) / z
        else:
            left, _top = self._to_canvas(f["page"], f["x"], f["y"])
            pw = self.page_sizes[f["page"]][0]
            factor = max(8.0, min(pw - f["x"], (cx - left) / z)) / d["w"]
            if f["kind"] in TEXT_KINDS:
                f["size"] = min(72.0, max(5.0, d["size"] * factor))
                f["w"], f["h"] = text_box(f["text"] or KINDS[f["kind"]]["label"], f["size"])
            else:
                f["w"], f["h"] = d["w"] * factor, d["h"] * factor
        d["changed"] = True
        self.draw_field(f)
        self._draw_selection()

    def _on_release(self, _event):
        d, self.drag = self.drag, None
        f = self._field(d["id"]) if d and d["mode"] in ("move", "resize") else None
        if not f:
            return
        if d["mode"] == "move" and d["changed"]:
            # it belongs to whichever page its middle was dropped on
            cx, cy = self._to_canvas(f["page"], f["x"] + f["w"] / 2, f["y"] + f["h"] / 2)
            target = self._canvas_to_page(cx, cy, nearest=True)
            if target:
                f["page"], f["x"], f["y"] = target[0], target[1] - f["w"] / 2, target[2] - f["h"] / 2
        self._clamp(f)
        if d["changed"]:
            self._push_history(d["before"])
        self.draw_field(f)
        self._draw_selection()

    def _on_double(self, event):
        hit = self._hit(*self._canvas_xy(event))
        if hit:
            self.drag = None
            self.edit_field(hit["id"])

    def _on_hover(self, event):
        cx, cy = self._canvas_xy(event)
        c = self.canvas
        if self.placing:
            c.delete("ghost")
            w_pt, h_pt, _ = self._ghost_size(self.placing)
            w, h = w_pt * self.zoom, h_pt * self.zoom
            c.create_rectangle(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, outline=ACCENT, dash=(4, 3), tags="ghost")
            c.create_text(cx, cy, text=KINDS[self.placing]["label"], fill=ACCENT, font=self.f.small_bold, tags="ghost")
            return
        if self.drag:
            return
        f = self._field(self.selected)
        if f and self._on_handle(f, cx, cy):
            c.config(cursor="size_nw_se")
            return
        hit = self._hit(cx, cy)
        c.config(cursor="fleur" if hit else "")
        self._set_hover(hit["id"] if hit else None)

    def _on_wheel(self, event):
        if self.modal:
            return None
        if event.state & 0x0004:  # Ctrl: zoom
            self._zoom_wheel += event.delta
            if abs(self._zoom_wheel) >= 120:
                (self.zoom_in if self._zoom_wheel > 0 else self.zoom_out)()
                self._zoom_wheel = 0.0
            return "break"
        self._wheel += -event.delta / 40.0
        steps = int(self._wheel)
        if steps:
            self._wheel -= steps
            if event.state & 0x0001:  # Shift: sideways
                self.canvas.xview_scroll(steps, "units")
            else:
                self.canvas.yview_scroll(steps, "units")
        return "break"

    # ---- keyboard --------------------------------------------------------

    def _bind_keys(self):
        w = self.win
        w.bind("<Delete>", self._key_delete)
        w.bind("<BackSpace>", self._key_delete)
        w.bind("<Escape>", self._key_escape)
        for seq in ("<Control-z>", "<Control-Z>"):
            w.bind(seq, lambda e: None if self.edit else self.undo())
        for seq in ("<Control-s>", "<Control-S>"):
            w.bind(seq, lambda e: self.save())
        for seq in ("<Control-plus>", "<Control-equal>", "<Control-KP_Add>"):
            w.bind(seq, lambda e: self.zoom_in())
        for seq in ("<Control-minus>", "<Control-KP_Subtract>"):
            w.bind(seq, lambda e: self.zoom_out())
        w.bind("<Control-0>", lambda e: self.fit_width())
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            w.bind(f"<{key}>", lambda e, d=(dx, dy): self._key_nudge(d, 1))
            w.bind(f"<Shift-{key}>", lambda e, d=(dx, dy): self._key_nudge(d, 10))
        w.bind("<MouseWheel>", self._on_wheel)

    def _key_delete(self, _event):
        if not self.edit and self.selected is not None:
            self.delete_field(self.selected)

    def _key_escape(self, _event):
        if self.placing:
            self.cancel_placing()
        elif self.selected is not None:
            self.select(None)

    def _key_nudge(self, delta, step):
        if self.edit:
            return
        f = self._field(self.selected)
        if not f:
            self.canvas.yview_scroll(delta[1] * 2, "units")
            return
        before = self._snapshot()
        f["x"] += delta[0] * step
        f["y"] += delta[1] * step
        self._clamp(f)
        self.draw_field(f)
        self._draw_selection()
        self._push_history(before)

    # ---- undo ------------------------------------------------------------

    def _snapshot(self):
        return [dict(f) for f in self.fields], self.selected

    def _push_history(self, snapshot):
        self.history.append(snapshot)
        del self.history[:-60]
        self.undo_btn.set_enabled(True)
        self.dirty = True

    def undo(self):
        self.commit_edit()
        if not self.history:
            return
        fields, selected = self.history.pop()
        self.fields = fields
        self._destroy_toolbar()
        self.canvas.delete("field")
        self.canvas.delete("hover")
        self.hover = None
        for f in self.fields:
            self.draw_field(f)
        self.selected = selected if self._field(selected) else None
        self._draw_selection()
        self.undo_btn.set_enabled(bool(self.history))
        self.dirty = True

    # ---- messages --------------------------------------------------------

    def show_message(self, text, kind="info", links=(), timeout=None):
        bg, fg = {"info": (ACCENT_SOFT, TEXT), "success": ("#E6F6EE", SUCCESS), "error": ("#FDECEC", ERROR)}[kind]
        for w in (self.msg_bar, self.msg_links, self.msg_close):
            w.config(bg=bg)
        self.msg_label.config(text=text, bg=bg, fg=fg)
        for w in self.msg_links.winfo_children():
            w.destroy()
        for label, command in links:
            link = tk.Label(self.msg_links, text=label, font=self.f.link, bg=bg, fg=ACCENT, cursor="hand2")
            link.pack(side="left", padx=(0, self.px(14)))
            link.bind("<Button-1>", lambda e, c=command: c())
        if not self.msg_bar.winfo_ismapped():
            self.msg_bar.pack(fill="x", before=self.body)
        if self._msg_job:
            self.win.after_cancel(self._msg_job)
            self._msg_job = None
        if timeout:
            self._msg_job = self.win.after(timeout, self.hide_message)

    def hide_message(self):
        if self._msg_job:
            self.win.after_cancel(self._msg_job)
            self._msg_job = None
        self.msg_bar.pack_forget()

    # ---- files dropped on the editor ---------------------------------------

    def _on_files_dropped(self, paths, xr, yr):
        if self.modal:
            return
        pictures = [p for p in paths if p.lower().endswith(sig.IMAGE_EXTS)]
        if pictures:
            try:
                img = sig.load_image_file(pictures[0])
            except PdfLockError as e:
                self.show_message(str(e), "error", timeout=6000)
                return
            target = self._root_to_page(xr, yr) or self._view_anchor()
            if target:
                self.add_field("image", *target, image=img)
        elif any(p.lower().endswith(".pdf") for p in paths):
            self.show_message(f"To sign a different PDF, drop it on the main {APP_NAME} window.", timeout=6000)

    # ---- saving & closing --------------------------------------------------

    def save(self) -> bool:
        self.commit_edit()
        self.cancel_placing()
        fields = [f for f in self.fields if f["kind"] not in TEXT_KINDS or f["text"].strip()]
        if not fields:
            self.show_message("Place at least one field on the page first.", "error", timeout=5000)
            return False
        suggested = suggest_output(self.src, "sign")
        self.modal = True
        try:
            path = filedialog.asksaveasfilename(
                parent=self.win, title="Save signed copy", defaultextension=".pdf",
                initialdir=os.path.dirname(suggested), initialfile=os.path.basename(suggested),
                filetypes=[("PDF files", "*.pdf")])
        finally:
            self.modal = False
        if not path:
            return False
        self.win.config(cursor="watch")
        self.win.update_idletasks()
        try:
            save_signed(self.src, self.password, fields, path, keep_password=self.needs_password)
        except PdfLockError as e:
            self.show_message(str(e), "error")
            return False
        except Exception as e:  # unexpected: still say something useful
            self.show_message(f"Couldn't save the signed copy: {e}", "error")
            return False
        finally:
            self.win.config(cursor="")
        self.dirty = False
        saved = self.last_saved = os.path.abspath(path)
        links = [("Open", lambda: open_path(saved)), ("Show in folder", lambda: reveal_in_folder(saved))]
        name = shorten(os.path.basename(saved), 48)
        if self.needs_password:
            text = f"Saved {name}. It opens with the same password as the original."
        else:
            text = f"Saved {name}."
            if self.on_protect:
                links.append(("Add a password…", lambda: self.on_protect(saved)))
        self.show_message(text, "success", links)
        return True

    def close(self):
        self.commit_edit()
        if self.dirty:
            answer = messagebox.askyesnocancel(APP_NAME, "Save a signed copy before closing?", parent=self.win)
            if answer is None or (answer and not self.save()):
                return
        self._destroy_ghost()
        try:
            self.doc.close()
        except Exception:
            pass
        self.win.destroy()
        if self.on_close:
            self.on_close(self)
