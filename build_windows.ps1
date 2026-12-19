# Build LUX.exe and (if Inno Setup is installed) the LUX installer.
# PyInstaller cannot cross-compile: run this ON Windows.
#   powershell -ExecutionPolicy Bypass -File build_windows.ps1
$ErrorActionPreference = "Stop"

Write-Host "== Building LUX ==" -ForegroundColor Cyan

if (-not (Test-Path ".venv")) {
    python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-voice.txt pyinstaller
& .\.venv\Scripts\python.exe scripts\make_icon.py

& .\.venv\Scripts\python.exe -m PyInstaller lux.spec --noconfirm --clean
Write-Host "Built dist\LUX\LUX.exe" -ForegroundColor Green

$iscc = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
if (Test-Path $iscc) {
    & $iscc installer.iss
    Write-Host "Built Output\LUX-Setup-1.0.0.exe" -ForegroundColor Green
} else {
    Write-Host "Inno Setup not found - skipping installer." -ForegroundColor Yellow
    Write-Host "Install it free from https://jrsoftware.org/isdl.php then re-run,"
    Write-Host "or just zip the dist\LUX folder and run LUX.exe from there."
}
