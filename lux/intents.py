"""Deterministic command router.

Spoken/typed laptop commands are matched here first — instant, offline and
predictable. Anything that does not match goes to the AI model, which may
also request one of these same actions as a JSON tool call (see ai.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Action:
    name: str
    args: dict = field(default_factory=dict)
    confirm: str | None = None  # if set, ask the user this before running


# Actions that always need confirmation, whatever route requested them.
DESTRUCTIVE = {
    "delete_path", "empty_recycle_bin", "shutdown", "restart", "sleep",
    "install_software", "close_app", "run_command",
}

SETTINGS_PAGES = {
    "wifi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi",
    "bluetooth": "ms-settings:bluetooth", "display": "ms-settings:display",
    "sound": "ms-settings:sound", "audio": "ms-settings:sound",
    "apps": "ms-settings:appsfeatures", "updates": "ms-settings:windowsupdate",
    "windows update": "ms-settings:windowsupdate",
    "battery": "ms-settings:batterysaver", "power": "ms-settings:powersleep",
    "personalization": "ms-settings:personalization",
    "background": "ms-settings:personalization-background",
    "privacy": "ms-settings:privacy", "accounts": "ms-settings:yourinfo",
    "storage": "ms-settings:storagesense", "notifications": "ms-settings:notifications",
    "mouse": "ms-settings:mousetouchpad", "keyboard": "ms-settings:typing",
    "time": "ms-settings:dateandtime", "date": "ms-settings:dateandtime",
    "about": "ms-settings:about", "settings": "ms-settings:",
}

FOLDERS = {
    "downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
    "pictures": "Pictures", "photos": "Pictures", "music": "Music",
    "videos": "Videos", "home": "", "user folder": "",
}

SHORTCUTS = {
    "copy": ["ctrl", "c"], "paste": ["ctrl", "v"], "cut": ["ctrl", "x"],
    "select all": ["ctrl", "a"], "save": ["ctrl", "s"], "undo": ["ctrl", "z"],
    "redo": ["ctrl", "y"], "find": ["ctrl", "f"], "print": ["ctrl", "p"],
    "new tab": ["ctrl", "t"], "close tab": ["ctrl", "w"],
    "refresh": ["f5"], "enter": ["enter"], "escape": ["esc"], "tab": ["tab"],
    "backspace": ["backspace"], "delete key": ["delete"],
    "switch window": ["alt", "tab"], "show desktop": ["win", "d"],
    "minimize window": ["win", "down"], "maximize window": ["win", "up"],
    "close window": ["alt", "f4"], "task view": ["win", "tab"],
    "screenshot shortcut": ["win", "shift", "s"],
}


def _clean(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"^(hey\s+lux|lux)[,\s]+", "", text)
    text = re.sub(r"\s+please\.?$", "", text)
    return text.strip(" .!?")


def parse_intent(raw: str) -> Action | None:
    """Return an Action if the utterance is a laptop command, else None."""
    text = _clean(raw)
    if not text:
        return None

    # ---- memory ----------------------------------------------------------
    m = re.match(r"remember (?:that )?(.+)", text)
    if m:
        # Preserve the user's original casing for the stored fact.
        original = re.sub(r"^(hey\s+lux|lux)[,\s]+", "", raw.strip(),
                          flags=re.IGNORECASE)
        fact = re.sub(r"^remember (?:that )?", "", original, flags=re.IGNORECASE)
        return Action("remember", {"text": fact.strip(" .!?")})
    if text in ("what do you remember", "what do you remember about me",
                "show your memory", "list your memories"):
        return Action("recall")
    m = re.match(r"forget (?:that |about )?(.+)", text)
    if m:
        target = m.group(1)
        if target in ("everything", "all", "it all"):
            return Action("forget_all", confirm="Forget everything I remember about you?")
        return Action("forget", {"text": target})
    if text in ("clear history", "clear conversation", "clear our conversation"):
        return Action("clear_history", confirm="Clear our conversation history?")

    # ---- volume ------------------------------------------------------------
    m = re.search(r"(?:set )?(?:the )?volume (?:to )?(\d{1,3})(?:\s*(?:percent|%))?", text)
    if m and ("volume" in text):
        return Action("set_volume", {"level": max(0, min(100, int(m.group(1))))})
    if re.search(r"\b(volume up|turn (?:the )?volume up|louder|increase (?:the )?volume)\b", text):
        return Action("volume_step", {"direction": 1})
    if re.search(r"\b(volume down|turn (?:the )?volume down|quieter|decrease (?:the )?volume|lower (?:the )?volume)\b", text):
        return Action("volume_step", {"direction": -1})
    if text in ("mute", "mute volume", "mute the volume", "silence"):
        return Action("mute", {"muted": True})
    if text in ("unmute", "unmute volume", "unmute the volume"):
        return Action("mute", {"muted": False})
    m = re.search(r"brightness (?:to )?(\d{1,3})", text)
    if m:
        return Action("set_brightness", {"level": max(0, min(100, int(m.group(1))))})

    # ---- screenshot / system info -------------------------------------------
    if re.search(r"\b(take a screenshot|screenshot|capture (?:the )?screen)\b", text):
        return Action("screenshot")
    if text in ("what time is it", "what's the time", "the time", "current time"):
        return Action("time")
    if text in ("what's the date", "what is the date", "today's date", "the date"):
        return Action("date")
    if re.search(r"\bbattery\b", text) and re.search(r"\b(level|percentage|percent|status|how much)\b", text):
        return Action("battery")
    if text in ("system info", "system information", "how much ram", "disk space",
                "how much disk space", "storage space"):
        return Action("system_info")

    # ---- power / session -------------------------------------------------------
    if text in ("lock", "lock the computer", "lock my computer", "lock the screen",
                "lock my laptop", "lock laptop"):
        return Action("lock")
    if re.search(r"\b(shut down|shutdown|power off)\b", text):
        return Action("shutdown", confirm="Shut down the computer in 30 seconds?")
    if re.search(r"\b(restart|reboot)\b", text) and "lux" not in text:
        return Action("restart", confirm="Restart the computer in 30 seconds?")
    if text in ("cancel shutdown", "cancel restart"):
        return Action("cancel_shutdown")
    if text in ("sleep", "put the computer to sleep", "go to sleep"):
        return Action("sleep", confirm="Put the computer to sleep?")
    if text in ("empty recycle bin", "empty the recycle bin", "empty trash"):
        return Action("empty_recycle_bin", confirm="Permanently empty the Recycle Bin?")

    # ---- typing / keys / mouse --------------------------------------------------
    m = re.match(r"type[:\s]+(.+)", raw.strip(), flags=re.IGNORECASE)
    if m and _clean(raw).startswith("type"):
        # keep original casing/punctuation of the dictated text
        dictated = re.sub(r"^(hey\s+lux|lux)[,\s]+", "", raw.strip(), flags=re.IGNORECASE)
        dictated = re.sub(r"^type[:\s]+", "", dictated, flags=re.IGNORECASE)
        return Action("type_text", {"text": dictated})
    m = re.match(r"press (.+)", text)
    if m:
        keys = m.group(1).replace("control", "ctrl").replace("windows", "win")
        parts = [p.strip() for p in re.split(r"\+|\band\b", keys) if p.strip()]
        return Action("press_keys", {"keys": parts})
    if text in SHORTCUTS:
        return Action("press_keys", {"keys": SHORTCUTS[text]})
    m = re.match(r"scroll (up|down)(?:\s+(\d+))?", text)
    if m:
        amount = int(m.group(2) or 5)
        return Action("scroll", {"amount": amount if m.group(1) == "up" else -amount})
    m = re.match(r"click(?:\s+at)?\s+(\d+)[ ,]+(\d+)", text)
    if m:
        return Action("click", {"x": int(m.group(1)), "y": int(m.group(2))})
    if text in ("click", "left click"):
        return Action("click", {})
    if text == "right click":
        return Action("click", {"button": "right"})
    if text == "double click":
        return Action("click", {"clicks": 2})

    # ---- files ------------------------------------------------------------------
    m = re.match(r"(?:search for|find|search)\s+(?:the\s+)?(?:file\s+)?(.+)", text)
    if m and not text.startswith("search the web"):
        return Action("search_files", {"query": m.group(1).strip()})
    m = re.match(r"delete (?:the )?(?:file |folder )?(.+)", text)
    if m:
        return Action("delete_path", {"query": m.group(1).strip()},
                      confirm=f"Move '{m.group(1).strip()}' to the Recycle Bin?")
    m = re.match(r"create (?:a )?folder (?:called |named )?(.+?)(?: on (?:the )?desktop)?$", text)
    if m:
        return Action("create_folder", {"name": m.group(1).strip()})
    m = re.match(r"install (.+)", text)
    if m:
        return Action("install_software", {"name": m.group(1).strip()},
                      confirm=f"Install '{m.group(1).strip()}' using winget?")

    # ---- approved commands ---------------------------------------------------------
    m = re.match(r"(?:run|execute)(?: the)? command (.+)", text)
    if m:
        return Action("run_command", {"command": m.group(1).strip()},
                      confirm=f"Run the approved command '{m.group(1).strip()}'?")

    # ---- close app -------------------------------------------------------------------
    m = re.match(r"(?:close|quit|exit|kill|stop) (.+)", text)
    if m and m.group(1) not in ("window", "tab"):
        return Action("close_app", {"name": m.group(1).strip()},
                      confirm=f"Close {m.group(1).strip()}? Unsaved work may be lost.")

    # ---- open: settings / folders / websites / apps -----------------------------------
    m = re.match(r"(?:open|launch|start|go to) (.+)", text)
    if m:
        target = m.group(1).strip()
        target = re.sub(r"^(the|my)\s+", "", target)
        if target in SETTINGS_PAGES:
            return Action("open_uri", {"uri": SETTINGS_PAGES[target], "label": target})
        settings_match = re.match(r"(.+?) settings$", target)
        if settings_match and settings_match.group(1) in SETTINGS_PAGES:
            page = settings_match.group(1)
            return Action("open_uri", {"uri": SETTINGS_PAGES[page], "label": page})
        if target in FOLDERS:
            return Action("open_folder", {"folder": FOLDERS[target], "label": target})
        folder_match = re.match(r"(.+?) folder$", target)
        if folder_match and folder_match.group(1) in FOLDERS:
            name = folder_match.group(1)
            return Action("open_folder", {"folder": FOLDERS[name], "label": name})
        if re.match(r"(https?://|www\.)", target) or re.match(r"[\w-]+\.(com|net|org|io|ng|co|dev|app)(/\S*)?$", target):
            url = target if target.startswith("http") else f"https://{target}"
            return Action("open_uri", {"uri": url, "label": target})
        return Action("open_app", {"name": target})

    return None
