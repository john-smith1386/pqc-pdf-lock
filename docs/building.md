# Building the apps

PQC PDF Lock can be handed out as apps that run without Python: one for Windows, and one each for Macs with
Apple Silicon and with Intel processors. They're built with [PyInstaller](https://pyinstaller.org) by the scripts
in [`packaging/`](../packaging), either on your own computer or by GitHub Actions. Each build runs the tests, then
starts the finished app to check that everything inside it works.

| | You get | What's in it |
|---|---|---|
| Windows 10 and 11 (64-bit) | `dist\PQC PDF Lock.zip`, about 26 MB | a `PQC PDF Lock` folder with `PQC PDF Lock.exe` and the `_internal` folder it needs |
| macOS 14 or newer | `dist/PQC PDF Lock.dmg` | `PQC PDF Lock.app`, for the kind of Mac it was built on |

**Why a folder on Windows, not one exe.** PyInstaller can also pack everything into a single exe, but that exe
unpacks itself to a temporary folder every time it starts, and antivirus programs scan the unpacked files each
time. On a PC with Bitdefender the single exe took about 24 seconds to open; the folder opens in 1 to 2 seconds.
So the release is the folder, zipped. If you still want one file, build with `-OneFile`.

## Build the Windows app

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

## Build the Mac app

A Mac builds the app for its own kind of processor: an Apple Silicon Mac makes the Apple Silicon app, an Intel
Mac the Intel one. (GitHub Actions builds both, see below.) You need macOS 14 or newer and Python 3.12 from
[python.org](https://www.python.org/downloads/macos/). Use the python.org installer rather than Homebrew's Python:
it brings its own Tcl/Tk 8.6, which is what the app is tested with.

```bash
bash packaging/build_macos.sh --version 1.0.0
```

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

## Build all three with GitHub Actions

[`.github/workflows/build.yml`](../.github/workflows/build.yml) builds the Windows app on `windows-latest`, the
Apple Silicon app on `macos-15` and the Intel app on `macos-15-intel`, with the same scripts. It runs:

- on pushes to `main` that change the app, its tests or the packaging, and on pull requests;
- on version tags like `v1.2.0`;
- whenever you like: on GitHub, **Actions › Build apps › Run workflow**.

Each run's page lists its downloads under **Artifacts**: `PQC-PDF-Lock-dev-<commit>-Windows-x64.zip`,
`…-macOS-AppleSilicon.dmg` and `…-macOS-Intel.dmg`, plus each app's self-test report and a screenshot of its window
(kept for 14 days). That's the way to get the Mac apps without a Mac.

**Making a release.** Tag the commit and push the tag:

```powershell
git tag v1.0.0
git push origin v1.0.0
```

The workflow builds the apps with version 1.0.0 and makes a **draft** release with the three files and
`SHA256SUMS.txt`. Nothing is public until you open the draft on the Releases page, check it, and click
**Publish release**.

GitHub plans to retire its Intel Mac machines in 2027. If the Intel job then waits for a machine that never comes,
change `macos-15-intel` in the workflow to a label GitHub still offers (`macos-26-intel` is listed now), or drop
the Intel build.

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

The apps aren't signed yet, which is why Windows and macOS warn people the first time they open them. Signing
needs these, none of which are set up:

**macOS: a Developer ID, and notarization.**

1. Join the Apple Developer Program as Novarima LLC (US$99 a year; an organization needs a D-U-N-S number).
2. Create a **Developer ID Application** certificate.
3. In `packaging/pqc_pdf_lock.spec`, set `codesign_identity` to the certificate's name. PyInstaller then signs every
   file with the hardened runtime that notarization requires. If the signed app fails to start, add an
   entitlements file (`entitlements_file`).
4. Send the signed `.dmg` to Apple to be notarized, and attach the result:
   `xcrun notarytool submit "PQC PDF Lock.dmg" --keychain-profile <profile> --wait`, then
   `xcrun stapler staple "PQC PDF Lock.dmg"`.
5. For GitHub Actions: store the certificate and its password, and an App Store Connect API key for notarization,
   as repository secrets, and import the certificate into a temporary keychain in the macOS job.

**Windows: a code-signing certificate.**

1. Get a code-signing certificate for Novarima LLC from a certificate authority (DigiCert, Sectigo, SSL.com and
   others; a few hundred dollars a year). Its private key has to be kept on a hardware token or in a cloud signing
   service. Microsoft's own [Artifact Signing](https://azure.microsoft.com/pricing/details/artifact-signing/)
   (formerly Trusted Signing) costs about US$10 a month; check whether Novarima qualifies.
2. Sign `PQC PDF Lock.exe` (and ideally the `.dll` and `.pyd` files in `_internal`) with `signtool sign /fd SHA256
   /tr <timestamp server> /td SHA256 …` after the self-test and before zipping.
3. A signature shows Novarima LLC as the publisher. SmartScreen also weighs how many people have downloaded the
   app, so a new certificate can still see warnings for a while. Smart App Control (on some new Windows 11 PCs)
   blocks unsigned apps completely; signed ones can run.

## Files

| File | What it is |
|---|---|
| `packaging/build_windows.ps1` | Builds, tests and zips the Windows app. |
| `packaging/build_macos.sh` | Builds, tests and packs the Mac app. |
| `packaging/pqc_pdf_lock.spec` | PyInstaller's recipe for both: what to bundle, icons, version, Info.plist. |
| `packaging/requirements-build.txt` | The exact library versions bundled into the apps. |
| `packaging/selftest_hook.py` | The self-test inside the built app. |
| `packaging/make_icons.py`, `packaging/icons/` | The app icon and the script that draws it. |
| `packaging/README-download-section.md` | Text for a Download section in the README. |
| `.github/workflows/build.yml` | Builds all three apps on GitHub, and drafts releases for version tags. |

## When something goes wrong

- **"Running scripts is disabled on this system"**: start the Windows script with
  `powershell -ExecutionPolicy Bypass -File …` as shown above. That allows this one run only.
- **The self-test failed**: `build\selftest-windows.json` (`build/selftest-macos-<arm64 or x86_64>.json` on a Mac)
  has each check's error and traceback, and the `.png` next to it shows the window.
- **Antivirus removes or blocks the built app**: apps made with PyInstaller are sometimes flagged by mistake. Signing
  helps; you can also report the false alarm to the antivirus maker.
- **"The tests failed"**: the app doesn't work with the pinned library versions. Fix the code or the versions first.
