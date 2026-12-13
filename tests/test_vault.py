"""PQC vault round trips: lock a PDF in a vault, open it, change its passphrase, and spot damage.

Run:  python tests/test_vault.py      (or: python -m pytest tests)
"""
import getpass
import hashlib
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from pypdf import PdfReader, PdfWriter  # noqa: E402

import passphrase  # noqa: E402
import pqc_pdf_lock as P  # noqa: E402
import vault as V  # noqa: E402
from test_lock import expect_error, make_pdf, text_of  # noqa: E402

FAST = V.KdfParams(time_cost=1, memory_kib=8 * 1024, parallelism=1)  # tests only; real vaults use 512 MiB
PHRASE = "correct horse battery staple"


def read(path):
    with open(path, "rb") as f:
        return f.read()


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def sha(path):
    return hashlib.sha256(read(path)).hexdigest()


def new_pdf(name="My Report.pdf"):
    d = tempfile.mkdtemp(prefix="pqcvault-test-")
    src = os.path.join(d, name)
    make_pdf(src)
    return d, src


def test_vault_round_trip():
    d, src = new_pdf()
    dst = P.suggest_output(src, "vault")
    assert os.path.basename(dst) == "My Report.pqcvault", dst
    P.seal_pdf(src, dst, PHRASE, params=FAST)
    blob = read(dst)
    assert blob.startswith(V.MAGIC) and b"Hello PDF Lock" not in blob
    assert len(blob) == os.path.getsize(src) + V.HEADER_LEN + 16

    info = P.inspect_file(dst)
    assert info["vault"] and info["encrypted"] and info["needs_password"] and info["pages"] is None, info
    assert info["kdf"] == FAST, info
    assert P.inspect_file(src) == P.inspect_pdf(src) and not P.inspect_file(src).get("vault")

    # opening gives back the exact PDF that was locked
    out = P.suggest_output(dst, "unlock")
    assert os.path.basename(out) == "My Report_unlocked.pdf", out
    P.unlock_pdf(dst, out, PHRASE)
    assert sha(out) == sha(src) and text_of(out) == "Hello PDF Lock"

    # a wrong or missing passphrase is refused and nothing is written
    nope = os.path.join(d, "nope.pdf")
    expect_error(lambda: P.unlock_pdf(dst, nope, "Correct horse battery staple"), "isn't right")
    expect_error(lambda: P.unlock_pdf(dst, nope, ""), "Enter its passphrase")
    assert not os.path.exists(nope)

    # every vault gets its own salt and nonce, so its own key
    again = os.path.join(d, "again.pqcvault")
    P.seal_pdf(src, again, PHRASE, params=FAST)
    h1, h2 = V.read_header(blob), V.read_header(read(again))
    assert h1.salt != h2.salt and h1.nonce != h2.nonce and h1.check != h2.check

    # change the passphrase: vault in, vault out
    rekeyed = os.path.join(d, "rekeyed.pqcvault")
    P.seal_pdf(dst, rekeyed, "a new phrase", current_password=PHRASE, params=FAST)
    expect_error(lambda: P.unlock_pdf(rekeyed, nope, PHRASE), "isn't right")
    P.unlock_pdf(rekeyed, out, "a new phrase")
    assert sha(out) == sha(src)
    expect_error(lambda: P.seal_pdf(dst, rekeyed, "x", current_password="bad", params=FAST), "isn't right")

    # turn a vault back into a standard password-protected PDF
    standard = os.path.join(d, "standard.pdf")
    P.lock_pdf(dst, standard, "pdfpass", current_password=PHRASE)
    assert P.inspect_pdf(standard)["needs_password"] and text_of(standard, "pdfpass") == "Hello PDF Lock"

    # replace a vault in place with a new passphrase, leaving no temp files behind
    inplace = os.path.join(d, "inplace.pqcvault")
    P.seal_pdf(src, inplace, "one", params=FAST)
    P.seal_pdf(inplace, inplace, "two", current_password="one", params=FAST)
    P.unlock_pdf(inplace, out, "two")
    assert sha(out) == sha(src)
    assert [f for f in os.listdir(d) if f.startswith(".pdflock-")] == [], "temp file left behind"

    # suggested names never overwrite a file, and drop an old _locked tag
    assert os.path.basename(P.suggest_output(src, "vault")) == "My Report (2).pqcvault"
    assert os.path.basename(P.suggest_output(os.path.join(d, "x_locked.pdf"), "vault")) == "x.pqcvault"


def test_vault_from_protected_pdf():
    """A PDF's own password or restrictions come off first, so the passphrase is the only lock."""
    d, src = new_pdf()
    locked, v, out = (os.path.join(d, n) for n in ("locked.pdf", "locked.pqcvault", "out.pdf"))
    P.lock_pdf(src, locked, "old")
    expect_error(lambda: P.seal_pdf(locked, v, PHRASE, params=FAST), "Enter its current password")
    expect_error(lambda: P.seal_pdf(locked, v, PHRASE, current_password="bad", params=FAST), "isn't right")
    P.seal_pdf(locked, v, PHRASE, current_password="old", params=FAST)
    P.unlock_pdf(v, out, PHRASE)
    info = P.inspect_pdf(out)
    assert not info["encrypted"] and info["pages"] == 1 and text_of(out) == "Hello PDF Lock", info

    restricted = os.path.join(d, "restricted.pdf")
    w = PdfWriter(clone_from=PdfReader(src))
    w.encrypt(user_password="", owner_password="owner", permissions_flag=0, algorithm="AES-256")
    w.write(restricted)
    P.seal_pdf(restricted, v, PHRASE, params=FAST)
    P.unlock_pdf(v, out, PHRASE)
    assert not P.inspect_pdf(out)["encrypted"]


def test_damaged_vaults():
    d, src = new_pdf()
    v, bad, out = (os.path.join(d, n) for n in ("ok.pqcvault", "bad.pqcvault", "out.pdf"))
    P.seal_pdf(src, v, PHRASE, params=FAST)
    blob = read(v)

    def flip(i):
        return blob[:i] + bytes([blob[i] ^ 1]) + blob[i + 1:]

    def refused(data, contains):
        write(bad, data)
        expect_error(lambda: P.unlock_pdf(bad, out, PHRASE), contains)
        assert not os.path.exists(out)

    refused(flip(len(blob) - 1), "changed or damaged")  # the GCM tag
    refused(flip(V.HEADER_LEN + 100), "changed or damaged")  # the encrypted PDF
    refused(blob[:-30], "changed or damaged")  # cut short
    refused(blob[:100], "damaged")  # too short to be a vault
    refused(blob[:19] + b"\x02" + blob[20:], "newer version")
    refused(blob[:20] + b"\x07" + blob[21:], "damaged")  # unknown key derivation
    refused(flip(30), "isn't right")  # a changed salt makes a different key, like a wrong passphrase
    huge = blob[:25] + (3 * 1024 * 1024).to_bytes(4, "big") + blob[29:]  # asks for 3 GiB of memory
    refused(huge, "damaged")
    expect_error(lambda: P.inspect_file(bad), "damaged")  # caught from the header, before any work

    expect_error(lambda: V.unseal(read(src), PHRASE), "isn't a PQC vault")
    assert V.is_vault(blob) and not V.is_vault(read(src))


def test_passphrase_normalization():
    """An accented passphrase opens the vault however the keyboard composed the accents."""
    sealed = V.seal(b"secret", "café crème", FAST)
    assert V.unseal(sealed, "café crème") == b"secret"


def test_default_settings():
    """Real vaults use Argon2id with 512 MiB, 3 passes and 4 lanes."""
    assert V.DEFAULT_PARAMS == V.KdfParams(time_cost=3, memory_kib=512 * 1024, parallelism=4)
    sealed = V.seal(b"%PDF-1.7 test", PHRASE)
    assert V.read_header(sealed).params == V.DEFAULT_PARAMS
    assert V.unseal(sealed, PHRASE) == b"%PDF-1.7 test"
    expect_error(lambda: V.seal(b"x", ""), "Choose a passphrase")


def test_suggested_passphrases():
    words = passphrase.WORDS
    assert len(words) == len(set(words)) >= 2048
    assert all(re.fullmatch(r"[a-z]{3,8}", w) for w in words)
    assert passphrase.strength_bits() >= 66
    phrases = {passphrase.suggest() for _ in range(20)}
    assert len(phrases) == 20
    known = set(words)
    for phrase in phrases:
        parts = phrase.split("-")
        assert len(parts) == passphrase.DEFAULT_WORDS and all(w in known for w in parts), phrase
        assert P.password_strength(phrase)[0] == "Strong", phrase


def test_format_doc_script_opens_a_vault():
    """The script in docs/vault-format.md opens a real vault, so the documented format stays right."""
    with open(os.path.join(ROOT, "docs", "vault-format.md"), encoding="utf-8") as f:
        script = re.search(r"```python\n(.*?)```", f.read(), re.S).group(1)
    d, src = new_pdf("a.pdf")
    v, out = os.path.join(d, "a.pqcvault"), os.path.join(d, "opened.pdf")
    P.seal_pdf(src, v, PHRASE, params=FAST)
    saved = sys.argv, getpass.getpass
    sys.argv, getpass.getpass = ["open_vault.py", v, out], lambda prompt="": PHRASE
    try:
        exec(compile(script, "docs/vault-format.md", "exec"), {"__name__": "__main__"})
    finally:
        sys.argv, getpass.getpass = saved
    assert sha(out) == sha(src)


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
    print("All vault tests passed.")
