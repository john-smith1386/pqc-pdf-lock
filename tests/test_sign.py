"""Sign & fill: fields land where they were placed (also on rotated pages) and a PDF's password is kept.

Run:  python tests/test_sign.py      (or: python -m pytest tests)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["PDF_LOCK_DATA_DIR"] = tempfile.mkdtemp(prefix="pdflock-data-")  # don't touch real settings

import pymupdf as fitz  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import pdf_lock as P  # noqa: E402
import pdf_sign as G  # noqa: E402
import signatures as sig  # noqa: E402
from pdf_common import PdfLockError  # noqa: E402


def make_sample(path):
    doc = fitz.open()
    p0 = doc.new_page(width=612, height=792)
    p0.insert_text((72, 100), "Page one: please sign below", fontsize=14)
    p0.draw_line((72, 700), (300, 700))
    p1 = doc.new_page(width=612, height=792)
    p1.insert_text((72, 100), "Page two is rotated", fontsize=14)
    p1.set_rotation(90)
    p2 = doc.new_page(width=842, height=595)
    p2.insert_text((72, 100), "Page three is landscape", fontsize=14)
    doc.save(path)
    doc.close()


def render(path, index, password=None):
    doc = fitz.open(path)
    if password:
        doc.authenticate(password)
    pix = doc[index].get_pixmap(alpha=False)  # 1 pixel per point, page as displayed
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    doc.close()
    return img


def ink(img, box):
    """Share of non-white pixels inside box."""
    px = list(img.crop(tuple(int(round(v)) for v in box)).convert("L").getdata())
    return sum(1 for v in px if v < 200) / max(1, len(px))


def text_field(kind, page, x, y, text, size=11.0):
    w, h = G.text_box(text, size)
    return {"kind": kind, "page": page, "x": x, "y": y, "w": w, "h": h, "text": text, "size": size}


def test_sign_and_fill():
    d = tempfile.mkdtemp(prefix="pdflock-sign-")
    src = os.path.join(d, "Contract.pdf")
    make_sample(src)
    doc, needs = G.open_for_signing(src)
    sizes = [(p.rect.width, p.rect.height) for p in doc]
    doc.close()
    assert not needs and sizes == [(612, 792), (792, 612), (842, 595)], sizes  # sizes as displayed

    style = sig.find_styles()[0]
    signature = sig.render_typed("Jordan Avery", style["path"], "#1C3F94")
    initials = sig.render_typed("JA", style["path"], "#1C3F94")
    stamp = Image.new("RGBA", (300, 200), (200, 30, 30, 255))
    sw = 36 * signature.width / signature.height
    fields = [
        {"kind": "signature", "page": 0, "x": 80, "y": 655, "w": sw, "h": 36, "image": signature},
        text_field("date", 0, 350, 680, G.format_date("long")),
        text_field("name", 0, 80, 715, "Jordan Avery"),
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

    # text is searchable and exactly where it was placed, rotated page included
    res = fitz.open(out)
    assert not res.needs_pass and res[1].rotation == 0
    for f in fields:
        if f["kind"] in G.TEXT_KINDS:
            hits = res[f["page"]].search_for(f["text"])
            assert hits, f"text not found: {f['text']}"
            r = hits[0]
            assert abs(r.x0 - f["x"]) < 1.5 and abs(r.y0 - f["y"]) < 2.5 and abs(r.y1 - (f["y"] + f["h"])) < 2.5, \
                (f["text"], r, f)
    assert [len(res[i].get_images()) >= n for i, n in ((0, 1), (1, 1), (2, 2))] == [True, True, True]
    res.close()

    # pictures and the checkmark show up inside their boxes
    for f in fields:
        if f["kind"] not in G.TEXT_KINDS:
            box = (f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"])
            assert ink(render(out, f["page"]), box) > ink(render(src, f["page"]), box) + 0.03, (f["kind"], f["page"])

    # the rotated page looks the same outside the fields
    before, after = render(src, 1), render(out, 1)
    box = (60, 60, 400, 140)
    diff = sum(abs(a - b) for a, b in zip(before.crop(box).convert("L").getdata(), after.crop(box).convert("L").getdata()))
    assert before.size == after.size and diff < 2000, diff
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
    res = fitz.open(signed_locked)
    assert res.needs_pass and not res.authenticate("wrong") and res.authenticate("s3cret!")
    assert res[0].search_for("Jordan Avery")
    res.close()
    assert P.inspect_pdf(signed_locked)["needs_password"]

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
