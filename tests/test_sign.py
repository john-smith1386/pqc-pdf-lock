"""Sign & fill: fields land where they were placed (also on rotated pages) and a PDF's password is kept.

Run:  python tests/test_sign.py      (or: python -m pytest tests)
"""
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PDF_LOCK_DATA_DIR"] = tempfile.mkdtemp(prefix="pdflock-data-")  # don't touch real settings

import pypdfium2 as pdfium  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from pypdf import PdfReader, PdfWriter  # noqa: E402
from reportlab.pdfgen import canvas  # noqa: E402

import pdf_sign as G  # noqa: E402
import pqc_pdf_lock as P  # noqa: E402
import signatures as sig  # noqa: E402
from pdf_common import PdfLockError  # noqa: E402


def make_sample(path):
    """Portrait page, portrait page rotated 90 degrees, landscape page."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for (w, h), text in (((612, 792), "Page one: please sign below"), ((612, 792), "Page two is rotated"),
                         ((842, 595), "Page three is landscape")):
        c.setPageSize((w, h))
        c.setFont("Helvetica", 14)
        c.drawString(72, h - 100, text)
        if text.startswith("Page one"):
            c.line(72, h - 700, 300, h - 700)
        c.showPage()
    c.save()
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(buf.getvalue())))
    writer.pages[1].rotate(90)
    writer.write(path)


def render(path, index, password=None):
    """The page as displayed, 1 pixel per point."""
    pdf = pdfium.PdfDocument(path, password=password)
    page = pdf[index]
    img = page.render(scale=1).to_pil().convert("RGB")
    page.close()
    pdf.close()
    return img


def has_text(path, index, text, password=None):
    pdf = pdfium.PdfDocument(path, password=password)
    page = pdf[index]
    textpage = page.get_textpage()
    found = textpage.search(text).get_next() is not None
    textpage.close()
    page.close()
    pdf.close()
    return found


def ink(img, box):
    """Share of non-white pixels inside box."""
    px = list(img.crop(tuple(int(round(v)) for v in box)).convert("L").getdata())
    return sum(1 for v in px if v < 200) / max(1, len(px))


def changed(before, after, box):
    """Mean brightness change inside box (0-255)."""
    box = tuple(int(round(v)) for v in box)
    diff = ImageChops.difference(before.crop(box).convert("L"), after.crop(box).convert("L"))
    px = list(diff.getdata())
    return sum(px) / max(1, len(px))


def text_field(kind, page, x, y, text, size=11.0):
    w, h = G.text_box(text, size)
    return {"kind": kind, "page": page, "x": x, "y": y, "w": w, "h": h, "text": text, "size": size}


def wide_margin(picture):
    """The picture with a transparent margin a fifth as wide as it is tall, on each side."""
    return sig.trim(picture, pad=round(picture.height * 0.2))


def test_sign_and_fill():
    d = tempfile.mkdtemp(prefix="pdflock-sign-")
    src = os.path.join(d, "Contract.pdf")
    make_sample(src)
    doc, needs = G.open_for_signing(src)
    sizes = []
    for i in range(len(doc)):
        page = doc[i]
        sizes.append(tuple(page.get_size()))
        page.close()
    doc.close()
    assert not needs and sizes == [(612, 792), (792, 612), (842, 595)], sizes  # sizes as displayed

    style = sig.find_styles()[0]
    # The app's margin is only about 1 pt at these sizes, and some handwriting fonts (Brush Script, Freestyle
    # Script, and Snell Roundhand, the first one on a Mac) reach right into it. A wider margin keeps the
    # 2 pt corner checks below on transparent pixels, whatever font comes first.
    signature = wide_margin(sig.render_typed("Jordan Avery", style["path"], "#1C3F94"))
    initials = wide_margin(sig.render_typed("JA", style["path"], "#1C3F94"))
    stamp = Image.new("RGBA", (300, 200), (200, 30, 30, 255))
    sw = 36 * signature.width / signature.height
    fields = [
        {"kind": "signature", "page": 0, "x": 80, "y": 655, "w": sw, "h": 36, "image": signature},
        text_field("date", 0, 350, 670, G.format_date("long")),
        text_field("name", 0, 80, 720, "Jordan Avery"),
        text_field("text", 0, 72, 300, "Unicode check: Zoë, Ñandú, Łódź"),
        {"kind": "check", "page": 0, "x": 500, "y": 500, "w": 16, "h": 16},
        text_field("text", 1, 50, 40, "Rotated page OK"),
        {"kind": "signature", "page": 1, "x": 500, "y": 400, "w": sw, "h": 36, "image": signature},
        {"kind": "initials", "page": 2, "x": 760, "y": 540, "w": 28 * initials.width / initials.height, "h": 28,
         "image": initials},
        {"kind": "image", "page": 2, "x": 100, "y": 300, "w": 120, "h": 80, "image": stamp},
    ]
    out = os.path.join(d, "Contract_signed.pdf")
    G.save_signed(src, "", fields, out)
    assert PdfReader(out).pages[1].rotation == 90, "the page's own rotation should be kept"

    pages_before = [render(src, i) for i in range(3)]
    pages_after = [render(out, i) for i in range(3)]
    for f in fields:
        before, after = pages_before[f["page"]], pages_after[f["page"]]
        x, y, w, h = f["x"], f["y"], f["w"], f["h"]
        assert ink(after, (x, y, x + w, y + h)) > ink(before, (x, y, x + w, y + h)) + 0.02, (f["kind"], f["page"])
        if f["kind"] in G.TEXT_KINDS:
            assert has_text(out, f["page"], f["text"]), f"text not searchable: {f['text']}"
            # nothing spilled above, below or to the left: the text sits exactly in its box
            for band in ((x, y - 6, x + w, y - 1), (x, y + h + 1, x + w, y + h + 6), (x - 6, y, x - 1, y + h)):
                assert changed(before, after, band) < 3, (f["text"], band)
        if f["kind"] in ("signature", "initials"):
            # the picture's transparent margin stays transparent
            for cx, cy in ((x, y), (x + w - 2, y), (x, y + h - 2), (x + w - 2, y + h - 2)):
                assert changed(before, after, (cx, cy, cx + 2, cy + 2)) < 25, (f["kind"], "corner", cx, cy)

    # the rotated page looks the same outside the fields
    assert changed(pages_before[1], pages_after[1], (660, 50, 720, 280)) < 1
    assert os.path.getsize(out) < 400 * 1024  # the text font is subset, not embedded whole

    # a protected PDF: wrong password refused, signed copy keeps the password
    locked = os.path.join(d, "Locked.pdf")
    P.lock_pdf(src, locked, "s3cret!")
    try:
        G.open_for_signing(locked, "nope")
        raise AssertionError("wrong password accepted")
    except PdfLockError as e:
        assert "isn't right" in str(e)
    doc, needs = G.open_for_signing(locked, "s3cret!")
    assert needs
    doc.close()
    signed_locked = os.path.join(d, "Locked_signed.pdf")
    G.save_signed(locked, "s3cret!", fields[:3], signed_locked, keep_password=True)
    assert P.inspect_pdf(signed_locked)["needs_password"]
    assert has_text(signed_locked, 0, "Jordan Avery", password="s3cret!")

    # drawn and uploaded signatures
    drawn = sig.render_strokes([[(10, 50), (30, 20), (50, 60), (70, 25), (90, 55)], [(100, 30)]], "#1A1A1A", 2.6)
    assert drawn and drawn.mode == "RGBA" and drawn.getchannel("A").getbbox()
    photo = Image.new("RGB", (400, 160), (214, 210, 200))  # greyish paper, like a phone photo
    ImageDraw.Draw(photo).line([(40, 120), (120, 40), (200, 120), (300, 50)], fill=(30, 30, 40), width=8)
    photo_path = os.path.join(d, "photo.jpg")
    photo.save(photo_path, quality=92)
    uploaded = sig.load_image_file(photo_path, remove_white=True)
    assert uploaded.crop((0, 0, 8, 8)).getchannel("A").getextrema()[1] < 40  # paper became transparent

    assert [sig.initials_from(n) for n in ("Jordan Avery", "maria de la cruz", "Zoë", "")] == ["JA", "MC", "Z", ""]


if __name__ == "__main__":
    test_sign_and_fill()
    print("All sign & fill tests passed.")
