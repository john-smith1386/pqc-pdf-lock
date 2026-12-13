# PDF Lock

A small desktop app that adds or removes a password on a PDF, and lets you sign and fill one in: drop your signature, initials, the date, your name or any text onto the pages. Everything happens on your computer; nothing is uploaded.

![The Sign & fill editor with a signature, date, name, checkmark and initials placed on a contract](docs/editor.png)

## Install and run

Needs Python 3.9 or newer. Built and tested on Windows 11 with Python 3.12. macOS and Linux should work but haven't been tested.

```
git clone https://github.com/john-smith1386/pdf-lock.git
cd pdf-lock
python -m pip install -r requirements.txt
python pdf_lock.py
```

On Windows you can double-click **PDF Lock.bat** instead: it installs the requirements the first time, then opens the app. Dragging a PDF onto **PDF Lock.bat** opens the app with that file already chosen.

To choose a PDF in the app, drag it from your file manager onto the window, or click the file box.

## Add or remove a password

<img src="docs/main-window.png" alt="The main window adding a password to a PDF" width="380" align="right">

**Add password**: choose a PDF, type the new password twice, then click **Lock PDF**. The locked copy is saved next to the original as `name_locked.pdf`. Encryption is AES-256.

**Remove password**: choose a protected PDF, type its current password, then click **Unlock PDF**. The copy is saved as `name_unlocked.pdf`.

The app picks the right tab when you choose a file: protected PDFs open in Remove, others in Add.

- **Changing a password**: choose a protected PDF, switch to Add password, then enter the current password and the new one.
- **Restrictions only**: some PDFs open without a password but block printing or copying. Remove password clears those restrictions.
- **Replace the original file instead**: overwrites the original (after asking) instead of saving a copy. Without it, the app never overwrites a file; it picks `name_locked (2).pdf` and so on.

A forgotten password can't be recovered, by this app or by anyone, so keep it somewhere safe.

<br clear="right">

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

**Remember on this computer** (on by default) keeps your adopted signature and initials in your user profile (`%APPDATA%\PDF Lock` on Windows) so they're ready next time. Untick it in the signature window to have them removed.

This is an electronic signature: your signature stamped onto the page, like signing a printout. It isn't a certificate-based digital signature with an audit trail, which some legal or regulated documents require.

## Tests

```
python tests/test_lock.py
python tests/test_sign.py
```

Both also run under `pytest`. They check password round trips and that signed fields land exactly where they were placed, including on rotated pages and in password-protected PDFs.

## Files

| File | What it is |
| --- | --- |
| `pdf_lock.py` | The main window and the password logic. Start here |
| `pdf_sign.py` | The Sign & fill editor and the code that stamps fields into the PDF |
| `signatures.py` | The type / draw / upload signature window, and remembering your signature |
| `pdf_common.py` | Shared colors, buttons, drag-and-drop and file helpers |
| `PDF Lock.bat` | Windows launcher; installs requirements on first run |
| `requirements.txt` | The Python libraries it uses |

## Built with

| Library | Used for | License |
| --- | --- | --- |
| [pypdf](https://github.com/py-pdf/pypdf) | Adding and removing passwords | BSD-3-Clause |
| [cryptography](https://github.com/pyca/cryptography) | AES-256 encryption for pypdf | Apache-2.0 or BSD-3-Clause |
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | Showing pages and stamping signed fields | AGPL-3.0 or Artifex commercial |
| [Pillow](https://github.com/python-pillow/Pillow) | Making signature pictures | MIT-CMU |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) | Dropping files onto the windows | MIT |

## License

MIT. See [LICENSE](LICENSE).

The libraries above keep their own licenses. PyMuPDF is AGPL-3.0: if you redistribute the app bundled with PyMuPDF, its terms apply to that bundle.
