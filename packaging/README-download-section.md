<!--
Draft for README.md: paste the section below above "## Install and run", once the first release is published.
The file names match what .github/workflows/build.yml attaches to a release (v1.2.0 gives PQC-PDF-Lock-1.2.0-...).
-->

## Download

Ready-to-run apps are on the [Releases page](https://github.com/john-smith1386/pqc-pdf-lock/releases/latest).
They don't need Python.

| Your computer | Download |
|---|---|
| Windows 10 or 11 (64-bit) | `PQC-PDF-Lock-<version>-Windows-x64.zip` |
| Mac with Apple Silicon (M1 or later) | `PQC-PDF-Lock-<version>-macOS-AppleSilicon.dmg` |
| Mac with an Intel processor | `PQC-PDF-Lock-<version>-macOS-Intel.dmg` |

The Mac apps need macOS 13 (Ventura) or newer. To see which Mac you have, choose **Apple menu › About This Mac**:
"Chip: Apple M…" means Apple Silicon, "Processor: … Intel" means Intel.

The apps aren't signed yet: that takes a paid developer certificate from Apple, and one from a certificate
authority for Windows. So the first time you open the app, Windows or macOS warns that it doesn't recognize it.
Here's how to open it anyway.

### Windows

1. Right-click the downloaded `.zip`, choose **Extract All**, then **Extract**.
2. In the new folder, open **PQC PDF Lock** and double-click **PQC PDF Lock.exe**. Keep the exe in that folder: it
   needs the `_internal` folder next to it. For a desktop shortcut, right-click the exe and choose
   **Send to › Desktop (create shortcut)** (on Windows 11, choose **Show more options** first).
3. If a blue box says **Windows protected your PC**, click **More info**, then **Run anyway**. Windows asks only
   the first time.

If Smart App Control is on, Windows blocks apps that aren't signed and doesn't offer **Run anyway**. Until the app
is signed, you can [run it from source](#install-and-run) instead.

### Mac

1. Open the downloaded `.dmg` and drag **PQC PDF Lock** onto **Applications**.
2. Open **PQC PDF Lock** from your Applications folder. macOS says it can't check the app for malware: click
   **Done**, not Move to Trash.
3. Open **System Settings › Privacy & Security**, scroll down to the message about PQC PDF Lock, and click
   **Open Anyway**. Confirm with your password or Touch ID. macOS asks only the first time.

On macOS 13 and 14 you can instead Control-click the app in Applications, choose **Open**, then **Open** again.

### Check your download

`SHA256SUMS.txt` on the release page lists the SHA-256 checksum of each file. To compare yours, run
`Get-FileHash <file>` in PowerShell on Windows, or `shasum -a 256 <file>` in Terminal on a Mac.
