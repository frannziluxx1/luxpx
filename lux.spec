# PyInstaller spec for LUX (build on Windows: pyinstaller lux.spec)
# One-folder, windowed (no console). Voice models are NOT bundled; they
# download once into %APPDATA%\LUX\models via Settings, keeping the
# installer small.
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for package in ("vosk", "faster_whisper", "ctranslate2", "sounddevice"):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden
    except Exception:
        pass  # voice extras optional; app degrades gracefully without them

hiddenimports += [
    "pyautogui", "pycaw", "comtypes", "send2trash", "keyring.backends.Windows",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "torch"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LUX",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX often triggers antivirus false positives
    console=False,
    icon="assets/lux.ico",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="LUX",
)
