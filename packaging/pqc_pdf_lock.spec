# PyInstaller build recipe for PQC PDF Lock: "PQC PDF Lock.app" on macOS; on Windows a "PQC PDF Lock" folder
# holding "PQC PDF Lock.exe" and its _internal folder (or, if asked, one self-contained exe).
#
# Use packaging/build_windows.ps1 or packaging/build_macos.sh rather than running this directly: they set up
# the build venv with the pinned libraries, run the tests, build, and run the built app's self-test.
# See docs/building.md.
#
# Settings, from environment variables (the build scripts set them):
#   PQC_VERSION      version for the file properties / Info.plist, e.g. 1.2.0 (default 0.0.0)
#   PQC_SOURCE_DIR   folder with the app's .py files (default: the repository this file is in)
#   PQC_ONE_FILE     "1" makes one self-contained exe on Windows. It unpacks itself to a temp folder at every
#                    launch, and antivirus scans those files each time: on a PC with Bitdefender it took about
#                    24 s to open, against 1-2 s for the folder. So the folder is the default.

import os
import re
import sys

from PyInstaller.utils.hooks import collect_data_files

APP_NAME = "PQC PDF Lock"
COMPANY = "Novarima LLC"
COPYRIGHT = "Copyright (c) 2026 Novarima LLC"
BUNDLE_ID = "com.novarima.pqcpdflock"
VAULT_UTI = "com.novarima.pqcvault"
# The oldest macOS the Mac apps open on. tkinterdnd2's drag-and-drop library for Apple Silicon (tkdnd 2.10.3)
# needs macOS 14 (pypdfium2's Mac wheels need 13). build_macos.sh warns if a bundled library needs a newer macOS.
MACOS_MIN = "14.0"

VERSION = os.environ.get("PQC_VERSION") or "0.0.0"
HERE = os.path.abspath(SPECPATH)  # noqa: F821  (PyInstaller defines SPECPATH)
SRC = os.path.abspath(os.environ.get("PQC_SOURCE_DIR") or os.path.join(HERE, ".."))
ICONS = os.path.join(HERE, "icons")
IS_MAC = sys.platform == "darwin"
ONE_FILE = not IS_MAC and os.environ.get("PQC_ONE_FILE") == "1"

a = Analysis(  # noqa: F821
    [os.path.join(SRC, "pqc_pdf_lock.py")],
    pathex=[SRC],
    # The rest of the native parts come from hooks: PDFium (pypdfium2), Argon2 through cffi (argon2-cffi),
    # cryptography's Rust/OpenSSL module, Pillow, Tcl/Tk, and tkdnd for the current platform (tkinterdnd2's
    # own hook). ReportLab's fonts and other data files aren't collected by any hook, so they're added here.
    # The .ico goes in at the same place as in the repository, so the app can find it next to its own code
    # either way (os.path.dirname(__file__) + "/packaging/icons/") and use it as its window icon on Windows.
    # Files the app itself needs at run time (pictures, fonts) have to be listed here too.
    datas=collect_data_files("reportlab") + [(os.path.join(ICONS, "pqc-pdf-lock.ico"), "packaging/icons")],
    hiddenimports=["pdf_sign", "signatures"],  # the signing editor is imported the first time it opens
    runtime_hooks=[os.path.join(HERE, "selftest_hook.py")],  # does nothing unless PQC_PDF_LOCK_SELFTEST is set
    excludes=[
        "pytest", "_pytest", "pluggy", "iniconfig", "pygments",  # the build venv's test tools
        # Pillow's AVIF codec (8 MB). The app opens PNG, JPEG, GIF, BMP, WebP and TIFF pictures
        # (IMAGE_EXTS in signatures.py); remove these two if it ever takes .avif too.
        "PIL.AvifImagePlugin", "PIL._avif",
    ],
)
pyz = PYZ(a.pure)  # noqa: F821


def windows_version_info(version):
    """The Details tab of the exe's Properties: company, product, version."""
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
    )

    leading = re.match(r"\d+(?:\.\d+)*", version)  # 1.2.0-rc1 -> 1.2.0.0
    parts = [int(n) for n in leading.group().split(".")][:4] if leading else []
    numbers = tuple(parts + [0] * (4 - len(parts)))
    strings = {
        "CompanyName": COMPANY,
        "FileDescription": APP_NAME,
        "FileVersion": version,
        "InternalName": APP_NAME,
        "LegalCopyright": COPYRIGHT,
        "OriginalFilename": f"{APP_NAME}.exe",
        "ProductName": APP_NAME,
        "ProductVersion": version,
    }
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in strings.items()])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )


common = dict(
    name=APP_NAME,
    console=False,  # a window app: no console window behind it
    upx=False,  # UPX-packed files get flagged by antivirus far more often, and start slower
    strip=False,
)

if IS_MAC:
    exe = EXE(  # noqa: F821
        pyz, a.scripts, [], exclude_binaries=True,
        argv_emulation=True,  # a PDF opened with the app (Finder, Dock) arrives in sys.argv like on Windows
        codesign_identity=None,  # ad-hoc signature; Developer ID signing would go here (see docs/building.md)
        entitlements_file=None,
        **common,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False, strip=False)  # noqa: F821
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{APP_NAME}.app",
        icon=os.path.join(ICONS, "pqc-pdf-lock.icns"),
        bundle_identifier=BUNDLE_ID,
        version=VERSION,
        info_plist={
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHumanReadableCopyright": COPYRIGHT,
            "LSMinimumSystemVersion": MACOS_MIN,
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            # The app draws its own light colors; in Dark Mode, Tk would mix in white system text.
            "NSRequiresAquaSystemAppearance": True,
            # Offer the app in "Open With" for PDFs (without taking over as the PDF viewer), and make it
            # the app that opens .pqcvault files.
            "CFBundleDocumentTypes": [
                {"CFBundleTypeName": "PDF document", "CFBundleTypeRole": "Editor",
                 "LSHandlerRank": "Alternate", "LSItemContentTypes": ["com.adobe.pdf"]},
                {"CFBundleTypeName": "PQC vault", "CFBundleTypeRole": "Editor",
                 "LSHandlerRank": "Owner", "LSItemContentTypes": [VAULT_UTI]},
            ],
            "UTExportedTypeDeclarations": [
                {"UTTypeIdentifier": VAULT_UTI, "UTTypeDescription": "PQC PDF Lock vault",
                 "UTTypeConformsTo": ["public.data"],
                 "UTTypeTagSpecification": {"public.filename-extension": ["pqcvault"]}},
            ],
        },
    )
elif ONE_FILE:
    exe = EXE(  # noqa: F821
        pyz, a.scripts, a.binaries, a.datas, [],
        icon=os.path.join(ICONS, "pqc-pdf-lock.ico"),
        version=windows_version_info(VERSION),
        **common,
    )
else:
    exe = EXE(  # noqa: F821
        pyz, a.scripts, [], exclude_binaries=True,
        icon=os.path.join(ICONS, "pqc-pdf-lock.ico"),
        version=windows_version_info(VERSION),
        **common,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False, strip=False)  # noqa: F821
