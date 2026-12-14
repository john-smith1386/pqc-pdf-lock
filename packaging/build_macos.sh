#!/usr/bin/env bash
# Builds "PQC PDF Lock.app" for the kind of Mac this runs on (Apple Silicon or Intel), checks that it works,
# and packs it into dist/PQC PDF Lock.dmg. macOS only; the GitHub workflow runs it for both kinds of Mac.
#
#   packaging/build_macos.sh [--version 1.2.0] [--python /path/to/python3.12] [--source DIR]
#                            [--fresh] [--skip-tests] [--skip-selftest] [--no-dmg]
#
# Steps: a build venv in packaging/.venv with the exact libraries from packaging/requirements-build.txt,
# the tests, PyInstaller (packaging/pqc_pdf_lock.spec), the built app's self-test, a signature check, the .dmg.
# See docs/building.md.
set -euo pipefail

APP_NAME="PQC PDF Lock"
VERSION="0.0.0"
PYTHON=""
SOURCE=""
FRESH=0
SKIP_TESTS=0
SKIP_SELFTEST=0
MAKE_DMG=1
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --python) PYTHON="$2"; shift 2 ;;
    --source) SOURCE="$2"; shift 2 ;;
    --fresh) FRESH=1; shift ;;
    --skip-tests) SKIP_TESTS=1; shift ;;
    --skip-selftest) SKIP_SELFTEST=1; shift ;;
    --no-dmg) MAKE_DMG=0; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done

if [ "$(uname -s)" != "Darwin" ]; then
  echo "This script builds the Mac app, so it runs on macOS only." >&2
  exit 1
fi

PACKAGING="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(dirname "$PACKAGING")"
SRC="$(cd "${SOURCE:-$ROOT}" && pwd)"
VENV="$PACKAGING/.venv"
PY="$VENV/bin/python"
DIST="$ROOT/dist"
WORK="$ROOT/build"
APP="$DIST/$APP_NAME.app"

step() { printf '\n== %s\n' "$*"; }
warn() {
  if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::warning::$*"; else echo "warning: $*" >&2; fi
}

[ -f "$SRC/pqc_pdf_lock.py" ] || { echo "No pqc_pdf_lock.py in $SRC." >&2; exit 1; }

# 1. Build venv with the pinned libraries
if [ "$FRESH" = 1 ]; then rm -rf "$VENV"; fi
if [ ! -x "$PY" ]; then
  if [ -z "$PYTHON" ]; then
    PYTHON="$(command -v python3.12 || command -v python3 || true)"
  fi
  [ -n "$PYTHON" ] || { echo "Python 3.12 wasn't found. Get it from python.org, or pass --python." >&2; exit 1; }
  step "Making the build venv in packaging/.venv with $PYTHON"
  "$PYTHON" -m venv "$VENV"
fi
read -r PYVER ARCH < <("$PY" -c "import platform, sys; print('%d.%d.%d' % sys.version_info[:3], platform.machine())")
echo "  Build venv: Python $PYVER on $ARCH (bash $BASH_VERSION)"
case "$PYVER" in 3.12.*) ;; *) warn "the pinned libraries are tested with Python 3.12, not $PYVER" ;; esac

step "Installing the pinned libraries (packaging/requirements-build.txt)"
"$PY" -m pip install --disable-pip-version-check --quiet --upgrade pip
"$PY" -m pip install --disable-pip-version-check --quiet --require-virtualenv -r "$PACKAGING/requirements-build.txt"

# 2. Tests, against the same libraries that get bundled
if [ "$SKIP_TESTS" = 0 ]; then
  step "Running the tests"
  (cd "$SRC" && "$PY" -m pytest tests -q -p no:cacheprovider)
fi

# 3. Freeze
step "Building with PyInstaller (version $VERSION, $ARCH, from $SRC)"
PQC_VERSION="$VERSION" PQC_SOURCE_DIR="$SRC" "$PY" -m PyInstaller "$PACKAGING/pqc_pdf_lock.spec" \
  --noconfirm --clean --log-level WARN --distpath "$DIST" --workpath "$WORK/pyinstaller"
[ -d "$APP" ] || { echo "PyInstaller finished, but $APP isn't there." >&2; exit 1; }

step "Checking the app's signature"
# PyInstaller signs the app ad hoc. A broken signature makes macOS call the app "damaged".
codesign --verify --deep --strict --verbose=2 "$APP"

step "Checking which macOS the bundled code needs"
# The check goes into a file first: macOS's own bash (3.2) fails on a here-document inside <( ).
MIN_MACOS_PY="$WORK/min_macos.py"
mkdir -p "$WORK"
cat > "$MIN_MACOS_PY" <<'EOF'
import os
import sys

from macholib import mach_o
from macholib.MachO import MachO

MAGICS = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}
app, worst, where = sys.argv[1], (0, 0), "-"
for folder, _dirs, files in os.walk(app):
    for name in files:
        path = os.path.join(folder, name)
        if os.path.islink(path):
            continue
        with open(path, "rb") as f:
            if f.read(4) not in MAGICS:
                continue
        try:
            headers = MachO(path).headers
        except Exception:
            continue
        for header in headers:
            for cmd, data, _ in header.commands:
                if cmd.cmd == mach_o.LC_BUILD_VERSION:
                    v = data.minos
                elif cmd.cmd == mach_o.LC_VERSION_MIN_MACOSX:
                    v = data.version
                else:
                    continue
                version = (v >> 16, (v >> 8) & 0xFF)
                if version > worst:
                    worst, where = version, os.path.relpath(path, app).replace(" ", "_")
print("%d.%d %s" % (worst + (where,)))
EOF
read -r NEEDED NEEDED_BY < <("$PY" "$MIN_MACOS_PY" "$APP")
DECLARED="$(/usr/libexec/PlistBuddy -c "Print :LSMinimumSystemVersion" "$APP/Contents/Info.plist")"
echo "  Needs macOS $NEEDED (highest: $NEEDED_BY); Info.plist says $DECLARED"
if [ "$(printf '%s\n%s\n' "$NEEDED" "$DECLARED" | sort -t. -k1,1n -k2,2n | tail -1)" != "$DECLARED" ]; then
  warn "a bundled file needs macOS $NEEDED but LSMinimumSystemVersion is $DECLARED; raise MACOS_MIN in packaging/pqc_pdf_lock.spec"
fi

# 4. Self-test: the built app checks its own parts and reports back (see packaging/selftest_hook.py)
if [ "$SKIP_SELFTEST" = 0 ]; then
  step "Self-test of the built app"
  REPORT="$WORK/selftest-macos-$ARCH.json"
  rm -f "$REPORT" "${REPORT%.json}.png"
  set +e
  PQC_PDF_LOCK_SELFTEST="$REPORT" "$APP/Contents/MacOS/$APP_NAME"
  code=$?
  set -e
  [ -f "$REPORT" ] || { echo "The self-test wrote no report (exit code $code)." >&2; exit 1; }
  "$PY" - "$REPORT" <<'EOF'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    report = json.load(f)
for c in report["checks"]:
    print(("  PASS  " if c["ok"] else "  FAIL  ") + "%s: %s" % (c["name"], c["detail"]))
    if not c["ok"] and c.get("traceback"):
        print(c["traceback"])
if report["info"].get("screenshot"):
    print("  Screenshot: %s" % report["info"]["screenshot"])
if not report["ok"]:
    sys.exit("The built app's self-test failed (exit code %s): %s"
             % (report.get("exit_code"), report.get("error") or "see the FAIL lines above"))
print("  All %d checks passed in %s s." % (len(report["checks"]), report["seconds"]))
EOF
fi

# 5. Disk image: the app plus a link to Applications to drag it onto
if [ "$MAKE_DMG" = 1 ]; then
  step "Packing the disk image"
  DMG="$DIST/$APP_NAME.dmg"
  STAGE="$WORK/dmg"
  rm -rf "$STAGE" "$DMG"
  mkdir -p "$STAGE"
  ditto "$APP" "$STAGE/$APP_NAME.app"  # ditto keeps the symlinks and signature intact
  ln -s /Applications "$STAGE/Applications"
  attempt=1
  # hdiutil sometimes fails with "Resource busy" on CI machines; trying again works.
  until hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG"; do
    if [ "$attempt" -ge 5 ]; then
      echo "hdiutil failed $attempt times." >&2
      exit 1
    fi
    echo "hdiutil failed (attempt $attempt); trying again in 15 s."
    attempt=$((attempt + 1))
    sleep 15
  done
  rm -rf "$STAGE"
fi

step "Done"
echo "  $APP ($(du -sh "$APP" | cut -f1))"
if [ "$MAKE_DMG" = 1 ]; then
  echo "  $DMG ($(du -h "$DMG" | cut -f1)), SHA-256 $(shasum -a 256 "$DMG" | cut -d' ' -f1)"
fi
