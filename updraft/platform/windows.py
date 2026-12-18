"""Windows plumbing through ctypes: DPI, synthetic input, the keyboard hook,
facts about the foreground window, and starting programs. Nothing here decides
anything. Import it only on Windows: `updraft.platform` chooses."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
import time
from ctypes import wintypes as wt

from .common import ChangeLog, KeyEvents, QueueLoop

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

SYSTEM_NAME = "Windows PC"
PROMPT_NOTE = ""
SELECT_ALL = (["ctrl", "home"], ["ctrl", "shift", "end"])     # Ctrl+A is not honoured by every text box
PLAIN_APPS = frozenset({"notepad", "calc", "mspaint", "explorer", "snippingtool", "msedge", "chrome", "firefox", "code"})
DEFAULT_KEYS = {"talk_key": "right ctrl", "ask_key": "f9"}
loop = QueueLoop()             # unused here: the Tk overlay runs the main thread


def overlay_class():
    from ..overlay import Overlay
    return Overlay


def checks(ask: bool = False) -> list[tuple[bool, str, str]]:
    """Permissions the system wants granted: none on Windows."""
    return []


def open_settings(which: str) -> bool:
    return False


def request_permissions() -> list[str]:
    """The permissions still missing, after asking the system for them: nothing to grant here."""
    return []


ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
TAG = 0x55504446  # "UPDF": marks input Updraft itself posted

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x1, 0x2, 0x4
MOUSEEVENTF = {
    "left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040),
}
MOUSEEVENTF_WHEEL, MOUSEEVENTF_HWHEEL = 0x0800, 0x1000
WHEEL_DELTA = 120


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wt.DWORD), ("u", _INPUTUNION)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]


user32.SendInput.argtypes = (wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wt.UINT
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = (wt.HWND,)
user32.GetWindowTextW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
user32.GetClassNameW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
user32.VkKeyScanW.argtypes = (wt.WCHAR,)
user32.VkKeyScanW.restype = ctypes.c_short
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD)
user32.SetWindowsHookExW.restype = wt.HHOOK
user32.CallNextHookEx.argtypes = (wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM)
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = (wt.HHOOK,)
user32.GetMessageW.argtypes = (ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
user32.PostThreadMessageW.argtypes = (wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM)
kernel32.GetModuleHandleW.argtypes = (wt.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
kernel32.CloseHandle.argtypes = (wt.HANDLE,)

VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21,
    "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "printscreen": 0x2C, "capslock": 0x14, "apps": 0x5D,
    **{f"f{i}": 0x6F + i for i in range(1, 25)},
}
EXTENDED = {"delete", "insert", "home", "end", "pageup", "pagedown", "up", "down",
            "left", "right", "win", "apps", "printscreen"}
KEY_NAMES = {          # the keys a person may choose as talk key or ask key
    "right ctrl": 0xA3, "rctrl": 0xA3, "left ctrl": 0xA2, "right alt": 0xA5,
    "right shift": 0xA1, "caps lock": 0x14, "scroll lock": 0x91, "pause": 0x13,
    **{k: v for k, v in VK.items()},
}
VK_ESCAPE = 0x1B


def key_code(name: str, fallback: str) -> int:
    """The code the keyboard watch reports for a key name from the settings."""
    return KEY_NAMES.get(str(name).lower(), KEY_NAMES[fallback])


def prepare_process() -> None:
    """Per-monitor DPI awareness, so every coordinate is a physical pixel."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


# ---------------------------------------------------------------- input

def _send(*inputs: INPUT) -> None:
    arr = (INPUT * len(inputs))(*inputs)
    sent = user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise OSError("Windows refused the input (is an administrator window in front?)")


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    i = INPUT(type=INPUT_KEYBOARD)
    i.ki = KEYBDINPUT(vk, scan, flags, 0, TAG)
    return i


def _mouse(flags: int, data: int = 0) -> INPUT:
    i = INPUT(type=INPUT_MOUSE)
    i.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, TAG)
    return i


def cursor_pos() -> tuple[int, int]:
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move_to(x: int, y: int, glide: float = 0.04) -> None:
    x0, y0 = cursor_pos()
    steps = max(1, int(glide / 0.012))
    for s in range(1, steps + 1):
        t = s / steps
        t = t * t * (3 - 2 * t)
        user32.SetCursorPos(int(x0 + (x - x0) * t), int(y0 + (y - y0) * t))
        if steps > 1:
            time.sleep(0.012)
    user32.SetCursorPos(int(x), int(y))


def click(x: int, y: int, button: str = "left", double: bool = False) -> None:
    move_to(x, y)
    down, up = MOUSEEVENTF[button]
    for _ in range(2 if double else 1):
        _send(_mouse(down))
        try:
            time.sleep(0.02)
        finally:
            _send(_mouse(up))
        time.sleep(0.03)


def drag(x1: int, y1: int, x2: int, y2: int) -> None:
    move_to(x1, y1)
    down, up = MOUSEEVENTF["left"]
    _send(_mouse(down))
    try:
        time.sleep(0.08)
        move_to(x2, y2, glide=0.35)
        time.sleep(0.08)
    finally:
        _send(_mouse(up))


def scroll(direction: str, notches: int) -> None:
    if direction in ("up", "down"):
        delta = WHEEL_DELTA if direction == "up" else -WHEEL_DELTA
        flag = MOUSEEVENTF_WHEEL
    else:
        delta = WHEEL_DELTA if direction == "right" else -WHEEL_DELTA
        flag = MOUSEEVENTF_HWHEEL
    for _ in range(notches):
        _send(_mouse(flag, delta))
        time.sleep(0.01)


def _vk_for(name: str) -> tuple[int, bool, bool]:
    """(virtual key, extended, needs shift) for a key name or one character."""
    if name in VK:
        return VK[name], name in EXTENDED, False
    r = user32.VkKeyScanW(name)
    if r == -1:
        raise ValueError(f"no key for {name!r} on this keyboard layout")
    return r & 0xFF, False, bool(r >> 8 & 1)


def press(keys: list[str]) -> None:
    """Press a combination: modifiers down, key down and up, modifiers up."""
    seq = []
    shift_extra = False
    for k in keys:
        vk, ext, sh = _vk_for(k)
        seq.append((vk, KEYEVENTF_EXTENDEDKEY if ext else 0))
        shift_extra = shift_extra or sh
    if shift_extra and "shift" not in keys:
        seq.insert(0, (VK["shift"], 0))
    held = []
    try:
        for vk, fl in seq:
            _send(_key(vk, 0, fl))
            held.append((vk, fl))
            time.sleep(0.015)
    finally:
        for vk, fl in reversed(held):
            try:
                _send(_key(vk, 0, fl | KEYEVENTF_KEYUP))
            except OSError:
                pass          # keep letting go of the rest
            time.sleep(0.01)


def type_text(text: str, should_stop=lambda: False, pause: float = 0.012) -> int:
    """Type text as Unicode, one character per call. Returns how many were typed."""
    n = 0
    for ch in text.replace("\r\n", "\n"):
        if should_stop():
            break
        if ch == "\n":
            _send(_key(VK["enter"]), _key(VK["enter"], 0, KEYEVENTF_KEYUP))
        elif ch == "\t":
            _send(_key(VK["tab"]), _key(VK["tab"], 0, KEYEVENTF_KEYUP))
        else:
            data = ch.encode("utf-16-le")
            for i in range(0, len(data), 2):
                unit = int.from_bytes(data[i:i + 2], "little")
                _send(_key(0, unit, KEYEVENTF_UNICODE),
                      _key(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
        n += 1
        time.sleep(pause)
    return n


def modifiers_held() -> bool:
    """Is the user physically holding Shift, Ctrl, Alt or Win?"""
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))


# ---------------------------------------------------------------- foreground

def foreground() -> dict:
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    cls = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, cls, 256)
    return {"hwnd": hwnd, "title": buf.value, "pid": pid.value,
            "process": process_name(pid.value), "class": cls.value}


def bring_front(hwnd) -> None:
    user32.SetForegroundWindow(hwnd)


def screen_size() -> tuple[int, int]:
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def process_name(pid: int) -> str:
    h = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        size = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


# ---------------------------------------------------------------- hook

class KeyboardWatch(KeyEvents):
    """A listen-only low-level keyboard hook on its own thread.

    It never swallows a key. What it reports is in `KeyEvents`. Input Updraft
    posted itself (and any other injected input) is ignored.
    """

    escape = VK_ESCAPE

    def __init__(self, talk_vk: int, ask_vk: int, on_stop, on_talk, on_ask):
        super().__init__(talk_vk, ask_vk, on_stop, on_talk, on_ask)
        self._thread_id = 0
        self._proc = HOOKPROC(self._callback)  # keep a reference
        self._thread = threading.Thread(target=self._run, name="updraft-keys", daemon=True)

    def start(self) -> None:
        self._thread.start()
        for _ in range(100):
            if self.alive:
                return
            time.sleep(0.01)

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    def _run(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(13, self._proc, kernel32.GetModuleHandleW(None), 0)
        if not hook:
            return
        self.alive = True
        msg = wt.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            self.alive = False
            user32.UnhookWindowsHookEx(hook)

    def _callback(self, code, wparam, lparam):
        if code == 0:
            try:
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                injected = bool(k.flags & 0x10) or k.dwExtraInfo == TAG
                down = wparam in (0x0100, 0x0104)
                if not injected:
                    self._event(k.vkCode, down)
            except Exception:
                pass
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _notable(self, vk: int) -> bool:
        return 0x70 <= vk <= 0x87 or 0xA0 <= vk <= 0xA5 or vk in (0x10, 0x11, 0x12, 0x14)


# ---------------------------------------------------------------- has the screen changed?

_sample = threading.local()


def screen_sample(w: int = 172, h: int = 72) -> bytes:
    """The main screen shrunk to w x h by the system (4 bytes a cell), for telling whether the picture
    has changed. Windows that are excluded from capture, Updraft's own, are not in it."""
    s = _sample
    if not getattr(s, "mem", None):
        gdi = ctypes.WinDLL("gdi32")
        gdi.CreateCompatibleDC.restype = wt.HDC
        gdi.CreateCompatibleDC.argtypes = (wt.HDC,)
        gdi.CreateCompatibleBitmap.restype = wt.HBITMAP
        gdi.CreateCompatibleBitmap.argtypes = (wt.HDC, ctypes.c_int, ctypes.c_int)
        gdi.SelectObject.restype = wt.HGDIOBJ
        gdi.SelectObject.argtypes = (wt.HDC, wt.HGDIOBJ)
        gdi.SetStretchBltMode.argtypes = (wt.HDC, ctypes.c_int)
        gdi.StretchBlt.argtypes = (wt.HDC,) + (ctypes.c_int,) * 4 + (wt.HDC,) + (ctypes.c_int,) * 4 + (wt.DWORD,)
        gdi.GetBitmapBits.argtypes = (wt.HBITMAP, ctypes.c_long, ctypes.c_void_p)
        get_dc = ctypes.WinDLL("user32").GetDC
        get_dc.restype, get_dc.argtypes = wt.HDC, (wt.HWND,)
        s.gdi, s.screen = gdi, get_dc(None)
        s.mem = gdi.CreateCompatibleDC(s.screen)
        s.bmp = gdi.CreateCompatibleBitmap(s.screen, w, h)
        gdi.SelectObject(s.mem, s.bmp)
        gdi.SetStretchBltMode(s.mem, 3)                       # COLORONCOLOR: sample, do not blend
        s.buf = ctypes.create_string_buffer(w * h * 4)
        s.size = (w, h)
    w, h = s.size
    sm = ctypes.WinDLL("user32").GetSystemMetrics
    s.gdi.StretchBlt(s.mem, 0, 0, w, h, s.screen, 0, 0, sm(0), sm(1), 0x00CC0020)
    s.gdi.GetBitmapBits(s.bmp, len(s.buf), s.buf)
    return s.buf.raw


def relaunch(start: bool = True) -> bool:
    """Starting Updraft again by itself is only done on macOS, where new permissions need it."""
    return False


def grab_pixels(left: int, top: int, width: int, height: int, leave_out=None):
    """Only macOS can take a picture that leaves chosen windows out. Here the ordinary picture is taken
    and Updraft's own windows are covered in it afterwards (`own_window_boxes`)."""
    return None


def can_leave_out_own_windows() -> bool:
    """Yes, by covering them: so they need not hide from the person's own screenshots."""
    return True


_own_boxes: dict = {"at": 0.0, "pids": set()}


def own_window_boxes() -> list[tuple[int, int, int, int]]:
    """Screen rectangles (left, top, right, bottom) of the windows Updraft shows that take clicks: the side
    panel, the Live bar, its dialogs. A picture for the model covers these, so the model never reads
    Updraft's own words as if they were on the screen. Click-through decoration (the edge glow, the pointer
    dot) spans the whole screen and is left alone."""
    now = time.monotonic()
    if now - _own_boxes["at"] > 2.0:              # the interface process may have started since
        _own_boxes["pids"], _own_boxes["at"] = child_pids(os.getpid()), now
    pids, boxes = _own_boxes["pids"], []
    each_window = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def each(hwnd, _):
        pid, rect = wt.DWORD(), wt.RECT()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if (pid.value in pids and user32.IsWindowVisible(wt.HWND(hwnd))
                and not user32.GetWindowLongW(wt.HWND(hwnd), -20) & 0x20          # 0x20: clicks pass through
                and user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(rect))
                and rect.right > rect.left and rect.bottom > rect.top):
            boxes.append((rect.left, rect.top, rect.right, rect.bottom))
        return True
    try:
        user32.EnumWindows(each_window(each), 0)
    except Exception:
        return []
    return boxes


def child_pids(pid: int) -> set[int]:
    """The process and every process started by it, directly or not."""
    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    parents: dict[int, int] = {}
    entry = Entry()
    entry.dwSize = ctypes.sizeof(Entry)
    ok = kernel32.Process32FirstW(wt.HANDLE(snap), ctypes.byref(entry))
    while ok:
        parents[entry.th32ProcessID] = entry.th32ParentProcessID
        ok = kernel32.Process32NextW(wt.HANDLE(snap), ctypes.byref(entry))
    kernel32.CloseHandle(wt.HANDLE(snap))
    found, grew = {int(pid)}, True
    while grew:
        more = {p for p, parent in parents.items() if parent in found} - found
        found |= more
        grew = bool(more)
    return found


# ---------------------------------------------------------------- what changed? (system events)

WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)
EVENT_NAMES = {0x0003: "window to front", 0x8000: "created", 0x8001: "removed", 0x8002: "shown", 0x8003: "hidden",
               0x8004: "reordered", 0x8005: "focus moved", 0x8006: "selection", 0x8007: "selection", 0x8008: "selection",
               0x8009: "selection", 0x800A: "state changed", 0x800B: "moved or resized", 0x800C: "name changed",
               0x800D: "description changed", 0x800E: "value changed"}


class ChangeWatch(ChangeLog):
    """Hears what changes on the desktop, from every program: Windows tells accessibility tools when a
    window comes to the front, a control appears, a value or a name changes. Listening costs nothing while
    nothing happens, and says at once that something changed and what kind of thing, with no picture taken.

    Listen-only, on its own thread. The mouse pointer and the text caret are left out (they never rest),
    and so are this program's own windows and those of the process ids in `ignore`.
    """

    names = EVENT_NAMES

    def __init__(self) -> None:
        super().__init__()
        self._proc = WINEVENTPROC(self._callback)
        self._thread_id = 0
        self._thread = threading.Thread(target=self._run, name="updraft-changes", daemon=True)

    def start(self) -> None:
        self._thread.start()
        for _ in range(100):
            if self.alive:
                return
            time.sleep(0.01)

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)        # WM_QUIT

    def _callback(self, hook, event, hwnd, id_object, id_child, thread, when) -> None:
        if id_object in (-9, -8):                # the pointer, the caret
            return
        if self.ignore and hwnd:
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in self.ignore:
                return
        self._heard(event, hwnd)

    def _run(self) -> None:
        user32.SetWinEventHook.restype = wt.HANDLE
        user32.SetWinEventHook.argtypes = (wt.DWORD, wt.DWORD, wt.HANDLE, WINEVENTPROC, wt.DWORD, wt.DWORD, wt.DWORD)
        self._thread_id = kernel32.GetCurrentThreadId()
        flags = 0x0000 | 0x0002                  # out of context, skip own process
        hooks = [user32.SetWinEventHook(lo, hi, None, self._proc, 0, 0, flags) for lo, hi in ((0x0003, 0x0003), (0x8000, 0x800E))]
        self.alive = all(hooks)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass
        for h in hooks:
            if h:
                user32.UnhookWinEvent(wt.HANDLE(h))
        self.alive = False


# ---------------------------------------------------------------- one at a time, and starting programs

def already_running() -> bool:
    """One Updraft at a time: two would both listen for the talk key."""
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\UpdraftSingleInstance")
    return ctypes.windll.kernel32.GetLastError() == 183


def installed_apps() -> list[tuple[str, str]]:
    """(name, id) of every program in the Start menu."""
    try:
        p = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        data = json.loads(p.stdout or "[]")
        if isinstance(data, dict):
            data = [data]
        return [(str(d["Name"]), str(d["AppID"])) for d in data if d.get("Name") and d.get("AppID")]
    except Exception:
        return []


def launch(command: list[str]) -> None:
    """Start what `Desktop.resolve_open` chose: ["app", id], ["url", address] or ["path", folder or program]."""
    kind, value = command
    if kind == "app":
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + value])
    else:
        os.startfile(value)  # noqa: S606 - a URL, folder or allow-listed app only
