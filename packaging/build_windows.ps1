<#
.SYNOPSIS
Builds "PQC PDF Lock.exe", which runs on Windows without Python, checks that it works, and zips it.

.DESCRIPTION
1. Makes a build venv in packaging\.venv (the first time) and installs the exact libraries listed in
   packaging\requirements-build.txt. The global Python and its packages are left alone.
2. Runs the tests against those libraries.
3. Freezes the app with PyInstaller (packaging\pqc_pdf_lock.spec) into the folder dist\PQC PDF Lock\,
   which holds PQC PDF Lock.exe and the _internal folder it needs.
4. Starts the new exe in self-test mode. It locks and unlocks a PDF, locks and opens a PQC vault,
   loads tkdnd (drag and drop), PDFium and the rest, then reports back. The build fails if a check fails.
5. Zips the folder into dist\PQC PDF Lock.zip, the file to hand out.

Run it from any folder. See docs\building.md.

.PARAMETER Version
Version shown in the exe's Properties, like 1.2.0. Default 0.0.0.

.PARAMETER Python
The Python to make the venv with. Default: Python 3.12 from the py launcher, else "python" on PATH.

.PARAMETER Source
Folder with the app's .py files and tests. Default: this repository.

.PARAMETER OneFile
Build one self-contained dist\PQC PDF Lock.exe instead of the folder. It unpacks itself to a temp folder
at every start, so it opens much more slowly, especially when antivirus scans the unpacked files.

.PARAMETER Fresh
Delete and remake packaging\.venv first.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1

.EXAMPLE
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Version 1.0.0 -Fresh
#>
[CmdletBinding()]
param(
    [string]$Version = "0.0.0",
    [string]$Python = "",
    [string]$Source = "",
    [switch]$OneFile,
    [switch]$Fresh,
    [switch]$SkipTests,
    [switch]$SkipSelfTest
)

$ErrorActionPreference = "Stop"
$AppName = "PQC PDF Lock"
$Packaging = $PSScriptRoot
$Root = Split-Path -Parent $Packaging
$Venv = Join-Path $Packaging ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$Dist = Join-Path $Root "dist"
$Work = Join-Path $Root "build"

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "== $Text" -ForegroundColor Cyan
}

# Runs a program and stops the build if it fails. PowerShell's own error handling is paused meanwhile,
# because Windows PowerShell treats anything a program prints on stderr (pip and PyInstaller do) as an error.
function Invoke-Checked([string]$What, [scriptblock]$Command) {
    $saved = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Command
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $saved
    }
    if ($code -ne 0) {
        throw "$What failed (exit code $code)."
    }
}

function Find-Python {
    if ($Python) {
        return $Python
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $saved = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $found = & py -3.12 -c "import sys; print(sys.executable)" 2>$null
        $code = $LASTEXITCODE
        $ErrorActionPreference = $saved
        if ($code -eq 0 -and $found) {
            return ([string]$found).Trim()
        }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    throw "Python 3.12 wasn't found. Install it from python.org, or pass -Python C:\path\to\python.exe"
}

if ($Version -notmatch '^\d+(\.\d+){0,3}([-+.][0-9A-Za-z.-]+)?$') {
    throw "Version should look like 1.2.0 (got '$Version')."
}
if ($Source) {
    $Src = (Resolve-Path $Source).Path
} else {
    $Src = $Root
}
if (-not (Test-Path (Join-Path $Src "pqc_pdf_lock.py"))) {
    throw "No pqc_pdf_lock.py in $Src."
}

# 1. Build venv with the pinned libraries
if ($Fresh -and (Test-Path $Venv)) {
    Write-Step "Removing the old build venv"
    Remove-Item -Recurse -Force $Venv
}
if (-not (Test-Path $VenvPython)) {
    $BasePython = Find-Python
    Write-Step "Making the build venv in packaging\.venv with $BasePython"
    Invoke-Checked "Making the venv" { & $BasePython -m venv $Venv }
}
$venvInfo = & $VenvPython -c "import sys, struct; print('%d.%d.%d %d' % (sys.version_info[:3] + (struct.calcsize('P') * 8,)))"
$pyVersion, $bits = ([string]$venvInfo).Trim().Split(" ")
Write-Host "  Build venv: Python $pyVersion, $bits-bit"
if (-not $pyVersion.StartsWith("3.12.") -or $bits -ne "64") {
    Write-Warning "The pinned libraries are tested with 64-bit Python 3.12. To use it, run again with -Fresh -Python <path to python 3.12>."
}
Write-Step "Installing the pinned libraries (packaging\requirements-build.txt)"
Invoke-Checked "Updating pip" {
    & $VenvPython -m pip install --disable-pip-version-check --quiet --upgrade pip
}
Invoke-Checked "Installing the libraries" {
    & $VenvPython -m pip install --disable-pip-version-check --quiet --require-virtualenv -r (Join-Path $Packaging "requirements-build.txt")
}

# 2. Tests, against the same libraries that get bundled
if (-not $SkipTests) {
    Write-Step "Running the tests"
    Push-Location $Src
    try {
        Invoke-Checked "The tests" { & $VenvPython -m pytest tests -q -p no:cacheprovider }
    } finally {
        Pop-Location
    }
}

# 3. Freeze
Write-Step "Building with PyInstaller (version $Version, from $Src)"
$Folder = Join-Path $Dist $AppName
$Zip = Join-Path $Dist "$AppName.zip"
foreach ($old in @($Folder, "$Folder.exe", $Zip)) {  # what an earlier build left, of either kind
    if (Test-Path $old) { Remove-Item -Recurse -Force $old }
}
$env:PQC_VERSION = $Version
$env:PQC_SOURCE_DIR = $Src
if ($OneFile) { $env:PQC_ONE_FILE = "1" } else { $env:PQC_ONE_FILE = "" }
try {
    Invoke-Checked "PyInstaller" {
        & $VenvPython -m PyInstaller (Join-Path $Packaging "pqc_pdf_lock.spec") --noconfirm --clean --log-level WARN --distpath $Dist --workpath (Join-Path $Work "pyinstaller")
    }
} finally {
    Remove-Item Env:PQC_SOURCE_DIR, Env:PQC_ONE_FILE -ErrorAction SilentlyContinue
}
if ($OneFile) {
    $Exe = "$Folder.exe"
} else {
    $Exe = Join-Path $Folder "$AppName.exe"
}
if (-not (Test-Path $Exe)) {
    throw "PyInstaller finished, but $Exe isn't there."
}

# 4. Self-test: the built exe checks its own parts and reports back (see packaging\selftest_hook.py)
if (-not $SkipSelfTest) {
    Write-Step "Self-test of the built app"
    $Report = Join-Path $Work "selftest-windows.json"
    Remove-Item $Report, ([IO.Path]::ChangeExtension($Report, ".png")) -ErrorAction SilentlyContinue
    $env:PQC_PDF_LOCK_SELFTEST = $Report
    try {
        $proc = Start-Process -FilePath $Exe -PassThru
        $null = $proc.Handle  # so ExitCode is still readable after it exits
        if (-not $proc.WaitForExit(420000)) {
            $proc.Kill()
            throw "The self-test didn't finish within 7 minutes."
        }
        $exitCode = $proc.ExitCode
    } finally {
        Remove-Item Env:PQC_PDF_LOCK_SELFTEST -ErrorAction SilentlyContinue
    }
    if (-not (Test-Path $Report)) {
        throw "The self-test wrote no report (exit code $exitCode)."
    }
    $result = Get-Content $Report -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($c in $result.checks) {
        if ($c.ok) {
            Write-Host ("  PASS  {0}: {1}" -f $c.name, $c.detail) -ForegroundColor Green
        } else {
            Write-Host ("  FAIL  {0}: {1}" -f $c.name, $c.detail) -ForegroundColor Red
            if ($c.traceback) { Write-Host $c.traceback }
        }
    }
    if ($result.info.screenshot) {
        Write-Host ("  Screenshot: {0}" -f $result.info.screenshot)
    }
    if (-not $result.ok) {
        $reason = $result.error
        if (-not $reason) { $reason = "see the FAIL lines above" }
        throw "The built app's self-test failed (exit code $exitCode): $reason. Report: $Report"
    }
    Write-Host ("  All {0} checks passed in {1} s." -f @($result.checks).Count, $result.seconds)
}

# 5. The file to hand out: the folder, zipped (Python's zipfile, so paths use / for every unzip tool)
if ($OneFile) {
    $Output = $Exe
} else {
    Write-Step "Zipping the app folder"
    Invoke-Checked "Zipping" {
        & $VenvPython -c "import shutil, sys; shutil.make_archive(sys.argv[1], 'zip', root_dir=sys.argv[2], base_dir=sys.argv[3])" ($Zip -replace '\.zip$', '') $Dist $AppName
    }
    $Output = $Zip
}

$hash = (Get-FileHash -Algorithm SHA256 $Output).Hash.ToLower()
$sizeMB = [math]::Round((Get-Item $Output).Length / 1MB, 1)
Write-Step "Done"
Write-Host "  $Output"
Write-Host "  $sizeMB MB, SHA-256 $hash"
