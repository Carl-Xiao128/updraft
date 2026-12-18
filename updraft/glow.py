"""A soft glow around the edge of the screen while Updraft listens or works.

Four thin click-through windows (top, right, bottom, left), each painted with
real per-pixel transparency so the light fades smoothly into the desktop. The
colours travel around the screen; red while listening (brighter as you speak),
multi-colour while working, a green or red flash at the end. Hidden from
screen capture. Everything runs on the Tk thread.
"""
from __future__ import annotations

import ctypes
import math
import os
import time
import tkinter as tk
from ctypes import wintypes as wt

import numpy as np

THICK = 120                    # how far the glow reaches into the screen, in pixels
FPS = 15
WORK = [(57, 208, 184), (122, 162, 255), (179, 127, 235), (255, 122, 182), (255, 196, 96), (57, 208, 184)]
HEAR = [(255, 70, 90), (255, 122, 182), (255, 150, 90), (255, 70, 90)]
GOOD = [(82, 220, 110), (57, 208, 184), (82, 220, 110)]
BAD = [(255, 70, 70), (255, 140, 60), (255, 70, 70)]

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


user32.GetParent.argtypes = (wt.HWND,)
user32.GetParent.restype = wt.HWND
user32.GetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int)
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.SetWindowDisplayAffinity.argtypes = (wt.HWND, wt.DWORD)
user32.GetDC.argtypes = (wt.HWND,)
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = (wt.HWND, wt.HDC)
user32.UpdateLayeredWindow.argtypes = (wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                       wt.HDC, ctypes.POINTER(wt.POINT), wt.DWORD,
                                       ctypes.POINTER(BLENDFUNCTION), wt.DWORD)
user32.UpdateLayeredWindow.restype = wt.BOOL
gdi32.CreateCompatibleDC.argtypes = (wt.HDC,)
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateDIBSection.argtypes = (wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p),
                                   wt.HANDLE, wt.DWORD)
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = (wt.HDC, wt.HGDIOBJ)
gdi32.SelectObject.restype = wt.HGDIOBJ


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HANDLE),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HANDLE), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


user32.DefWindowProcW.argtypes = (wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.argtypes = (wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HANDLE, wt.HINSTANCE, ctypes.c_void_p)
user32.CreateWindowExW.restype = wt.HWND
user32.ShowWindow.argtypes = (wt.HWND, ctypes.c_int)
_proc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))
_registered = []


def _window_class() -> str:
    if not _registered:
        wc = WNDCLASSW()
        wc.lpfnWndProc = _proc
        wc.lpszClassName = "UpdraftGlow"
        user32.RegisterClassW(ctypes.byref(wc))
        _registered.append(wc)
    return "UpdraftGlow"


def _lut(stops, n: int, repeat: int = 2) -> np.ndarray:
    """n colours going round the stops `repeat` times (float32, RGB)."""
    a = np.array(stops, dtype="float32")
    t = np.linspace(0, (len(stops) - 1) * repeat, n, endpoint=False) % (len(stops) - 1)
    i = t.astype(int)
    f = (t - i)[:, None]
    return a[i] * (1 - f) + a[i + 1] * f


class _Strip:
    """One edge: a layered window plus the bitmap it shows."""

    def __init__(self, root, x, y, w, h, alpha: np.ndarray, index: np.ndarray, along_x: bool):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.alpha = alpha.astype("float32")            # (h, w) 0..1
        self.index = index.astype(np.int64)             # position along the screen's perimeter
        self.along_x = along_x
        # A plain window of our own: Tk's windows own their drawing surface, which
        # per-pixel transparency does not allow.
        # layered + click-through + no taskbar button + never focused + always on top
        self.hwnd = user32.CreateWindowExW(0x80000 | 0x20 | 0x80 | 0x08000000 | 0x8, _window_class(),
                                           "Updraft glow", 0x80000000, x, y, w, h, None, None, None, None)
        if not self.hwnd:
            raise OSError("could not create the glow window")
        if not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
            user32.SetWindowDisplayAffinity(self.hwnd, 0x11)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        screen = user32.GetDC(None)
        self.dc = gdi32.CreateCompatibleDC(screen)
        self.bmp = gdi32.CreateDIBSection(screen, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        user32.ReleaseDC(None, screen)
        gdi32.SelectObject(self.dc, self.bmp)
        self.pixels = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_ubyte)), shape=(h, w, 4))
        self.shown = False

    def paint(self, lut: np.ndarray, phase: int, strength: float) -> None:
        colours = lut[(self.index + phase) % len(lut)]                  # (n, 3) RGB
        row = colours[None, :, :] if self.along_x else colours[:, None, :]
        a = self.alpha * strength
        rgb = row * a[:, :, None]                                       # premultiplied
        px = self.pixels
        px[:, :, 0] = rgb[:, :, 2]
        px[:, :, 1] = rgb[:, :, 1]
        px[:, :, 2] = rgb[:, :, 0]
        px[:, :, 3] = a * 255
        blend = BLENDFUNCTION(0, 0, 255, 1)
        user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(wt.POINT(self.x, self.y)),
                                   ctypes.byref(wt.SIZE(self.w, self.h)), self.dc,
                                   ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), 2)
        if not self.shown:
            user32.ShowWindow(self.hwnd, 4)          # show without taking the focus
            self.shown = True

    def hide(self) -> None:
        if self.shown:
            user32.ShowWindow(self.hwnd, 0)
            self.shown = False


class Glow:
    def __init__(self, root: tk.Tk, w: int, h: int) -> None:
        self.w, self.h = w, h
        self.level_fn = None
        self.state = "off"             # off | hear | work | good | bad
        self._since = 0.0
        self._strength = 0.0
        self._level = 0.0
        self._last = 0.0
        self.perimeter = 2 * (w + h)
        self._luts = {"hear": _lut(HEAR, self.perimeter, 3), "work": _lut(WORK, self.perimeter, 2),
                      "good": _lut(GOOD, self.perimeter, 2), "bad": _lut(BAD, self.perimeter, 2)}
        d = np.arange(THICK, dtype="float32")
        fall = 0.50 * np.exp(-d / 34.0) + 0.45 * np.exp(-d / 5.0)        # soft halo + bright rim
        fall *= np.clip((THICK - d) / 40.0, 0, 1)                        # reach zero at the inner edge
        xs, ys = np.arange(w), np.arange(h)
        # the long edges soften towards the corners so the overlap with the side strips is not a hot spot
        ends_x = np.clip(np.minimum(xs, w - 1 - xs) / THICK, 0, 1) * 0.35 + 0.65
        ends_y = np.clip(np.minimum(ys, h - 1 - ys) / THICK, 0, 1) * 0.35 + 0.65
        top = fall[:, None] * ends_x[None, :]
        left = fall[None, :] * ends_y[:, None]
        self.strips = [
            _Strip(root, 0, 0, w, THICK, top, xs, True),
            _Strip(root, w - THICK, 0, THICK, h, left[:, ::-1], w + ys, False),
            _Strip(root, 0, h - THICK, w, THICK, top[::-1, :], w + h + (w - 1 - xs), True),
            _Strip(root, 0, 0, THICK, h, left, 2 * w + h + (h - 1 - ys), False),
        ]

    def set(self, state: str) -> None:
        if state != self.state:
            self.state, self._since = state, time.monotonic()

    def tick(self) -> None:
        now = time.monotonic()
        if now - self._last < 1.0 / FPS:
            return
        dt, self._last = min(0.2, now - self._last), now
        age = now - self._since
        if self.state in ("good", "bad"):
            target = max(0.0, 1.0 - age / 1.8)            # a flash that fades
            if target <= 0:
                self.state = "off"
        elif self.state == "off":
            target = 0.0
        else:
            target = 0.80 + 0.12 * math.sin(now * 2.4)    # slow breathing
        if self.state == "hear" and self.level_fn:
            try:
                raw = min(1.0, (float(self.level_fn()) * 6) ** 0.6)
            except Exception:
                raw = 0.0
            self._level += (raw - self._level) * min(1.0, dt * 14)
            target = 0.55 + 0.45 * self._level
        self._strength += (target - self._strength) * min(1.0, dt * 7)
        if self._strength < 0.02 and target == 0.0:
            self._strength = 0.0
            for s in self.strips:
                s.hide()
            return
        lut = self._luts[self.state if self.state in self._luts else "work"]
        phase = int(now * (520 if self.state == "hear" else 900)) % self.perimeter
        for s in self.strips:
            s.paint(lut, phase, self._strength)
