"""macOS plumbing through Quartz and AppKit (pyobjc): synthetic input, the
keyboard watch, facts about the window in front, and starting programs.
Nothing here decides anything. Import it only on macOS: `updraft.platform` chooses.

Every coordinate is a point of the global display space (origin: top left of
the main display), which is what Quartz events, the accessibility API and the
screen capture all use, on Retina screens too.

Permissions, each granted in System Settings > Privacy & Security to the app
that started Python (the terminal, until Updraft is a signed app of its own):
Accessibility (send input, read controls), Input Monitoring (the talk key and
Esc twice) and Screen Recording (pictures of other programs' windows).
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import AppKit
import objc
import Quartz
from ApplicationServices import (
    AXIsProcessTrusted, AXObserverAddNotification, AXObserverCreate, AXObserverGetRunLoopSource,
    AXUIElementCopyAttributeValue, AXUIElementCreateApplication, AXUIElementCreateSystemWide,
    AXUIElementGetPid)

from .common import ChangeLog, KeyEvents, QueueLoop  # noqa: F401  (QueueLoop: see `loop` below)

TAG = 0x55504446  # "UPDF": marks input Updraft itself posted

SYSTEM_NAME = "Mac"
PROMPT_NOTE = ("This is macOS. Shortcuts use cmd where Windows uses ctrl: cmd+s, cmd+c, cmd+v, cmd+t, "
               "cmd+w, cmd+q, cmd+tab; cmd+space opens Spotlight. `option` is alt. Apps are opened by "
               'name, for example open "Safari" or open "Notes".')
SELECT_ALL = (["win", "a"],)                 # "win" is the grammar's name for the Command key
PLAIN_APPS: frozenset[str] = frozenset()
DEFAULT_KEYS = {"talk_key": "right option", "ask_key": "f9"}

# Virtual key codes (Carbon's kVK_*). Letters, digits and punctuation are the US layout's
# positions, which is also what the Chinese input methods sit on.
KEYCODE = {
    "enter": 36, "esc": 53, "tab": 48, "space": 49, "backspace": 51, "delete": 117, "insert": 114,
    "home": 115, "end": 119, "pageup": 116, "pagedown": 121, "up": 126, "down": 125, "left": 123,
    "right": 124, "capslock": 57, "printscreen": 105, "apps": 110,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101,
    "f10": 109, "f11": 103, "f12": 111, "f13": 105, "f14": 107, "f15": 113, "f16": 106, "f17": 64,
    "f18": 79, "f19": 80, "f20": 90,
}
_PLAIN = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12,
    "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23,
    "=": 24, "9": 25, "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34,
    "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46,
    ".": 47, "`": 50,
}
_SHIFTED = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9",
            ")": "0", "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "<": ",",
            ">": ".", "?": "/", "~": "`"}
# modifier name -> (key code of the left key, the flag an event carries while it is held)
MODIFIER = {
    "shift": (56, Quartz.kCGEventFlagMaskShift), "ctrl": (59, Quartz.kCGEventFlagMaskControl),
    "alt": (58, Quartz.kCGEventFlagMaskAlternate), "win": (55, Quartz.kCGEventFlagMaskCommand),
}
# key code of a modifier key -> the flag that says it is down
_MODIFIER_FLAG = {
    54: Quartz.kCGEventFlagMaskCommand, 55: Quartz.kCGEventFlagMaskCommand,
    56: Quartz.kCGEventFlagMaskShift, 60: Quartz.kCGEventFlagMaskShift,
    58: Quartz.kCGEventFlagMaskAlternate, 61: Quartz.kCGEventFlagMaskAlternate,
    59: Quartz.kCGEventFlagMaskControl, 62: Quartz.kCGEventFlagMaskControl,
    57: Quartz.kCGEventFlagMaskAlphaShift, 63: Quartz.kCGEventFlagMaskSecondaryFn,
}
KEY_NAMES = {          # the keys a person may choose as talk key or ask key
    "right option": 61, "right alt": 61, "left option": 58, "right command": 54, "right cmd": 54,
    "right shift": 60, "right ctrl": 62, "left ctrl": 59, "caps lock": 57, "fn": 63,
    **KEYCODE,
}
_HELD = (Quartz.kCGEventFlagMaskShift | Quartz.kCGEventFlagMaskControl
         | Quartz.kCGEventFlagMaskAlternate | Quartz.kCGEventFlagMaskCommand)
_BUTTON = {
    "left": (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp, Quartz.kCGMouseButtonLeft),
    "right": (Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp, Quartz.kCGMouseButtonRight),
    "middle": (Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp, Quartz.kCGMouseButtonCenter),
}


def key_code(name: str, fallback: str) -> int:
    """The code the keyboard watch reports for a key name from the settings."""
    return KEY_NAMES.get(str(name).lower(), KEY_NAMES[fallback])


def prepare_process() -> None:
    pass


# ---------------------------------------------------------------- permissions

def trusted() -> bool:
    """May this process send input and read other programs' controls (Accessibility)?"""
    return bool(AXIsProcessTrusted())


def checks(ask: bool = False) -> list[tuple[bool, str, str]]:
    """(ok, what, how to fix) for each permission macOS wants. `ask`: have macOS show its own
    prompt for the missing ones, which also adds this program to the lists in System Settings."""
    where = "System Settings > Privacy & Security > "
    # macOS gives these permissions to the app that started the program: Updraft.app itself, or the terminal.
    who = "Updraft" if getattr(sys, "frozen", False) else "the app that runs Updraft (your terminal)"
    if ask:
        from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
        if not trusted():
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
        if not Quartz.CGPreflightListenEventAccess():
            Quartz.CGRequestListenEventAccess()
        if not Quartz.CGPreflightScreenCaptureAccess():
            Quartz.CGRequestScreenCaptureAccess()
    return [
        (trusted(), "Accessibility: send clicks and keys, read buttons and fields",
         f"{where}Accessibility: turn on {who}, then start Updraft again."),
        (bool(Quartz.CGPreflightListenEventAccess()), "Input Monitoring: the talk key and Esc twice",
         f"{where}Input Monitoring: turn on {who}, then start Updraft again."),
        (bool(Quartz.CGPreflightScreenCaptureAccess()), "Screen Recording: see other programs' windows",
         f"{where}Screen & System Audio Recording: turn on {who}, then start Updraft again. "
         "Without it screenshots show only the desktop picture."),
    ]


PANES = {"Accessibility": "Privacy_Accessibility", "Input Monitoring": "Privacy_ListenEvent",
         "Screen Recording": "Privacy_ScreenCapture", "Microphone": "Privacy_Microphone"}
_opened: dict[str, float] = {}
REOPEN_AFTER = 8.0             # seconds


def open_settings(which: str) -> bool:
    """Show the System Settings page where this permission is turned on, in front. Not again within a
    few seconds: one request that fails ten times must not open ten windows, but the next blocked
    request brings the page back (the person may have closed it, or never seen the one opened at start).
    The address is fixed here, never the model's."""
    pane = PANES.get(which)
    now = time.monotonic()
    if not pane or now - _opened.get(which, -1e9) < REOPEN_AFTER:
        return False
    _opened[which] = now
    try:
        subprocess.Popen(["open", "x-apple.systempreferences:com.apple.preference.security?" + pane])
    except OSError:
        return False
    return True


def request_permissions() -> list[str]:
    """For the app's start: the permissions still missing. Has macOS show its own prompts (which also
    puts this program in the lists) and opens the page of the first missing one."""
    missing = [what.split(":")[0] for ok, what, _fix in checks(ask=True) if not ok]
    if missing:
        open_settings(missing[0])
    return missing


def _need_trust() -> None:
    if not trusted():
        open_settings("Accessibility")
        raise OSError("macOS has not allowed Updraft to control this Mac. System Settings is open on the page: turn on "
                      "Updraft (or the terminal you run it from) under Privacy & Security > Accessibility, "
                      "then quit Updraft and start it again.")


# ---------------------------------------------------------------- input

def _post(event) -> None:
    Quartz.CGEventSetIntegerValueField(event, Quartz.kCGEventSourceUserData, TAG)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def _mouse(kind: int, x: float, y: float, button: int = Quartz.kCGMouseButtonLeft, clicks: int = 0) -> None:
    e = Quartz.CGEventCreateMouseEvent(None, kind, (float(x), float(y)), button)
    if clicks:
        Quartz.CGEventSetIntegerValueField(e, Quartz.kCGMouseEventClickState, clicks)
    Quartz.CGEventSetFlags(e, 0)          # a modifier the person is resting on must not turn this into cmd+click
    _post(e)


def cursor_pos() -> tuple[int, int]:
    p = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return int(p.x), int(p.y)


def move_to(x: int, y: int, glide: float = 0.04, dragging: bool = False) -> None:
    _need_trust()
    kind = Quartz.kCGEventLeftMouseDragged if dragging else Quartz.kCGEventMouseMoved
    x0, y0 = cursor_pos()
    steps = max(1, int(glide / 0.012))
    for s in range(1, steps + 1):
        t = s / steps
        t = t * t * (3 - 2 * t)
        _mouse(kind, x0 + (x - x0) * t, y0 + (y - y0) * t)
        if steps > 1:
            time.sleep(0.012)
    _mouse(kind, x, y)


def click(x: int, y: int, button: str = "left", double: bool = False) -> None:
    move_to(x, y)
    down, up, which = _BUTTON[button]
    for n in range(1, 3 if double else 2):
        _mouse(down, x, y, which, n)
        try:
            time.sleep(0.02)
        finally:
            _mouse(up, x, y, which, n)
        time.sleep(0.03)


def drag(x1: int, y1: int, x2: int, y2: int) -> None:
    move_to(x1, y1)
    _mouse(Quartz.kCGEventLeftMouseDown, x1, y1, clicks=1)
    try:
        time.sleep(0.08)
        move_to(x2, y2, glide=0.35, dragging=True)
        time.sleep(0.08)
    finally:
        _mouse(Quartz.kCGEventLeftMouseUp, x2, y2, clicks=1)


def scroll(direction: str, notches: int) -> None:
    _need_trust()
    lines = 3                                              # one wheel notch, as on Windows
    dy = {"up": lines, "down": -lines}.get(direction, 0)
    dx = {"left": lines, "right": -lines}.get(direction, 0)
    for _ in range(notches):
        e = Quartz.CGEventCreateScrollWheelEvent(None, Quartz.kCGScrollEventUnitLine, 2, dy, dx)
        Quartz.CGEventSetFlags(e, 0)
        _post(e)
        time.sleep(0.01)


def _code_for(name: str) -> tuple[int, bool]:
    """(key code, needs shift) for a key name or one character."""
    if name in KEYCODE:
        return KEYCODE[name], False
    if name in _PLAIN:
        return _PLAIN[name], False
    if name.lower() in _PLAIN:
        return _PLAIN[name.lower()], name != name.lower()
    if name in _SHIFTED:
        return _PLAIN[_SHIFTED[name]], True
    raise ValueError(f"no key for {name!r} on this keyboard")


def _key(code: int, down: bool, flags: int) -> None:
    e = Quartz.CGEventCreateKeyboardEvent(None, code, down)
    Quartz.CGEventSetFlags(e, flags)
    _post(e)


def press(keys: list[str]) -> None:
    """Press a combination: modifiers down, key down and up, modifiers up."""
    _need_trust()
    mods = [k for k in keys if k in MODIFIER]
    rest = [k for k in keys if k not in MODIFIER]
    codes = []
    for k in rest:
        code, shift = _code_for(k)
        codes.append(code)
        if shift and "shift" not in mods:
            mods.append("shift")
    flags, held = 0, []
    try:
        for m in mods:
            code, flag = MODIFIER[m]
            flags |= flag
            _key(code, True, flags)
            held.append((code, flag))
            time.sleep(0.015)
        for code in codes:
            _key(code, True, flags)
            time.sleep(0.015)
            _key(code, False, flags)
            time.sleep(0.01)
    finally:
        for code, flag in reversed(held):
            flags &= ~flag
            _key(code, False, flags)
            time.sleep(0.01)


def type_text(text: str, should_stop=lambda: False, pause: float = 0.012) -> int:
    """Type text as Unicode, one character per call. Returns how many were typed."""
    _need_trust()
    n = 0
    for ch in text.replace("\r\n", "\n"):
        if should_stop():
            break
        if ch in "\n\t":
            code = KEYCODE["enter" if ch == "\n" else "tab"]
            _key(code, True, 0)
            _key(code, False, 0)
        else:
            for down in (True, False):
                e = Quartz.CGEventCreateKeyboardEvent(None, 0, down)
                Quartz.CGEventKeyboardSetUnicodeString(e, len(ch.encode("utf-16-le")) // 2, ch)
                Quartz.CGEventSetFlags(e, 0)
                _post(e)
        n += 1
        time.sleep(pause)
    return n


def modifiers_held() -> bool:
    """Is the user physically holding Shift, Control, Option or Command?"""
    return bool(Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateHIDSystemState) & _HELD)


# ---------------------------------------------------------------- foreground

def _ax(element, attribute: str):
    err, value = AXUIElementCopyAttributeValue(element, attribute, None)
    return value if err == 0 else None


def _front_window() -> tuple[int, int]:
    """(process id, window number) of the frontmost ordinary window; (0, 0) when there is none.
    Asked of the window server each time, so it is right without a running event loop."""
    options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    for w in Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID) or []:
        if w.get("kCGWindowLayer", 1) == 0 and w.get("kCGWindowAlpha", 1) > 0:
            return int(w.get("kCGWindowOwnerPID", 0)), int(w.get("kCGWindowNumber", 0))
    return 0, 0


def front_pid() -> int:
    """The process that has the keyboard, or failing that owns the frontmost window."""
    if trusted():
        app = _ax(AXUIElementCreateSystemWide(), "AXFocusedApplication")
        if app is not None:
            err, pid = AXUIElementGetPid(app, None)
            if err == 0 and pid:
                return int(pid)
    return _front_window()[0]


def foreground() -> dict:
    """The window in front. "hwnd" is what identifies it here: (process id, window number)."""
    pid = front_pid()
    wpid, number = _front_window()
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid else None
    name = str(app.localizedName() or "") if app is not None else ""
    title = ""
    if pid and trusted():
        window = _ax(AXUIElementCreateApplication(pid), "AXFocusedWindow")
        title = str(_ax(window, "AXTitle") or "") if window is not None else ""
    return {"hwnd": (pid, number if wpid == pid else 0), "title": title or name, "pid": pid,
            "process": process_name(pid), "class": ""}


def bring_front(hwnd) -> None:
    pid = hwnd[0] if isinstance(hwnd, tuple) else int(hwnd or 0)
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid else None
    if app is not None:
        app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)


def screen_size() -> tuple[int, int]:
    size = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size
    return int(size.width), int(size.height)


def process_name(pid: int) -> str:
    """The program as the safety gate knows it: its bundle identifier in lower case ("com.apple.terminal"),
    which is the same in every system language; the file name for a program that has none."""
    app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid else None
    if app is None:
        return ""
    url = app.executableURL()
    return str(app.bundleIdentifier() or (url.lastPathComponent() if url is not None else "")).lower()


# ---------------------------------------------------------------- keys

class KeyboardWatch(KeyEvents):
    """A listen-only event tap on its own thread. It never swallows a key. What it reports is in
    `KeyEvents`. Input Updraft posted itself is ignored. Without the Input Monitoring permission
    macOS gives no tap and `alive` stays False."""

    escape = KEYCODE["esc"]

    def __init__(self, talk_vk: int, ask_vk: int, on_stop, on_talk, on_ask):
        super().__init__(talk_vk, ask_vk, on_stop, on_talk, on_ask)
        self._loop = None
        self._down: set[int] = set()
        self._thread = threading.Thread(target=self._run, name="updraft-keys", daemon=True)

    def start(self) -> None:
        self._thread.start()
        for _ in range(100):
            if self.alive or self._loop is not None or not self._thread.is_alive():
                return
            time.sleep(0.01)

    def stop(self) -> None:
        if self._loop is not None:
            Quartz.CFRunLoopStop(self._loop)

    def _run(self) -> None:
        mask = (Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown) | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp)
                | Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged))
        tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGHeadInsertEventTap,
                                      Quartz.kCGEventTapOptionListenOnly, mask, self._callback, None)
        if tap is None:
            return
        self._tap = tap
        source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        self._loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(self._loop, source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        self.alive = bool(Quartz.CGPreflightListenEventAccess())   # without it macOS hands over a tap that hears nothing
        try:
            Quartz.CFRunLoopRun()
        finally:
            self.alive = False

    def _callback(self, proxy, kind, event, refcon):
        try:
            if kind in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                Quartz.CGEventTapEnable(self._tap, True)       # macOS switches a slow tap off: switch it on again
            elif Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUserData) != TAG:
                code = int(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode))
                if kind == Quartz.kCGEventFlagsChanged:
                    self._modifier(code, int(Quartz.CGEventGetFlags(event)))
                else:
                    self._event(code, kind == Quartz.kCGEventKeyDown)
        except Exception:
            pass
        return event

    def _modifier(self, code: int, flags: int) -> None:
        """A modifier key moved. The event says which key and which flags are now set, not which way
        it went: it went down if its flag is set and we had not seen it down."""
        flag = _MODIFIER_FLAG.get(code)
        if flag is None:
            return
        down = bool(flags & flag) and code not in self._down
        (self._down.add if down else self._down.discard)(code)
        self._event(code, down)

    def _notable(self, code: int) -> bool:
        return code in _MODIFIER_FLAG or code in (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111)


# ---------------------------------------------------------------- has the screen changed?

def app_bundle() -> str:
    """The .app this program runs from, or '' when it runs from source."""
    if not getattr(sys, "frozen", False):
        return ""
    for parent in Path(sys.executable).resolve().parents:
        if parent.suffix == ".app":
            return str(parent)
    return ""


def relaunch(start: bool = True) -> bool:
    """Start Updraft again a moment from now (the caller quits meanwhile): new permissions only count
    for a fresh start. False: not possible here (running from source). `start=False` only asks."""
    bundle = app_bundle()
    if not bundle:
        return False
    if start:
        subprocess.Popen(["/bin/sh", "-c", 'sleep 2; open "$0"', bundle], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


_own = {"at": 0.0, "pids": set(), "broken": False}


def _own_pids() -> set[int]:
    now = time.monotonic()
    if now - _own["at"] > 2.0 or not _own["pids"]:       # the interface process can be restarted
        _own["pids"], _own["at"] = child_pids(os.getpid()), now
    return _own["pids"]


def grab_pixels(left: int, top: int, width: int, height: int, leave_out=None):
    """A picture of part of the screen WITHOUT Updraft's own windows: (width, height, BGRA bytes, bytes a row),
    or None when the system cannot do it. This is what lets the panel and the Live bar show up in the
    person's own screenshots while the model still never sees them. `leave_out` is a set of process ids
    (default: this process and everything it started)."""
    if _own["broken"]:
        return None
    try:
        pids = _own_pids() if leave_out is None else set(leave_out)
        listed = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID) or []
        ids = [w["kCGWindowNumber"] for w in listed if w.get("kCGWindowOwnerPID") not in pids]
        rect = Quartz.CGRectMake(left, top, width, height)
        image = Quartz.CGWindowListCreateImageFromArray(rect, ids, Quartz.kCGWindowImageNominalResolution)
        if image is None:
            return None
        data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
        return (Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image), bytes(data),
                Quartz.CGImageGetBytesPerRow(image))
    except Exception:
        _own["broken"] = True             # an older or newer system without this call: fall back for good
        return None


def own_window_boxes() -> list[tuple[int, int, int, int]]:
    """Nothing to cover: `grab_pixels` already takes the picture without Updraft's windows."""
    return []


def can_leave_out_own_windows() -> bool:
    """Can pictures for the model leave Updraft's windows out? Then they need not hide from every capture."""
    try:
        return grab_pixels(0, 0, 8, 8, leave_out=()) is not None    # no list of our processes yet: do not cache one
    except Exception:
        return False


_sample = threading.local()


def screen_sample(w: int = 172, h: int = 72) -> bytes:
    """The main screen shrunk to w x h (4 bytes a cell), for telling whether the picture has changed.
    Updraft's own windows ask the system to leave them out of captures."""
    import mss
    import numpy as np
    sw, sh = screen_size()
    got = grab_pixels(0, 0, sw, sh)
    if got is not None:
        gw, gh, data, row = got
        cells = np.frombuffer(data, dtype=np.uint32).reshape(gh, row // 4)[:, :gw]
        rows = np.linspace(0, gh - 1, h).astype(int)
        cols = np.linspace(0, gw - 1, w).astype(int)
        return cells[rows][:, cols].tobytes()
    s = _sample
    if not getattr(s, "sct", None):
        s.sct = mss.MSS()
    shot = s.sct.grab(s.sct.monitors[1])
    cells = np.frombuffer(shot.bgra, dtype=np.uint32).reshape(shot.height, shot.width)
    rows = np.linspace(0, shot.height - 1, h).astype(int)
    cols = np.linspace(0, shot.width - 1, w).astype(int)
    return cells[rows][:, cols].tobytes()


def child_pids(pid: int) -> set[int]:
    """The process and every process started by it, directly or not."""
    parents: dict[int, int] = {}
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid="], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            child, parent = line.split()
            parents[int(child)] = int(parent)
    except Exception:
        pass
    found, grew = {int(pid)}, True
    while grew:
        more = {p for p, parent in parents.items() if parent in found} - found
        found |= more
        grew = bool(more)
    return found


# ---------------------------------------------------------------- what changed? (system events)

EVENT_NAMES = {1: "window to front", 2: "created", 3: "removed", 4: "focus moved", 5: "value changed",
               6: "name changed", 7: "moved or resized", 8: "selection", 9: "shown", 10: "hidden"}
_NOTIFICATIONS = {
    "AXFocusedWindowChanged": 1, "AXMainWindowChanged": 1, "AXApplicationActivated": 1,
    "AXWindowCreated": 2, "AXCreated": 2, "AXUIElementDestroyed": 3, "AXFocusedUIElementChanged": 4,
    "AXValueChanged": 5, "AXTitleChanged": 6, "AXWindowMoved": 7, "AXWindowResized": 7,
    "AXSelectedTextChanged": 8, "AXSelectedChildrenChanged": 8, "AXSelectedRowsChanged": 8,
    "AXMenuOpened": 9, "AXSheetCreated": 2, "AXMenuClosed": 10, "AXWindowMiniaturized": 10,
    "AXApplicationHidden": 10, "AXApplicationShown": 9,
}


class ChangeWatch(ChangeLog):
    """Hears what changes in the program in front: macOS tells accessibility tools when a window
    appears, the focus moves, a value or a title changes. Unlike Windows this is per program, so the
    watch follows whichever program is in front and reports the switch itself as "window to front".

    Listen-only, on its own thread. Needs the Accessibility permission; without it `alive` stays
    False and callers tell change from the screen sample instead.
    """

    names = EVENT_NAMES

    def __init__(self) -> None:
        super().__init__()
        self._loop = None
        self._observer = None
        self._pid = 0

        @objc.callbackFor(AXObserverCreate)
        def heard(observer, element, notification, refcon) -> None:
            self._heard(_NOTIFICATIONS.get(str(notification), 0), self._pid)
        self._callback = heard                                # keep a reference
        self._thread = threading.Thread(target=self._run, name="updraft-changes", daemon=True)

    def start(self) -> None:
        if not trusted():
            return
        self._thread.start()
        for _ in range(100):
            if self.alive:
                return
            time.sleep(0.01)

    def stop(self) -> None:
        if self._loop is not None:
            Quartz.CFRunLoopStop(self._loop)

    def _run(self) -> None:
        self._loop = Quartz.CFRunLoopGetCurrent()
        timer = Quartz.CFRunLoopTimerCreateWithHandler(
            None, Quartz.CFAbsoluteTimeGetCurrent(), 0.1, 0, 0, lambda _timer: self._follow())
        Quartz.CFRunLoopAddTimer(self._loop, timer, Quartz.kCFRunLoopCommonModes)
        self.alive = True
        try:
            Quartz.CFRunLoopRun()
        finally:
            self.alive = False
            self._detach()

    def _detach(self) -> None:
        if self._observer is not None:
            Quartz.CFRunLoopRemoveSource(self._loop, AXObserverGetRunLoopSource(self._observer),
                                         Quartz.kCFRunLoopCommonModes)
            self._observer = None

    def _follow(self) -> None:
        """Listen to the program in front; when another comes to the front, move over to it."""
        try:
            pid = front_pid()
            if not pid or pid == self._pid:
                return
            first, self._pid = not self._pid, pid
            self._detach()
            if pid in self.ignore or pid == os.getpid():
                return
            if not first:
                self._heard(1, pid)
            err, observer = AXObserverCreate(pid, self._callback, None)
            if err != 0:
                return
            app = AXUIElementCreateApplication(pid)
            for name in _NOTIFICATIONS:
                AXObserverAddNotification(observer, app, name, None)
            Quartz.CFRunLoopAddSource(self._loop, AXObserverGetRunLoopSource(observer),
                                      Quartz.kCFRunLoopCommonModes)
            self._observer = observer
        except Exception:
            pass


# ---------------------------------------------------------------- the main thread

class CocoaLoop:
    """The AppKit event loop, which the menu bar icon needs on the main thread."""

    def run(self) -> None:
        from PyObjCTools import AppHelper
        app = AppKit.NSApplication.sharedApplication()
        app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)     # no Dock icon
        AppHelper.installMachInterrupt()                                            # Ctrl+C in a terminal
        app.run()

    def call(self, fn) -> None:
        from PyObjCTools import AppHelper
        AppHelper.callAfter(fn)

    def stop(self) -> None:
        # Leave `run` and return to the caller. (AppHelper.stopEventLoop would end the whole process
        # on the spot, losing whatever had not been written out yet.)
        def leave() -> None:
            app = AppKit.NSApplication.sharedApplication()
            app.stop_(None)
            wake = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                AppKit.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0)
            app.postEvent_atStart_(wake, True)             # `stop_` takes effect after the next event
        self.call(leave)


loop = CocoaLoop()
MENU_ON_MAIN_THREAD = True        # AppKit traps when a status item is changed from another thread


def overlay_class():
    from ..overlay_fx import FxOverlay
    return FxOverlay


# ---------------------------------------------------------------- one at a time, and starting programs

_lock_file = None


def already_running() -> bool:
    """One Updraft at a time: two would both listen for the talk key."""
    global _lock_file
    import fcntl
    from .. import config
    config.HOME.mkdir(parents=True, exist_ok=True)
    f = open(config.HOME / "app.lock", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return True
    _lock_file = f                    # held until this process ends
    return False


def installed_apps() -> list[tuple[str, str]]:
    """(name, path) of every app in the Applications folders."""
    apps: dict[str, str] = {}
    for folder in (Path("/Applications"), Path("/System/Applications"), Path.home() / "Applications"):
        for pattern in ("*.app", "*/*.app"):
            try:
                for path in folder.glob(pattern):
                    apps.setdefault(path.stem, str(path))
            except OSError:
                pass
    return sorted(apps.items())


def launch(command: list[str]) -> None:
    """Start what `Desktop.resolve_open` chose: ["app", path], ["url", address] or ["path", folder]."""
    kind, value = command
    subprocess.Popen(["open", "-a", value] if kind == "app" else ["open", value])


def say(text: str):
    """Speak with the system voice. Returns the running process, to stop it."""
    return subprocess.Popen(["say", text])
