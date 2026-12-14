# Building the apps

PQC PDF Lock can be handed out as apps that run without Python: one for Windows, and one each for Macs with
Apple Silicon and with Intel processors. They're made with [PyInstaller](https://pyinstaller.org) by the scripts
in [`packaging/`](../packaging). Each build runs the tests, then starts the finished app to check that everything
inside it works.

**You don't have to build the apps yourself.** Whenever a change to the app is pushed to GitHub, GitHub builds all
three on its own Windows PCs and Macs, with the same scripts. You only download the results, so you don't need a
Mac to get the Mac apps. Building on your own computer is for trying a change before you push it.

## Get the apps from GitHub

1. Sign in to GitHub and open
   [Actions › Build apps](https://github.com/john-smith1386/pqc-pdf-lock/actions/workflows/build.yml).
2. Click the newest run with a green tick. A yellow dot means it's still building, which takes a few minutes; a red
   cross means a step failed, and the run's page shows which.
3. Scroll down to **Artifacts** and click the file you want. It downloads as it is, ready to open:
   - `PQC-PDF-Lock-dev-<commit>-Windows-x64.zip`: the Windows app
   - `PQC-PDF-Lock-dev-<commit>-macOS-AppleSilicon.dmg`: the app for Macs with Apple Silicon (M1 or later)
   - `PQC-PDF-Lock-dev-<commit>-macOS-Intel.dmg`: the app for Macs with an Intel processor
   - `selftest-…`: each app's self-test report and a screenshot of its window
4. Download it on the computer it's for (or copy it there), and open it as the README's
   [Download](../README.md#download) section describes.

The apps stay on the run's page for 90 days, and the self-test reports for 14. Downloading them needs a GitHub
sign-in, so to give the apps to other people, [make a release](#make-a-release).

To build again without pushing anything, for example once the downloads have expired: **Actions › Build apps ›
Run workflow**.

## Make a release

A release puts the apps on the repository's
[Releases page](https://github.com/john-smith1386/pqc-pdf-lock/releases), where anyone can download them without
signing in. Go through [Check by hand before a release](#check-by-hand-before-a-release) first.

1. In PowerShell, in the folder with your copy of the repository, tag the newest commit and push the tag:

   ```powershell
   git tag v1.0.0
   git push origin v1.0.0
   ```

2. GitHub builds the apps with version 1.0.0, which takes a few minutes, and makes a **draft** release with the
   three files and `SHA256SUMS.txt`.
3. On GitHub, open **Releases**, open the draft, check it, and click **Publish release**. Nothing is public until
   you do.

## How the GitHub build works

[`.github/workflows/build.yml`](../.github/workflows/build.yml) builds the Windows app on `windows-latest`, the
Apple Silicon app on `macos-15` and the Intel app on `macos-15-intel`, with the same scripts you'd run yourself.
It runs:

- on pushes to `main` that change the app, its tests or the packaging (not ones that only change documents), and on
  pull requests;
- on version tags like `v1.2.0`;
- whenever you like: **Actions › Build apps › Run workflow**.

GitHub plans to retire its Intel Mac machines in 2027. If the Intel job then waits for a machine that never comes,
change `macos-15-intel` in the workflow to a label GitHub still offers (`macos-26-intel` is listed now), or drop
the Intel build.

## Build on your own computer

Each script builds the app for the kind of computer it runs on: the Windows app on a Windows PC, the Mac app on a
Mac. A Windows PC can't make the Mac app, which is what the GitHub build is for.

| | You get | What's in it |
|---|---|---|
| Windows 10 and 11 (64-bit) | `dist\PQC PDF Lock.zip`, about 26 MB | a `PQC PDF Lock` folder with `PQC PDF Lock.exe` and the `_internal` folder it needs |
| macOS 14 or newer | `dist/PQC PDF Lock.dmg` | `PQC PDF Lock.app`, for the kind of Mac it was built on |

**Why a folder on Windows, not one exe.** PyInstaller can also pack everything into a single exe, but that exe
unpacks itself to a temporary folder every time it starts, and antivirus programs scan the unpacked files each
time. On a PC with Bitdefender the single exe took about 24 seconds to open; the folder opens in 1 to 2 seconds.
So the release is the folder, zipped. If you still want one file, build with `-OneFile`.

### On a Windows PC

You need Windows 10 or 11 (64-bit), [Python 3.12](https://www.python.org/downloads/) (64-bit), and an internet
connection the first time. In PowerShell, from the repository folder:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Version 1.0.0
```

It takes about 3 minutes. It:

1. makes a build venv in `packaging\.venv` (the first time) with exactly the libraries listed in
   `packaging\requirements-build.txt`. Your global Python and its packages aren't touched.
2. runs the tests against those libraries.
3. builds `dist\PQC PDF Lock\` with PyInstaller, using `packaging\pqc_pdf_lock.spec`.
4. starts the new app in self-test mode (see [below](#the-self-test)). The build stops if a check fails.
5. zips the folder into `dist\PQC PDF Lock.zip` and prints its SHA-256 checksum.

| Option | What it does |
|---|---|
| `-Version 1.2.0` | The version shown in the exe's Properties. Default `0.0.0`. |
| `-Python C:\path\to\python.exe` | The Python to make the venv with. Default: Python 3.12 from the `py` launcher. |
| `-Fresh` | Delete and remake `packaging\.venv`, for example after changing a library version. |
| `-OneFile` | Build a single `dist\PQC PDF Lock.exe` instead of the folder. It opens much more slowly. |
| `-Source C:\other\checkout` | Build the app files from another folder, for example a clean copy of a commit. |
| `-SkipTests`, `-SkipSelfTest` | Leave out a step. Only for trying things out. |

`build\`, `dist\` and `packaging\.venv\` are ignored by git.

### On a Mac

A Mac builds the app for its own kind of processor: an Apple Silicon Mac makes the Apple Silicon app, an Intel
Mac the Intel one. You need macOS 14 or newer.

1. Install Python 3.12 from [python.org](https://www.python.org/downloads/macos/). Use the python.org installer
   rather than Homebrew's Python: it brings its own Tcl/Tk 8.6, which is what the app is tested with.
2. Get the code: on the repository's GitHub page, click **Code › Download ZIP**, then double-click the ZIP to unzip
   it. (With git: `git clone https://github.com/john-smith1386/pqc-pdf-lock.git`.)
3. Open **Terminal** (in **Applications › Utilities**). Type `cd` and a space, drag the unzipped folder onto the
   Terminal window, and press Return.
4. Start the build. It takes a few minutes, longer the first time:

   ```bash
   bash packaging/build_macos.sh --version 1.0.0
   ```

5. The app is then in that folder, in `dist/PQC PDF Lock.dmg`.

It does the same steps as the Windows script, and also checks the app's signature (PyInstaller signs it "ad hoc",
without a developer certificate), checks which macOS version the bundled libraries need, and packs
`dist/PQC PDF Lock.dmg` with the app and a shortcut to the Applications folder. The options are `--version`,
`--python`, `--fresh`, `--source`, `--skip-tests`, `--skip-selftest` and `--no-dmg`.

The Mac apps need macOS 14 (Sonoma) or newer, because tkinterdnd2's drag-and-drop library for Apple Silicon
(tkdnd 2.10.3) does; both apps use the same setting. `LSMinimumSystemVersion` in each app's Info.plist says so, so
an older Mac shows a clear message instead of crashing. If a library update needs a newer macOS, the build prints a
warning: raise `MACOS_MIN` in `packaging/pqc_pdf_lock.spec`.

The app is also set up to:

- open PDFs and `.pqcvault` files given to it by Finder (Open With, or dropping a file on its Dock icon) when it
  starts;
- appear in Open With for PDFs without becoming the default PDF app, and be the app that opens `.pqcvault` files;
- use the light appearance even in Dark Mode, because the app draws its own light colors.

These Mac settings haven't been tried on a Mac yet: check them with the list in
[Check by hand before a release](#check-by-hand-before-a-release).

## The self-test

The built app contains a small test, [`packaging/selftest_hook.py`](../packaging/selftest_hook.py). It does nothing
unless the `PQC_PDF_LOCK_SELFTEST` environment variable is set to the path of a report file. Then the app starts as
usual, and instead of waiting for you it:

- checks that the window shows, and that the tkdnd library loaded and the window accepts dropped files;
- makes a PDF with ReportLab and checks that ReportLab's data files are there;
- adds a password to the PDF and removes it again;
- locks the PDF in a PQC vault (Argon2id with 512 MiB, through cffi) and opens it again, and checks that a wrong
  passphrase doesn't open it;
- shows a page with PDFium, puts it on screen the way the editor does, and stamps a typed signature and some text;
- lists the fonts it found for text and signatures.

It writes a JSON report (each check, with the error if one failed) and a screenshot of the window, then exits with
0 if every check passed, 1 if one failed, or 3 if it took longer than 5 minutes. The build scripts run it for you;
to run it by hand:

```powershell
$env:PQC_PDF_LOCK_SELFTEST = "$PWD\selftest.json"
Start-Process -Wait "dist\PQC PDF Lock\PQC PDF Lock.exe"
Remove-Item Env:PQC_PDF_LOCK_SELFTEST
```

```bash
PQC_PDF_LOCK_SELFTEST="$PWD/selftest.json" "dist/PQC PDF Lock.app/Contents/MacOS/PQC PDF Lock"
```

It calls the same functions as the tests (`lock_pdf`, `seal_pdf`, `unlock_pdf`, `pdf_sign.save_signed` and so on).
If one of those is renamed, change the self-test too. It saves settings to a temporary folder, never yours.

## Check by hand before a release

The self-test covers the libraries inside the app. Before publishing, also click through each app once:

1. Open the app. The drop zone says "Drop a PDF here to lock it", which it only does when drag and drop works.
2. Drag a PDF from File Explorer or Finder onto the window.
3. **Lock** › Standard password: lock it, then open the copy in a PDF reader. It asks for the password.
4. **Unlock**: unlock that copy.
5. **Lock** › PQC vault: lock the PDF in a vault. Open the `.pqcvault` in the app and use **Open vault**.
6. **Sign & fill**: open the editor, place a signature and the date, save the signed copy.
7. On a Mac, also: right-click a PDF › Open With › PQC PDF Lock, and double-click a `.pqcvault`.

## Library versions

`packaging/requirements-build.txt` lists an exact version of every package that goes into the apps, so the same
build gives the same app. Some are held back on purpose:

- **pypdf 6.x.** `tests/test_lock.py` reads pypdf's private `Encryption.V`, which pypdf 7 removed. The app itself
  works with pypdf 7. Changing that test would let the apps move to pypdf 7.
- **Pillow below 13**, as on the developer's PC, and so **ReportLab 5.1.0**: later versions need Pillow 13.
- **Intel Macs**: cryptography 49 and later, and argon2-cffi-bindings 26 and later, don't publish builds for Intel
  Macs, so the Intel app uses cryptography 48.0.1 and argon2-cffi-bindings 25.1.0. Everything else uses the newest.

To change a version: edit the file, build with `-Fresh` (`--fresh` on a Mac), and let GitHub Actions build the Mac
apps. The tests and the self-test have to pass.

## The app icon

[`packaging/make_icons.py`](../packaging/make_icons.py) draws the icon: the app's lock in white on an indigo tile.
It writes `pqc-pdf-lock.ico` (16 to 256 px, for Windows), `pqc-pdf-lock.icns` (for macOS, following Apple's icon
grid), `pqc-pdf-lock.png` (1024 px, for the website or the GitHub page) and `pqc-pdf-lock-256.png` into
`packaging/icons/`. Each size is drawn separately, so the small ones stay sharp. The files are committed, so builds
don't run the script. After changing the colors or shapes at the top of it:

```powershell
python packaging\make_icons.py --preview
```

`--preview` also writes `packaging/icons/preview.png` with every Windows size side by side.

## Signing

A code signature is a seal on an app that says who published it and that nobody has changed it since. Windows and
macOS look for one when someone opens an app downloaded from the internet. These apps aren't signed yet, which is
why both warn people the first time they open them; the README's [Download](../README.md#download) section shows
how to open them anyway. Signing is optional: it changes nothing else about the apps, and it costs money every
year.

**Who can do it.** The signature names its owner, and that's the publisher people see, so it should be Novarima
LLC. Apple and the companies that issue certificates check that whoever applies really represents the company, so
only Novarima LLC's owner can get them. (Signing under your own name, as an individual, is also possible.) Once the
owner has them and has added them to the repository's secrets on GitHub, the build can be changed to sign every app
automatically. None of this is set up yet.

### macOS: an Apple Developer ID, and notarization

What the owner does:

1. Join the [Apple Developer Program](https://developer.apple.com/programs/enroll/) as an organization (US$99 a
   year). Apple asks for the company's D-U-N-S number, a free company ID from Dun & Bradstreet that can take
   several business days to get. Joining as an individual is quicker, but shows your own name instead of the
   company's.
2. In the developer account, create a **Developer ID Application** certificate (the kind for apps handed out
   outside the Mac App Store), and an App Store Connect API key for notarization.
3. Add the certificate, its password and the API key to the repository's secrets on GitHub
   (**Settings › Secrets and variables › Actions**).

What then changes in the build:

1. `codesign_identity` in `packaging/pqc_pdf_lock.spec` is set to the certificate's name. PyInstaller then signs
   every file with the hardened runtime that notarization requires. If the signed app fails to start, it also needs
   an entitlements file (`entitlements_file`).
2. Each signed `.dmg` is sent to Apple to be checked ("notarized"), and Apple's approval is attached to it:
   `xcrun notarytool submit "PQC PDF Lock.dmg" --key <key file> --key-id <id> --issuer <issuer> --wait`, then
   `xcrun stapler staple "PQC PDF Lock.dmg"`.
3. The macOS jobs in the workflow load the certificate into a temporary keychain before building.

### Windows: a code-signing certificate

What the owner does:

1. Either buy a code-signing certificate in Novarima LLC's name from a certificate authority (DigiCert, Sectigo,
   SSL.com and others; a few hundred dollars a year), or use Microsoft's own
   [Artifact Signing](https://azure.microsoft.com/pricing/details/artifact-signing/) (formerly Trusted Signing;
   about US$10 a month; check whether Novarima qualifies). Either way, the company's details are checked first. A
   bought certificate's private key has to be kept on a hardware token or in a cloud signing service, and only the
   cloud kind works for signing on GitHub.
2. Add what the GitHub build needs to reach the signing service to the repository's secrets, as the service
   describes.

What then changes in the build: after the self-test and before zipping, `PQC PDF Lock.exe` (and ideally the `.dll`
and `.pyd` files in `_internal`) is signed, with `signtool sign /fd SHA256 /tr <timestamp server> /td SHA256 …` or
the signing service's own GitHub action.

Windows then shows Novarima LLC as the publisher. SmartScreen also weighs how many people have downloaded the app,
so a new certificate can still see warnings for a while. Smart App Control (on some new Windows 11 PCs) blocks
unsigned apps completely; signed ones can run.

## Files

| File | What it is |
|---|---|
| `packaging/build_windows.ps1` | Builds, tests and zips the Windows app. |
| `packaging/build_macos.sh` | Builds, tests and packs the Mac app. |
| `packaging/pqc_pdf_lock.spec` | PyInstaller's recipe for both: what to bundle, icons, version, Info.plist. |
| `packaging/requirements-build.txt` | The exact library versions bundled into the apps. |
| `packaging/selftest_hook.py` | The self-test inside the built app. |
| `packaging/make_icons.py`, `packaging/icons/` | The app icon and the script that draws it. |
| `.github/workflows/build.yml` | Builds all three apps on GitHub, and drafts releases for version tags. |

## When something goes wrong

- **"Running scripts is disabled on this system"**: start the Windows script with
  `powershell -ExecutionPolicy Bypass -File …` as shown above. That allows this one run only.
- **The self-test failed**: `build\selftest-windows.json` (`build/selftest-macos-<arm64 or x86_64>.json` on a Mac)
  has each check's error and traceback, and the `.png` next to it shows the window.
- **Antivirus removes or blocks the built app**: apps made with PyInstaller are sometimes flagged by mistake. Signing
  helps; you can also report the false alarm to the antivirus maker.
- **"The tests failed"**: the app doesn't work with the pinned library versions. Fix the code or the versions first.
