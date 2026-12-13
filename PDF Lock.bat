@echo off
rem Double-click to open PDF Lock, or drag a PDF onto this file to open it with that PDF.
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo PDF Lock needs Python 3. Get it from https://www.python.org/downloads/
  pause
  exit /b 1
)

python -c "import pypdf, cryptography, pymupdf, PIL, tkinterdnd2" >nul 2>nul
if errorlevel 1 (
  echo Installing the libraries PDF Lock needs, one time only...
  python -m pip install --user -r requirements.txt
  if errorlevel 1 (
    pause
    exit /b 1
  )
)

where pythonw >nul 2>nul
if errorlevel 1 (
  start "" python "%~dp0pdf_lock.py" %*
) else (
  start "" pythonw "%~dp0pdf_lock.py" %*
)
