"""The backend for a system Updraft cannot control yet. It has every name the
real backends have, so the shared code imports and the unit tests run there:
looking finds nothing, the watches never come alive, and acting says why not.
"""
from __future__ import annotations

import sys

from .common import ChangeLog, Element, KeyEvents, QueueLoop, Unsupported

KEY_NAMES: dict[str, int] = {}
last_texts: list[str] = []
SYSTEM_NAME = "computer"
PROMPT_NOTE = ""
SELECT_ALL = (["ctrl", "a"],)
PLAIN_APPS: frozenset[str] = frozenset()
DEFAULT_KEYS = {"talk_key": "right ctrl", "ask_key": "f9"}
loop = QueueLoop()


def overlay_class():
    from ..overlay_fx import FxOverlay
    return FxOverlay


def checks(ask: bool = False) -> list[tuple[bool, str, str]]:
    return [(False, f"Updraft can control this system ({sys.platform})",
             "Updraft controls Windows and macOS only.")]


def open_settings(which: str) -> bool:
    return False


def request_permissions() -> list[str]:
    """The permissions still missing, after asking the system for them: nothing to grant here."""
    return []


def _no(*_args, **_kwargs):
    raise Unsupported(f"Updraft cannot control this system ({sys.platform}): only Windows and macOS.")


# ---- system
cursor_pos = move_to = click = drag = scroll = press = type_text = _no
foreground = bring_front = screen_size = screen_sample = launch = _no


def prepare_process() -> None:
    pass


def key_code(name: str, fallback: str) -> int:
    return 0


def modifiers_held() -> bool:
    return False


def relaunch(start: bool = True) -> bool:
    """Starting Updraft again by itself is only done on macOS, where new permissions need it."""
    return False


def grab_pixels(left: int, top: int, width: int, height: int, leave_out=None):
    """Only macOS can take a picture that leaves chosen windows out; here Updraft's windows hide from every capture."""
    return None


def can_leave_out_own_windows() -> bool:
    return False


def own_window_boxes() -> list[tuple[int, int, int, int]]:
    return []


def child_pids(pid: int) -> set[int]:
    return {int(pid)}


def already_running() -> bool:
    return False


def installed_apps() -> list[tuple[str, str]]:
    return []


class KeyboardWatch(KeyEvents):
    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


class ChangeWatch(ChangeLog):
    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass


# ---- elements
def init_thread() -> bool:
    return False


def snapshot(limit: int = 120, budget: float = 1.2) -> list[Element]:
    return []


def still_there(e: Element) -> bool:
    return False


def at_point(x: int, y: int) -> tuple[str, str, bool]:
    return "", "", False


def focus_is_password() -> bool:
    return False


def focus_name() -> str:
    return ""


def read(control, limit: int = 4000) -> str:
    return ""


def focus_info(limit: int = 300) -> tuple[str, str, str]:
    return "", "", ""


def set_value(e: Element, text: str) -> bool:
    return False
