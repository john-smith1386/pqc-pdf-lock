"""Add / remove password round trips.

Run:  python tests/test_lock.py      (or: python -m pytest tests)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pypdf import PdfReader, PdfWriter  # noqa: E402

import pqc_pdf_lock as P  # noqa: E402


def make_pdf(path, text="Hello PDF Lock"):
    """A tiny one-page PDF with a line of text."""
    content = f"BT /F1 24 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
    ]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    with open(path, "wb") as f:
        f.write(out)


def text_of(path, pw=None):
    r = PdfReader(path)
    if r.is_encrypted:
        assert r.decrypt(pw), "decrypt failed"
    return r.pages[0].extract_text().strip()


def expect_error(fn, contains):
    try:
        fn()
    except P.PdfLockError as e:
        assert contains in str(e), f"wrong message: {e}"
        return str(e)
    raise AssertionError("expected PdfLockError")


def test_lock_and_unlock():
    d = tempfile.mkdtemp(prefix="pdflock-test-")
    src = os.path.join(d, "My Report.pdf")
    make_pdf(src)

    info = P.inspect_pdf(src)
    assert info == {"size": os.path.getsize(src), "pages": 1, "encrypted": False, "needs_password": False}, info

    # lock: AES-256, needs the password, text intact
    locked = P.suggest_output(src, "lock")
    assert os.path.basename(locked) == "My Report_locked.pdf", locked
    P.lock_pdf(src, locked, "s3cret!")
    info = P.inspect_pdf(locked)
    assert info["encrypted"] and info["needs_password"] and info["pages"] is None, info
    r = PdfReader(locked)
    assert not r.decrypt("wrong"), "wrong password accepted"
    assert r._encryption.V == 5, f"not AES-256 (V={r._encryption.V})"
    assert text_of(locked, "s3cret!") == "Hello PDF Lock"

    # wrong or missing password is refused and nothing is written
    expect_error(lambda: P.unlock_pdf(locked, os.path.join(d, "x.pdf"), "nope"), "isn't right")
    expect_error(lambda: P.unlock_pdf(locked, os.path.join(d, "x.pdf"), ""), "Enter its current password")
    assert not os.path.exists(os.path.join(d, "x.pdf"))

    # unlock: no encryption left, text intact
    unlocked = P.suggest_output(locked, "unlock")
    assert os.path.basename(unlocked) == "My Report_unlocked.pdf", unlocked
    P.unlock_pdf(locked, unlocked, "s3cret!")
    info = P.inspect_pdf(unlocked)
    assert not info["encrypted"] and info["pages"] == 1, info
    assert text_of(unlocked) == "Hello PDF Lock"
    with open(unlocked, "rb") as f:
        assert b"/Encrypt" not in f.read()
    expect_error(lambda: P.unlock_pdf(unlocked, os.path.join(d, "y.pdf"), ""), "nothing to remove")

    # change password: the old one stops working
    changed = os.path.join(d, "changed.pdf")
    P.lock_pdf(locked, changed, "newpass", current_password="s3cret!")
    assert not PdfReader(changed).decrypt("s3cret!") and text_of(changed, "newpass") == "Hello PDF Lock"
    expect_error(lambda: P.lock_pdf(locked, changed, "x", current_password="bad"), "isn't right")

    # replace the original in place, leaving no temp files behind
    inplace = os.path.join(d, "inplace.pdf")
    make_pdf(inplace)
    P.lock_pdf(inplace, inplace, "pw")
    assert P.inspect_pdf(inplace)["needs_password"]
    P.unlock_pdf(inplace, inplace, "pw")
    assert not P.inspect_pdf(inplace)["encrypted"]
    assert [f for f in os.listdir(d) if f.startswith(".pdflock-")] == [], "temp file left behind"

    # a PDF with restrictions but no open password unlocks with a blank password
    restricted = os.path.join(d, "restricted.pdf")
    w = PdfWriter(clone_from=PdfReader(src))
    w.encrypt(user_password="", owner_password="owner", permissions_flag=0, algorithm="AES-256")
    w.write(restricted)
    info = P.inspect_pdf(restricted)
    assert info["encrypted"] and not info["needs_password"] and info["pages"] == 1, info
    P.unlock_pdf(restricted, os.path.join(d, "restricted_unlocked.pdf"), "")
    assert not P.inspect_pdf(os.path.join(d, "restricted_unlocked.pdf"))["encrypted"]

    # friendly errors for files that aren't PDFs or don't exist
    junk = os.path.join(d, "not-a.pdf")
    with open(junk, "w") as f:
        f.write("hello")
    expect_error(lambda: P.inspect_pdf(junk), "couldn't be opened")
    expect_error(lambda: P.inspect_pdf(os.path.join(d, "nope.pdf")), "doesn't exist")

    # suggested names never overwrite an existing file
    open(os.path.join(d, "My Report_locked (2).pdf"), "wb").close()
    assert os.path.basename(P.suggest_output(src, "lock")) == "My Report_locked (3).pdf"

    assert [P.password_strength(p)[0] for p in ("abc", "abcdefgh", "Abcdefg1", "Abcdefgh12!x")] == \
        ["Weak", "Weak", "Fair", "Strong"]


if __name__ == "__main__":
    test_lock_and_unlock()
    print("All lock tests passed.")
