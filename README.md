# PQC PDF Lock

A desktop app that protects PDFs with encryption that quantum computers aren't known to break. Everything happens on your computer; nothing is uploaded.

- **Add or remove a password** on a PDF. It uses AES-256, and the file still opens in any PDF reader.
- **Lock a PDF in a PQC vault**, far harder to crack than a standard PDF password: every guess at the passphrase takes 512 MB of memory. See [how a vault works](#how-a-vault-works).
- **Sign & fill**: drop your signature, initials, the date, your name or any text onto the pages.
- **Suggest a strong passphrase**: six random words, made on your computer.

![The Sign & fill editor with a signature, date, name, checkmark and initials placed on a contract](docs/editor.png)

By [Novarima LLC](https://novarima.com). Free for personal and non-commercial use; [commercial use needs a license](COMMERCIAL-LICENSE.md).

## Install and run

Needs Python 3.9 or newer. Built and tested on Windows 11 with Python 3.12. macOS and Linux should work but haven't been tested.

```
git clone https://github.com/john-smith1386/pqc-pdf-lock.git
cd pqc-pdf-lock
python -m pip install -r requirements.txt
python pqc_pdf_lock.py
```

On Windows you can double-click **PQC PDF Lock.bat** instead: it installs the requirements the first time, then opens the app. Dragging a PDF onto **PQC PDF Lock.bat** opens the app with that file already chosen.

To choose a PDF in the app, drag it from your file manager onto the window, or click the file box.

## Why "PQC"

PQC stands for post-quantum cryptography: encryption that stays safe once large quantum computers exist.

- Quantum computers threaten public-key encryption, such as RSA and elliptic curves. PQC PDF Lock doesn't use any. Locked PDFs use AES-256 with a key made from your password.
- Against AES-256, the best known quantum attack only lowers its strength to about 128 bits, which is still far out of reach. NIST defines its highest post-quantum security level as "at least as hard to break as AES-256".
- It doesn't rely on lattice-based schemes such as ML-KEM, so research on those doesn't affect it.
- What remains is the password. A short or common password can be guessed by ordinary computers today, quantum or not. Use a long passphrase, such as six random words (**Suggest a strong passphrase** makes one). For the files that matter most, use a [PQC vault](#pqc-vault), which makes every guess slow and memory-hungry.

## Add or remove a password

<img src="docs/main-window.png" alt="The main window adding a password to a PDF" width="380" align="right">

**Add password**: choose a PDF, keep **Standard password** selected, type the new password twice, then click **Lock PDF**. The locked copy is saved next to the original as `name_locked.pdf`. Encryption is AES-256, and the file still opens in any PDF reader once the password is entered. **Suggest a strong passphrase** fills in six random words for you.

**Remove password**: choose a protected PDF, type its current password, then click **Unlock PDF**. The copy is saved as `name_unlocked.pdf`.

The app picks the right tab when you choose a file: protected PDFs open in Remove, others in Add.

- **Changing a password**: choose a protected PDF, switch to Add password, then enter the current password and the new one.
- **Restrictions only**: some PDFs open without a password but block printing or copying. Remove password clears those restrictions.
- **Replace the original file instead**: overwrites the original (after asking) instead of saving a copy. Without it, the app never overwrites a file; it picks `name_locked (2).pdf` and so on.

A forgotten password can't be recovered, by this app or by anyone, so keep it somewhere safe.

<br clear="right">

## PQC vault

<img src="docs/vault.png" alt="The Add password tab with PQC vault selected and a suggested six-word passphrase" width="380" align="right">

A PQC vault is the strongest lock in the app. Choose **PQC vault** under **Lock type** on the Add password tab.

A standard PDF password becomes the encryption key through a quick calculation, so anyone with a copy of the file can test guesses very fast on graphics cards, and a weak password falls quickly. A vault turns your passphrase into the key with **Argon2id**, which needs 512 MB of memory for every single guess. On a normal PC that's close to a second per guess, and graphics cards and custom cracking chips lose most of their advantage. The PDF is then encrypted with **AES-256-GCM**, which also detects any change to the file.

| | Standard password | PQC vault |
| --- | --- | --- |
| Opens in | Any PDF reader | PQC PDF Lock only |
| Encryption | AES-256 | AES-256-GCM |
| Each guess at the password needs | A quick calculation | 512 MB of memory (Argon2id) |
| Spots changes to the file | No | Yes |
| Saved as | `name_locked.pdf` | `name.pqcvault` |

- **Opening a vault**: choose the `.pqcvault` file (it opens in Remove password), type its passphrase, then click **Open vault**. The PDF inside is saved as `name_unlocked.pdf`, exactly as it was before it was locked.
- **Changing the passphrase**: choose the vault, switch to Add password, then type the current passphrase and the new one.
- **Signing**: open the vault first, sign the PDF it saves, then lock the signed copy in a new vault.
- **Suggest a strong passphrase** fills in six random words, such as `maple-orbit-velvet-canoe-brisk-lantern`: about 67 bits of randomness. Write them down or keep them in your password manager.

A vault opens only in this app. Use one for files you keep, such as tax returns, ID scans and contracts, or for sending to someone who also has PQC PDF Lock. For a file you send to anyone else, use a standard password. The format is public: [docs/vault-format.md](docs/vault-format.md) describes every byte and has a short Python script that opens a vault without this app.

<br clear="right">

### How a vault works

```mermaid
flowchart LR
    P["Your passphrase"] --> A["Argon2id<br/>512 MB of memory, 3 passes,<br/>random salt"]
    A --> E["Encryption key<br/>256 bits"]
    A --> C["Check key"]
    D["Your PDF"] --> G["AES-256-GCM<br/>encrypts it and adds a tag"]
    E --> G
    C --> H["Check value"]
    G --> V[".pqcvault file"]
    H --> V
```

1. **Your passphrase becomes a key.** Argon2id mixes it with a random salt, working through 512 MB of memory three times. Out come 64 bytes: a 256-bit encryption key and a check key.
2. **The PDF is encrypted.** AES-256-GCM locks the PDF with the encryption key and adds a tag, a fingerprint of the result that shows whether anything in the file changes later.
3. **The vault is saved.** The `.pqcvault` file holds a short header (the Argon2id settings, a random salt and nonce, and a check value made with the check key), then the encrypted PDF and its tag. Nothing in it reveals the passphrase or what's in the PDF.
4. **Opening repeats the work.** Your passphrase goes through Argon2id again to rebuild the same keys. If the check value doesn't match, the passphrase is wrong. If the tag doesn't match, the file was damaged or changed, and the app won't open it.

Every vault gets its own random salt, so no two vaults share a key, even with the same passphrase.

### How strong is a vault?

Someone who steals a vault can only guess passphrases, and every guess means running Argon2id with its 512 MB of memory. A suggested six-word passphrase is one of about 200 billion billion possibilities. Even an attacker making a million guesses a second, which would take thousands of top graphics cards, would need more than 6 million years to try them all.

Quantum computers don't get around this. AES-256 keeps about 128 bits of strength against the best known quantum attack. For guessing passphrases, the best known quantum method (Grover's algorithm) needs roughly the square root of the number of guesses, but every step still has to run Argon2id, with its 512 MB of memory, inside the quantum computer. That's far beyond any machine that exists or is planned.

The passphrase is still the weak point. A vault makes each guess expensive, but it can't make `password123` safe.

### Good to know

- **The PDF you get from a vault has no password.** Delete it once you're done, and keep only the vault.
- **Nobody can recover a forgotten passphrase**: not this app, not Novarima, not anyone. Write it down or keep it in a password manager.
- **Keep a backup.** If even one byte of a vault is damaged, the app refuses to open it rather than hand you a corrupted PDF.
- **What a vault doesn't hide**: its file name, its size (the PDF's size plus 106 bytes), and when it was saved.
- **What no lock can stop**: malware or a keylogger on the computer where you type the passphrase.

## Sign & fill

Switch to the **Sign & fill** tab and drop a PDF on the window. The signing editor opens with the pages on the right and the fields on the left. If the PDF has a password, type it first and click **Open the signing editor**.

| Field | What it places |
| --- | --- |
| Signature | Your signature |
| Initials | Your initials |
| Date signed | Today's date (choose the format from the field's **Format** button) |
| Name | Your name |
| Text | Anything you type |
| Checkmark | A ✓ |
| Picture | Any image, such as a stamp or logo (you can also drop an image file onto a page) |

**Placing fields**: drag a field from the left onto the page. You can also click a field, then click where it goes.

<img src="docs/signature-window.png" alt="The Adopt your signature window with six handwriting styles" width="420" align="right">

**Your signature**: the first time you place a Signature field, a window opens where you can:

- **Type**: enter your name and pick one of six handwriting styles.
- **Draw**: sign with your mouse, pen or finger.
- **Upload**: use a photo or scan of your signature. A white or grey paper background is made transparent.

You can choose black or blue ink. After that, every Signature field uses it straight away. Initials work the same way. If you typed your signature, matching initials are made for you. To use a different signature or initials, choose **Change** on the left.

<br clear="right">

**Adjusting fields**: click a field to select it.

- Drag it to move it, even onto another page.
- Drag its corner handle to resize it.
- Use its toolbar to edit, resize the text, change the date format, copy your initials onto **Every page**, or delete it.
- Double-click a field to edit it.
- Arrow keys nudge the selected field (Shift for bigger steps). Delete removes it. Ctrl+Z undoes. Ctrl+mouse wheel zooms.

**Saving**: click **Save signed copy**. The original PDF is never changed. The copy (`name_signed.pdf`) has the fields stamped into its pages. If the original had a password, the signed copy keeps the same password. If it didn't, the message after saving offers **Add a password…**, which takes the signed copy straight to the Add password tab.

**Remember on this computer** (on by default) keeps your adopted signature and initials in your user profile (`%APPDATA%\PQC PDF Lock` on Windows) so they're ready next time. Untick it in the signature window to have them removed.

This is an electronic signature: your signature stamped onto the page, like signing a printout. It isn't a certificate-based digital signature with an audit trail, which some legal or regulated documents require.

## Tests

```
python tests/test_lock.py
python tests/test_vault.py
python tests/test_sign.py
```

All three also run under `pytest`. They check password and vault round trips, that wrong passphrases and damaged vaults are caught, that the script in the vault format document really opens a vault, and that signed fields land exactly where they were placed, including on rotated pages and in password-protected PDFs.

## Files

| File | What it is |
| --- | --- |
| `pqc_pdf_lock.py` | The main window and the password logic. Start here |
| `vault.py` | PQC vaults: Argon2id and AES-256-GCM |
| `passphrase.py` | The word list and the passphrase suggester |
| `pdf_sign.py` | The Sign & fill editor and the code that stamps fields into the PDF |
| `signatures.py` | The type / draw / upload signature window, and remembering your signature |
| `pdf_common.py` | Shared colors, buttons, drag-and-drop and file helpers |
| `docs/vault-format.md` | The vault file format, byte by byte |
| `PQC PDF Lock.bat` | Windows launcher; installs requirements on first run |
| `requirements.txt` | The Python libraries it uses |
| `LICENSE`, `COMMERCIAL-LICENSE.md` | The license, and how to get a commercial license |

## Built with

| Library | Used for | License |
| --- | --- | --- |
| [pypdf](https://github.com/py-pdf/pypdf) | Adding and removing passwords, saving signed copies | BSD-3-Clause |
| [cryptography](https://github.com/pyca/cryptography) | AES-256 for pypdf, and AES-256-GCM for vaults | Apache-2.0 or BSD-3-Clause |
| [argon2-cffi](https://github.com/hynek/argon2-cffi) | Argon2id for vaults | MIT |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | Showing the pages (PDFium) | Apache-2.0 or BSD-3-Clause |
| [ReportLab](https://www.reportlab.com/opensource/) | Drawing the signed fields | BSD |
| [Pillow](https://github.com/python-pillow/Pillow) | Making signature pictures | MIT-CMU |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) | Dropping files onto the windows | MIT |

## License

Copyright (c) 2026 Novarima LLC.

Free for personal and non-commercial use under the [PolyForm Noncommercial License 1.0.0](LICENSE). Commercial use needs a separate license from Novarima LLC, which may involve a fee or royalty: visit [novarima.com](https://novarima.com) or email [info@novarima.com](mailto:info@novarima.com). See [COMMERCIAL-LICENSE.md](COMMERCIAL-LICENSE.md).
