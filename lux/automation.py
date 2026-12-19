"""Controlled Windows automation.

Every action is a named, validated operation — the AI model never gets a
raw shell. Destructive actions are flagged in intents.DESTRUCTIVE and the
controller asks for confirmation before they reach this module.
"""
from __future__ import annotations

import datetime
import difflib
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0


class ActionError(Exception):
    """A friendly, speakable error."""


# --------------------------------------------------------------------------
# Application discovery
# --------------------------------------------------------------------------
KNOWN_APPS = {
    "chrome": "chrome.exe", "google chrome": "chrome.exe",
    "edge": "msedge.exe", "microsoft edge": "msedge.exe",
    "firefox": "firefox.exe", "brave": "brave.exe", "opera": "opera.exe",
    "vs code": "code.exe", "vscode": "code.exe", "visual studio code": "code.exe",
    "notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe",
    "file explorer": "explorer.exe", "explorer": "explorer.exe",
    "terminal": "wt.exe", "windows terminal": "wt.exe",
    "command prompt": "cmd.exe", "cmd": "cmd.exe", "powershell": "powershell.exe",
    "task manager": "taskmgr.exe", "control panel": "control.exe",
    "paint": "mspaint.exe", "word": "winword.exe", "microsoft word": "winword.exe",
    "excel": "excel.exe", "microsoft excel": "excel.exe",
    "powerpoint": "powerpnt.exe", "outlook": "outlook.exe",
    "spotify": "spotify.exe", "discord": "discord.exe", "telegram": "telegram.exe",
    "whatsapp": "whatsapp.exe", "vlc": "vlc.exe", "obs": "obs64.exe",
    "zoom": "zoom.exe", "teams": "ms-teams.exe", "steam": "steam.exe",
    "settings": "ms-settings:", "camera": "microsoft.windows.camera:",
    "photos": "ms-photos:", "store": "ms-windows-store:",
    "microsoft store": "ms-windows-store:", "snipping tool": "snippingtool.exe",
    "wordpad": "wordpad.exe", "calendar": "outlookcal:", "mail": "outlookmail:",
}


def _start_menu_shortcuts() -> dict[str, Path]:
    shortcuts: dict[str, Path] = {}
    if not IS_WINDOWS:
        return shortcuts
    roots = [
        Path(os.environ.get("ProgramData", r"C:\ProgramData"))
        / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", ""))
        / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    for root in roots:
        if root.is_dir():
            for lnk in root.rglob("*.lnk"):
                shortcuts.setdefault(lnk.stem.lower(), lnk)
    return shortcuts


def _registry_app_path(exe_name: str) -> str | None:
    if not IS_WINDOWS:
        return None
    import winreg

    key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key_path) as key:
                value, _ = winreg.QueryValueEx(key, None)
                if value and Path(value).exists():
                    return value
        except OSError:
            continue
    return None


def find_app(name: str) -> tuple[str, str] | None:
    """Return (display_name, launch_target) or None."""
    name = name.strip().lower()
    shortcuts = _start_menu_shortcuts()
    if name in shortcuts:
        return name.title(), str(shortcuts[name])
    exe = KNOWN_APPS.get(name)
    if exe:
        if exe.endswith(":"):
            return name.title(), exe
        path = _registry_app_path(exe) or shutil.which(exe)
        return name.title(), path or exe
    # fuzzy match against Start Menu + known apps
    candidates = list(shortcuts) + list(KNOWN_APPS)
    close = difflib.get_close_matches(name, candidates, n=1, cutoff=0.72)
    if close:
        return find_app(close[0])
    path = shutil.which(name) or shutil.which(name + ".exe")
    if path:
        return name.title(), path
    return None


def open_app(name: str) -> str:
    found = find_app(name)
    if not found:
        raise ActionError(
            f"I couldn't find an app called {name}. "
            "Try the exact name from your Start menu."
        )
    display, target = found
    try:
        if target.endswith(":") or target.startswith("ms-"):
            os.startfile(target)  # type: ignore[attr-defined]
        elif target.lower().endswith(".lnk") or Path(target).exists():
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            subprocess.Popen([target], creationflags=_NO_WINDOW)
    except OSError as exc:
        raise ActionError(f"I couldn't open {display}: {exc}") from exc
    return f"Opening {display}."


def close_app(name: str) -> str:
    try:
        import psutil
    except ImportError as exc:
        raise ActionError("psutil is not installed, so I can't close apps.") from exc
    target = KNOWN_APPS.get(name.strip().lower(), name.strip().lower())
    stem = Path(target).stem.lower()
    closed = []
    for proc in psutil.process_iter(["name"]):
        proc_name = (proc.info.get("name") or "").lower()
        if Path(proc_name).stem == stem or stem in proc_name:
            try:
                proc.terminate()
                closed.append(proc_name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    if not closed:
        raise ActionError(f"{name.title()} doesn't seem to be running.")
    return f"Closed {name.title()}."


# --------------------------------------------------------------------------
# Opening things
# --------------------------------------------------------------------------
def open_uri(uri: str, label: str = "") -> str:
    if uri.startswith("http"):
        webbrowser.open(uri)
    elif IS_WINDOWS:
        os.startfile(uri)  # type: ignore[attr-defined]
    else:
        webbrowser.open(uri)
    return f"Opening {label or uri}."


def open_folder(folder: str, label: str = "") -> str:
    path = Path.home() / folder if folder else Path.home()
    if not path.exists():
        raise ActionError(f"The {label or folder} folder doesn't exist.")
    if IS_WINDOWS:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
    return f"Opening your {label or folder} folder."


def open_path(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        raise ActionError(f"I can't find {path}.")
    if IS_WINDOWS:
        os.startfile(str(p))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])
    return f"Opening {p.name}."


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------
_SEARCH_ROOTS = ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"]
_SKIP_DIRS = {"appdata", "node_modules", ".git", "__pycache__", "$recycle.bin"}


def search_files(query: str, limit: int = 15, timeout: float = 8.0) -> list[Path]:
    query = query.lower()
    results: list[Path] = []
    deadline = time.time() + timeout
    for root_name in _SEARCH_ROOTS:
        root = Path.home() / root_name
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() > deadline or len(results) >= limit:
                return results
            dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIRS]
            depth = len(Path(dirpath).relative_to(root).parts)
            if depth > 4:
                dirnames[:] = []
            for filename in filenames:
                if query in filename.lower():
                    results.append(Path(dirpath) / filename)
                    if len(results) >= limit:
                        return results
    return results


def describe_search(query: str) -> str:
    results = search_files(query)
    if not results:
        return f"I found no files matching '{query}' in your main folders."
    lines = [f"Found {len(results)} file{'s' if len(results) != 1 else ''} matching '{query}':"]
    lines += [f"• {p.name} — {p.parent}" for p in results]
    return "\n".join(lines)


def delete_path(query: str) -> str:
    p = Path(query).expanduser()
    if not p.exists():
        matches = search_files(query, limit=5)
        if not matches:
            raise ActionError(f"I couldn't find '{query}' to delete.")
        if len(matches) > 1:
            names = ", ".join(m.name for m in matches)
            raise ActionError(f"Several files match: {names}. Be more specific.")
        p = matches[0]
    try:
        from send2trash import send2trash
    except ImportError as exc:
        raise ActionError(
            "send2trash is not installed, so I won't permanently delete files. "
            "Install it or delete the file yourself."
        ) from exc
    send2trash(str(p))
    return f"Moved {p.name} to the Recycle Bin."


def create_folder(name: str) -> str:
    safe = re.sub(r'[<>:"/\\|?*]', "", name).strip()
    if not safe:
        raise ActionError("That folder name isn't valid.")
    path = Path.home() / "Desktop" / safe
    path.mkdir(parents=True, exist_ok=True)
    return f"Created folder '{safe}' on your Desktop."


def empty_recycle_bin() -> str:
    if not IS_WINDOWS:
        raise ActionError("That only works on Windows.")
    import ctypes

    result = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x00000007)
    if result not in (0, -2147418113):  # S_OK or already-empty
        raise ActionError("Windows couldn't empty the Recycle Bin.")
    return "Recycle Bin emptied."


# --------------------------------------------------------------------------
# Volume / brightness / screenshot
# --------------------------------------------------------------------------
def _volume_interface():
    """pycaw endpoint volume, or None if unavailable."""
    try:
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        speakers = AudioUtilities.GetSpeakers()
        interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return interface.QueryInterface(IAudioEndpointVolume)
    except Exception:
        return None


def _press_media_key(key: str, times: int = 1) -> None:
    import pyautogui

    for _ in range(times):
        pyautogui.press(key)


def set_volume(level: int) -> str:
    volume = _volume_interface()
    if volume is not None:
        volume.SetMasterVolumeLevelScalar(level / 100.0, None)
        volume.SetMute(0, None)
        return f"Volume set to {level} percent."
    # Fallback: media keys move in ~2% steps; go to zero then step up.
    _press_media_key("volumedown", 50)
    _press_media_key("volumeup", round(level / 2))
    return f"Volume set to about {level} percent."


def volume_step(direction: int) -> str:
    volume = _volume_interface()
    if volume is not None:
        current = volume.GetMasterVolumeLevelScalar()
        new = max(0.0, min(1.0, current + direction * 0.1))
        volume.SetMasterVolumeLevelScalar(new, None)
        return f"Volume {'up' if direction > 0 else 'down'} to {round(new * 100)} percent."
    _press_media_key("volumeup" if direction > 0 else "volumedown", 5)
    return f"Volume {'up' if direction > 0 else 'down'}."


def set_mute(muted: bool) -> str:
    volume = _volume_interface()
    if volume is not None:
        volume.SetMute(1 if muted else 0, None)
    else:
        _press_media_key("volumemute")
    return "Muted." if muted else "Unmuted."


def set_brightness(level: int) -> str:
    if not IS_WINDOWS:
        raise ActionError("Brightness control only works on Windows laptops.")
    script = (
        "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
        f".WmiSetBrightness(1,{level})"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        capture_output=True, text=True, timeout=15, creationflags=_NO_WINDOW,
    )
    if result.returncode != 0:
        raise ActionError("This display doesn't allow software brightness control.")
    return f"Brightness set to {level} percent."


def take_screenshot() -> str:
    try:
        from PIL import ImageGrab
    except ImportError as exc:
        raise ActionError("Pillow is not installed, so I can't take screenshots.") from exc
    folder = Path.home() / "Pictures" / "LUX"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    path = folder / f"screenshot-{stamp}.png"
    ImageGrab.grab(all_screens=True).save(path)
    return f"Screenshot saved to Pictures\\LUX\\{path.name}."


# --------------------------------------------------------------------------
# Keyboard / mouse
# --------------------------------------------------------------------------
def _pyautogui():
    try:
        import pyautogui

        pyautogui.FAILSAFE = True
        return pyautogui
    except ImportError as exc:
        raise ActionError("pyautogui is not installed, so I can't control the keyboard or mouse.") from exc


def type_text(text: str) -> str:
    if not text:
        raise ActionError("There's no text to type.")
    gui = _pyautogui()
    if text.isascii():
        gui.typewrite(text, interval=0.01)
    else:
        _set_clipboard(text)
        gui.hotkey("ctrl", "v")
    return "Typed."


def _set_clipboard(text: str) -> None:
    if IS_WINDOWS:
        import ctypes

        CF_UNICODETEXT = 13
        ctypes.windll.user32.OpenClipboard(None)
        try:
            ctypes.windll.user32.EmptyClipboard()
            buffer = ctypes.create_unicode_buffer(text)
            handle = ctypes.windll.kernel32.GlobalAlloc(0x0042, ctypes.sizeof(buffer))
            pointer = ctypes.windll.kernel32.GlobalLock(handle)
            ctypes.memmove(pointer, buffer, ctypes.sizeof(buffer))
            ctypes.windll.kernel32.GlobalUnlock(handle)
            ctypes.windll.user32.SetClipboardData(CF_UNICODETEXT, handle)
        finally:
            ctypes.windll.user32.CloseClipboard()
    else:
        try:
            import pyperclip

            pyperclip.copy(text)
        except ImportError as exc:
            raise ActionError("I can't type non-English text without pyperclip.") from exc


def press_keys(keys: list[str]) -> str:
    gui = _pyautogui()
    keys = [k.lower() for k in keys]
    if len(keys) == 1:
        gui.press(keys[0])
    else:
        gui.hotkey(*keys)
    return f"Pressed {'+'.join(keys)}."


def scroll(amount: int) -> str:
    _pyautogui().scroll(amount * 120)
    return "Scrolled."


def click(x: int | None = None, y: int | None = None,
          button: str = "left", clicks: int = 1) -> str:
    _pyautogui().click(x=x, y=y, button=button, clicks=clicks)
    return "Clicked."


# --------------------------------------------------------------------------
# System
# --------------------------------------------------------------------------
def current_time() -> str:
    return f"It's {datetime.datetime.now().strftime('%I:%M %p').lstrip('0')}."


def current_date() -> str:
    return f"Today is {datetime.datetime.now().strftime('%A, %d %B %Y')}."


def battery_status() -> str:
    try:
        import psutil

        battery = psutil.sensors_battery()
    except Exception:
        battery = None
    if battery is None:
        return "I can't read the battery on this machine."
    state = "plugged in" if battery.power_plugged else "on battery"
    return f"Battery is at {round(battery.percent)} percent, {state}."


def system_info() -> str:
    lines = []
    try:
        import psutil

        mem = psutil.virtual_memory()
        lines.append(f"RAM: {mem.used / 1e9:.1f} of {mem.total / 1e9:.1f} GB used.")
        lines.append(f"CPU: {psutil.cpu_percent(interval=0.3):.0f} percent.")
    except ImportError:
        pass
    disk = shutil.disk_usage(Path.home().anchor or "/")
    lines.append(f"Disk: {disk.free / 1e9:.0f} GB free of {disk.total / 1e9:.0f} GB.")
    return " ".join(lines)


def lock() -> str:
    if not IS_WINDOWS:
        raise ActionError("Locking only works on Windows.")
    import ctypes

    ctypes.windll.user32.LockWorkStation()
    return "Locking the computer."


def shutdown(restart: bool = False) -> str:
    if not IS_WINDOWS:
        raise ActionError("That only works on Windows.")
    flag = "/r" if restart else "/s"
    subprocess.Popen(["shutdown", flag, "/t", "30"], creationflags=_NO_WINDOW)
    verb = "Restarting" if restart else "Shutting down"
    return f"{verb} in 30 seconds. Say 'cancel shutdown' to stop it."


def cancel_shutdown() -> str:
    subprocess.Popen(["shutdown", "/a"], creationflags=_NO_WINDOW)
    return "Shutdown cancelled."


def sleep() -> str:
    if not IS_WINDOWS:
        raise ActionError("That only works on Windows.")
    import ctypes

    ctypes.windll.powrprof.SetSuspendState(False, True, False)
    return "Going to sleep."


def install_software(name: str) -> str:
    if not IS_WINDOWS or not shutil.which("winget"):
        raise ActionError("winget isn't available on this machine.")
    result = subprocess.run(
        ["winget", "install", "--accept-package-agreements",
         "--accept-source-agreements", name],
        capture_output=True, text=True, timeout=900,
    )
    tail = (result.stdout or result.stderr or "").strip().splitlines()
    if result.returncode != 0:
        raise ActionError(f"winget couldn't install {name}. " + (tail[-1] if tail else ""))
    return f"{name} installed."


# Approved commands: name -> argv. No shell, no arbitrary input.
APPROVED_COMMANDS: dict[str, list[str]] = {
    "ipconfig": ["ipconfig"],
    "ip address": ["ipconfig"],
    "whoami": ["whoami"],
    "hostname": ["hostname"],
    "systeminfo": ["systeminfo"],
    "disk space": ["powershell", "-NoProfile", "-Command",
                   "Get-PSDrive -PSProvider FileSystem | Format-Table Name,Used,Free"],
    "battery report": ["powercfg", "/batteryreport"],
    "wifi networks": ["netsh", "wlan", "show", "networks"],
    "wifi status": ["netsh", "wlan", "show", "interfaces"],
    "running processes": ["tasklist"],
    "windows version": ["cmd", "/c", "ver"],
}


def run_approved_command(command: str) -> str:
    argv = APPROVED_COMMANDS.get(command.strip().lower())
    if argv is None:
        allowed = ", ".join(sorted(APPROVED_COMMANDS))
        raise ActionError(f"'{command}' isn't an approved command. Approved: {allowed}.")
    result = subprocess.run(
        argv, capture_output=True, text=True, timeout=60, creationflags=_NO_WINDOW,
    )
    output = (result.stdout or result.stderr or "").strip()
    return output[:3000] if output else "Command finished with no output."


# --------------------------------------------------------------------------
# Dispatcher (used by the intent router and AI tool calls)
# --------------------------------------------------------------------------
def execute(action_name: str, args: dict) -> str:
    handlers = {
        "open_app": lambda: open_app(args["name"]),
        "close_app": lambda: close_app(args["name"]),
        "open_uri": lambda: open_uri(args["uri"], args.get("label", "")),
        "open_folder": lambda: open_folder(args.get("folder", ""), args.get("label", "")),
        "open_path": lambda: open_path(args["path"]),
        "search_files": lambda: describe_search(args["query"]),
        "delete_path": lambda: delete_path(args["query"]),
        "create_folder": lambda: create_folder(args["name"]),
        "empty_recycle_bin": empty_recycle_bin,
        "set_volume": lambda: set_volume(int(args["level"])),
        "volume_step": lambda: volume_step(int(args["direction"])),
        "mute": lambda: set_mute(bool(args.get("muted", True))),
        "set_brightness": lambda: set_brightness(int(args["level"])),
        "screenshot": take_screenshot,
        "type_text": lambda: type_text(args["text"]),
        "press_keys": lambda: press_keys(list(args["keys"])),
        "scroll": lambda: scroll(int(args["amount"])),
        "click": lambda: click(args.get("x"), args.get("y"),
                               args.get("button", "left"), int(args.get("clicks", 1))),
        "time": current_time,
        "date": current_date,
        "battery": battery_status,
        "system_info": system_info,
        "lock": lock,
        "shutdown": lambda: shutdown(False),
        "restart": lambda: shutdown(True),
        "cancel_shutdown": cancel_shutdown,
        "sleep": sleep,
        "install_software": lambda: install_software(args["name"]),
        "run_command": lambda: run_approved_command(args["command"]),
    }
    handler = handlers.get(action_name)
    if handler is None:
        raise ActionError(f"I don't know how to do '{action_name}'.")
    return handler()
