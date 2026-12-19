# LUX one-time setup on Windows (run from the project folder):
#   powershell -ExecutionPolicy Bypass -File setup_windows.ps1
# Creates a venv, installs dependencies, downloads voice models, and
# pulls the local AI model if Ollama is installed.
$ErrorActionPreference = "Stop"

Write-Host "== LUX setup ==" -ForegroundColor Cyan

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    Write-Host "Python not found. Install Python 3.11+ from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then re-run." -ForegroundColor Yellow
    exit 1
}
python --version

if (-not (Test-Path ".venv")) {
    Write-Host "Creating virtual environment..."
    python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-voice.txt

Write-Host "Downloading voice models (wake word + Piper voice, ~130 MB)..."
& .\.venv\Scripts\python.exe scripts\download_models.py
& .\.venv\Scripts\python.exe scripts\make_icon.py

$ollama = Get-Command ollama -ErrorAction SilentlyContinue
if ($ollama) {
    Write-Host "Pulling local AI model qwen2.5:3b (~1.9 GB, one time)..."
    ollama pull qwen2.5:3b
} else {
    Write-Host "Ollama not found. Install it from https://ollama.com then run: ollama pull qwen2.5:3b" -ForegroundColor Yellow
    Write-Host "(Or skip Ollama and use an online API key in LUX Settings.)"
}

Write-Host ""
Write-Host "Setup complete. Start LUX with:" -ForegroundColor Green
Write-Host "  .\.venv\Scripts\python.exe main.py"
Write-Host "Then say: Hey Lux"
