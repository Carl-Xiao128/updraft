"""Windows plumbing through ctypes: DPI, synthetic input, the keyboard hook,
and facts about the foreground window. Nothing here decides anything."""
from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import wintypes as wt

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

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
VK_NAMES = {
    "right ctrl": 0xA3, "rctrl": 0xA3, "left ctrl": 0xA2, "right alt": 0xA5,
    "right shift": 0xA1, "caps lock": 0x14, "scroll lock": 0x91, "pause": 0x13,
    **{k: v for k, v in VK.items()},
}
VK_ESCAPE = 0x1B


def set_dpi_aware() -> None:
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

class KeyboardWatch:
    """A listen-only low-level keyboard hook on its own thread.

    It never swallows a key. It reports: Esc pressed twice within a second,
    the talk key going down and up, the ask key, and that the user typed.
    Input Updraft posted itself (and any other injected input) is ignored.
    """

    def __init__(self, talk_vk: int, ask_vk: int, on_stop, on_talk, on_ask):
        self.talk_vk, self.ask_vk = talk_vk, ask_vk
        self.on_stop, self.on_talk, self.on_ask = on_stop, on_talk, on_ask
        self.last_user_key = 0.0
        self.alive = False
        self._esc_at = 0.0
        self._talk_down = False
        self.on_note = None        # optional: called with a short text for the app log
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

    def _event(self, vk: int, down: bool) -> None:
        now = time.monotonic()
        # Modifier and function keys only, never letters or digits: enough to see which key arrived.
        if self.on_note and down and (0x70 <= vk <= 0x87 or 0xA0 <= vk <= 0xA5 or vk in (0x10, 0x11, 0x12, 0x14)):
            if vk != getattr(self, "_noted", None):
                self._noted = vk
                self._fire(self.on_note, f"key 0x{vk:02X} down")
        if vk == self.talk_vk:
            if down and not self._talk_down:
                self._talk_down = True
                self._fire(self.on_talk, True)
            elif not down and self._talk_down:
                self._talk_down = False
                self._fire(self.on_talk, False)
            return
        if not down:
            return
        if vk == VK_ESCAPE:
            if now - self._esc_at <= 1.0:
                self._esc_at = 0.0
                self._fire(self.on_stop)
            else:
                self._esc_at = now
            return
        if vk == self.ask_vk:
            self._fire(self.on_ask)
            return
        self.last_user_key = now

    @staticmethod
    def _fire(fn, *args) -> None:
        # Never do work inside the hook: Windows drops slow hooks.
        threading.Thread(target=fn, args=args, daemon=True).start()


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


def sample_difference(a: bytes, b: bytes) -> float:
    """The share of cells, 0 to 1, that differ between two screen samples."""
    import numpy as np
    if a is None or b is None or len(a) != len(b):
        return 1.0
    x = np.frombuffer(a, dtype=np.uint32)
    return float(np.count_nonzero(x != np.frombuffer(b, dtype=np.uint32))) / max(1, len(x))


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


class ChangeWatch:
    """Hears what changes on the desktop, from every program: Windows tells accessibility tools when a
    window comes to the front, a control appears, a value or a name changes. Listening costs nothing while
    nothing happens, and says at once that something changed and what kind of thing, with no picture taken.

    Listen-only, on its own thread. The mouse pointer and the text caret are left out (they never rest),
    and so are this program's own windows and those of the process ids in `ignore`.
    """

    def __init__(self) -> None:
        self.alive = False
        self.ignore: set[int] = set()
        self._events: list[tuple[float, int, int]] = []     # (when, event, window)
        self._lock = threading.Lock()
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
        with self._lock:
            self._events.append((time.monotonic(), int(event), int(hwnd or 0)))
            if len(self._events) > 4000:
                del self._events[:2000]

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

    def since(self, when: float) -> list[tuple[float, int, int]]:
        with self._lock:
            return [e for e in self._events if e[0] >= when]

    def wait_quiet(self, since: float, most: float = 0.6, first: float = 0.25, quiet: float = 0.08) -> bool:
        """Wait until the desktop has reacted and gone quiet. True: events were heard and then none for
        `quiet` seconds (or `most` ran out). False: nothing at all was heard within `first` seconds, so
        this program does not report its changes and the caller should look another way."""
        start = time.monotonic()
        while True:
            now = time.monotonic()
            events = self.since(since)
            if events and now - events[-1][0] >= quiet:
                return True
            if not events and now - start >= first:
                return False
            if now - start >= most:
                return bool(events)
            time.sleep(0.005)

    def summary(self, since: float) -> str:
        counts: dict[str, int] = {}
        for _when, event, _hwnd in self.since(since):
            name = EVENT_NAMES.get(event, "other")
            counts[name] = counts.get(name, 0) + 1
        order = ("window to front", "created", "shown", "hidden", "removed", "focus moved", "value changed",
                 "name changed", "state changed", "selection", "moved or resized", "reordered")
        return ", ".join(f"{k} x{counts[k]}" for k in order if k in counts)
