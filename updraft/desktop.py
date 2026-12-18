"""The real desktop, as the agent uses it: look, find, act, open.

The agent only talks to this class, so tests swap in a fake one and nothing
real is captured or touched.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import elements as el
from . import screen, win

PLAIN_APPS = {"notepad", "calc", "mspaint", "explorer", "snippingtool",
              "msedge", "chrome", "firefox", "code"}
FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
           "pictures": "Pictures", "music": "Music", "videos": "Videos"}
from .safety import OPEN_BLOCKED as NEVER_OPEN  # noqa: E402


class Desktop:
    def __init__(self) -> None:
        self._apps: list[tuple[str, str]] | None = None

    def init_thread(self) -> bool:
        return el.init_thread()

    # ---- look
    def frame(self, tier: str) -> screen.Frame:
        return screen.capture(tier)

    def fingerprint(self) -> tuple:
        """(window in front, the whole screen shrunk to 172 x 72): to see when the screen has changed
        and when it has stopped changing. About 70 ms a look on a 3440 x 1440 screen."""
        return (win.foreground().get("hwnd"), win.screen_sample())

    def elements(self) -> list[el.Element]:
        return el.snapshot()

    def screen_size(self) -> tuple[int, int]:
        return win.user32.GetSystemMetrics(0), win.user32.GetSystemMetrics(1)

    def texts(self) -> list[str]:
        """The plain text in the window in front, as of the last elements() call."""
        return list(el.last_texts)

    def read(self, e: el.Element | None = None, limit: int = 4000) -> str:
        """The text in an element, or in whatever has the keyboard."""
        return el.read(e.control, limit) if e is not None else el.focus_info(limit)[2]

    def focus_info(self) -> tuple[str, str, str]:
        return el.focus_info()

    def foreground(self) -> dict:
        return win.foreground()

    def bring_front(self, hwnd) -> None:
        win.user32.SetForegroundWindow(hwnd)

    def pointer(self) -> tuple[int, int]:
        return win.cursor_pos()

    def at_point(self, x: int, y: int) -> tuple[str, str, bool]:
        return el.at_point(x, y)

    def focus_is_password(self) -> bool:
        return el.focus_is_password()

    def focus_name(self) -> str:
        return el.focus_name()

    def still_there(self, e: el.Element) -> bool:
        return el.still_there(e)

    def modifiers_held(self) -> bool:
        return win.modifiers_held()

    # ---- act
    def click(self, x, y, button="left", double=False) -> None:
        win.click(x, y, button, double)

    def move(self, x, y) -> None:
        win.move_to(x, y)

    def drag(self, x1, y1, x2, y2) -> None:
        win.drag(x1, y1, x2, y2)

    def scroll(self, direction, amount) -> None:
        win.scroll(direction, amount)

    def press(self, keys) -> None:
        win.press(keys)

    def type_text(self, text, should_stop) -> int:
        return win.type_text(text, should_stop)

    def set_value(self, e, text) -> bool:
        return el.set_value(e, text)

    # ---- open
    def _start_apps(self) -> list[tuple[str, str]]:
        if self._apps is None:
            self._apps = []
            try:
                p = subprocess.run(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                     "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                data = json.loads(p.stdout or "[]")
                if isinstance(data, dict):
                    data = [data]
                self._apps = [(str(d["Name"]), str(d["AppID"])) for d in data
                              if d.get("Name") and d.get("AppID")]
            except Exception:
                pass
        return self._apps

    def resolve_open(self, target: str, exact: bool = False) -> tuple[str, list[str]] | None:
        """(label, command) for a thing to open, or None when nothing matches.
        Apps match by whole name, or by the start of the name unless `exact`."""
        t = target.strip().strip('"')
        low = t.lower()
        if low.startswith(("http://", "https://")):
            return t, ["url", t]
        if low in FOLDERS:
            return FOLDERS[low], ["path", str(Path.home() / FOLDERS[low])]
        if re.match(r"^[a-zA-Z]:[\\/]", t) and os.path.isdir(t):   # local drives only
            return t, ["path", t]
        matches = []
        for name, appid in self._start_apps():
            n = name.lower()
            rank = 0 if n == low else 1 if (not exact and len(low) >= 3 and n.startswith(low)) else None
            if rank is not None and not NEVER_OPEN.search(name) and "uninstall" not in n:
                matches.append((rank, len(name), name, appid))
        if matches:
            _, _, name, appid = min(matches)
            return name, ["app", appid]
        if low in PLAIN_APPS and shutil.which(low):
            return low, ["path", shutil.which(low)]
        return None

    def open(self, command: list[str]) -> None:
        kind, value = command
        if kind == "app":
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + value])
        else:
            os.startfile(value)  # noqa: S606 - a URL, folder or allow-listed app only
