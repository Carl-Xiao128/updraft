"""The voice capsule at the bottom of the screen.

A small rounded window that rises when Updraft listens or works. While you
speak it shows the live spectrum of your voice; afterwards the recognised
words, then what Updraft is doing, then the outcome. Click-through, hidden
from screen capture, runs on the Tk thread.
"""
from __future__ import annotations

from .i18n import L  # noqa: E402

import ctypes
import math
import os
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes as wt

H = 76
BARS = 40
BG = "#0e1016"
CN = "Microsoft YaHei UI"
TEXT, DIM = "#eef0f5", "#8f98ad"
COLOUR = {"listening": "#ff5c7a", "thinking": "#7aa2ff", "working": "#39d0b8",
          "paused": "#ffb000", "error": "#ff5c5c", "done": "#52c41a"}


def _word(state: str) -> str:
    return {"listening": L("正在听", "Listening"), "thinking": L("思考中", "Thinking"),
            "working": L("执行中", "Working"), "paused": L("等待你", "Waiting for you"),
            "error": L("出错了", "Problem"), "done": L("完成", "Done")}.get(state, state)
SPECTRUM = [(57, 208, 184), (122, 162, 255), (179, 127, 235), (255, 122, 182)]

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetParent.argtypes = (wt.HWND,)
user32.GetParent.restype = wt.HWND
user32.GetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int)
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.SetWindowDisplayAffinity.argtypes = (wt.HWND, wt.DWORD)


def _mix(stops, t: float) -> str:
    t = max(0.0, min(0.9999, t)) * (len(stops) - 1)
    i = int(t)
    f = t - i
    r, g, b = (int(stops[i][k] * (1 - f) + stops[i + 1][k] * f) for k in range(3))
    return f"#{r:02x}{g:02x}{b:02x}"


def _dim(colour: str, k: float) -> str:
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return f"#{int(r * k):02x}{int(g * k):02x}{int(b * k):02x}"


class Capsule:
    def __init__(self, root: tk.Tk, screen_w: int, screen_h: int) -> None:
        self.sw, self.sh = screen_w, screen_h
        self.spectrum_fn = None        # () -> BARS values 0..1 while listening
        self.state, self.text = "idle", ""
        self.width = 560
        self._since = self._shown_at = 0.0
        self._hide_at = self._fading_from = 0.0
        self._visible = False
        self._placed = (0, 0, 0, -1.0)
        self._bars = [0.0] * BARS
        self._typed = 0
        self.f_word = tkfont.Font(family=CN, size=12, weight="bold")
        self.f_text = tkfont.Font(family=CN, size=12)
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BG)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.0)
        self.maxw = min(980, screen_w - 200)
        self.cv = tk.Canvas(self.win, width=self.maxw, height=H, bg=BG, highlightthickness=0)
        self.cv.pack()
        self._image()
        self.win.geometry(f"{self.width}x{H}+{(screen_w - self.width) // 2}+{screen_h}")
        self.win.deiconify()
        self.win.update_idletasks()
        hwnd = user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
        ex = user32.GetWindowLongPtrW(hwnd, -20)
        user32.SetWindowLongPtrW(hwnd, -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000)
        if not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
            user32.SetWindowDisplayAffinity(hwnd, 0x11)
        try:
            dwm = ctypes.WinDLL("dwmapi")
            dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 33, ctypes.byref(ctypes.c_int(2)), 4)
            dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 34, ctypes.byref(ctypes.c_int(0x00453A33)), 4)
        except Exception:
            pass
        self.win.withdraw()

    def _image(self) -> None:
        self._bg = None
        try:
            import numpy as np
            from PIL import Image, ImageTk
            y, x = np.mgrid[0:H, 0:self.maxw].astype("float32")
            img = np.broadcast_to(np.array([15, 17, 24], dtype="float32"), (H, self.maxw, 3)).copy()
            for cx, cy, rad, col in ((30, 38, 260, (70, 95, 210)), (self.maxw * 0.5, 110, 420, (30, 140, 125))):
                d = np.sqrt((x - cx) ** 2 + ((y - cy) * 2.2) ** 2) / rad
                img += (np.clip(1 - d, 0, 1) ** 2)[..., None] * np.array(col, dtype="float32") * 0.45
            self._bg = ImageTk.PhotoImage(Image.fromarray(np.clip(img, 0, 255).astype("uint8")), master=self.win)
        except Exception:
            pass

    # ---------------------------------------------------------------- state

    def set(self, state: str, text: str = "") -> None:
        now = time.monotonic()
        text = " ".join(text.split())
        if state == "idle":
            if self._visible and not self._fading_from:
                self._fading_from = now
            self.state = "idle"
            return
        changed = state != self.state
        self.state, self.text = state, text
        if changed:
            self._since = now
            if state == "listening":
                self._bars = [0.0] * BARS
        self._typed = now
        self._hide_at = now + (7 if state in ("done", "error", "paused") else 180)
        self._fading_from = 0.0
        if not self._visible:
            self._visible, self._shown_at = True, now
            self.win.deiconify()
        self._layout()

    def _layout(self) -> None:
        cv = self.cv
        cv.delete("all")
        word, colour = _word(self.state), COLOUR.get(self.state, DIM)
        if self.state == "listening":
            self.width = 600
        else:
            room = self.maxw - 150
            text = self.text
            while text and self.f_text.measure(text) > room:
                text = text[:-1]
            if text != self.text:
                text = text[:-1] + "…"
            self._shown_text = text
            self.width = int(max(300, 96 + self.f_word.measure(word) + (26 + self.f_text.measure(text) if text else 0) + 30))
        if self._bg:
            cv.create_image(0, 0, image=self._bg, anchor="nw")
        cx, cy = 40, H // 2
        cv.create_oval(cx - 22, cy - 22, cx + 22, cy + 22, outline=_dim(colour, 0.45), width=2, tags="halo")
        cv.create_oval(cx - 13, cy - 13, cx + 13, cy + 13, fill=colour, outline="", tags="orb")
        if self.state in ("thinking", "working"):
            cv.create_arc(cx - 22, cy - 22, cx + 22, cy + 22, start=0, extent=90, style="arc", outline=colour,
                          width=3, tags="spin")
        mark = {"done": "✓", "error": "✕", "paused": "!"}.get(self.state)
        if mark:
            cv.create_text(cx, cy - 1, text=mark, font=("Segoe UI", 13, "bold"), fill=BG)
        if self.state == "listening":
            x0, x1 = 84, self.width - 96
            step = (x1 - x0) / (BARS - 1)
            for i in range(BARS):
                x = x0 + i * step
                cv.create_line(x, cy - 2, x, cy + 2, fill=_mix(SPECTRUM, i / BARS), width=6, capstyle="round",
                               tags=f"b{i}")
            self._bar_x = (x0, step)
            cv.create_text(self.width - 26, cy - 9, text="0:00", font=("Consolas", 12, "bold"), fill=TEXT,
                           anchor="e", tags="timer")
            cv.create_text(self.width - 26, cy + 11, text=L("松开结束", "let go to finish"), font=(CN, 8), fill=DIM, anchor="e")
        else:
            x = 78
            cv.create_text(x, cy, text=word, font=self.f_word, fill=colour, anchor="w")
            x += self.f_word.measure(word) + 14
            if self._shown_text:
                cv.create_line(x, cy - 9, x, cy + 9, fill="#2f3650")
                cv.create_text(x + 12, cy, text=self._shown_text, font=self.f_text, fill=TEXT, anchor="w", tags="text")
        self._place()

    def _place(self) -> None:
        now = time.monotonic()
        t = min(1.0, (now - self._shown_at) / 0.24)
        ease = 1 - (1 - t) ** 3
        alpha = 0.96 * ease
        if self._fading_from:
            alpha *= max(0.0, 1 - (now - self._fading_from) / 0.35)
        x = (self.sw - self.width) // 2
        y = int(self.sh - 138 + 40 * (1 - ease))
        want = (x, y, self.width, round(alpha, 2))
        if want != self._placed:
            if want[:3] != self._placed[:3]:
                self.win.geometry(f"{self.width}x{H}+{x}+{y}")
            if want[3] != self._placed[3]:
                self.win.attributes("-alpha", want[3])
            self._placed = want
            self.win.update_idletasks()

    def tick(self) -> None:
        if not self._visible:
            return
        now = time.monotonic()
        if self._hide_at and now > self._hide_at and not self._fading_from:
            self._fading_from = now
        if self._fading_from and now - self._fading_from > 0.35:
            self._visible, self._fading_from, self.state = False, 0.0, "idle"
            self.win.withdraw()
            return
        self._place()
        cv = self.cv
        colour = COLOUR.get(self.state, DIM)
        cx, cy = 40, H // 2
        if self.state == "listening":
            values = None
            if self.spectrum_fn:
                try:
                    values = self.spectrum_fn()
                except Exception:
                    values = None
            x0, step = self._bar_x
            loud = 0.0
            for i in range(BARS):
                target = float(values[i]) if values is not None and i < len(values) else 0.0
                cur = self._bars[i]
                cur += (target - cur) * (0.55 if target > cur else 0.18)      # jump up, ease down
                self._bars[i] = cur
                loud = max(loud, cur)
                idle = 0.06 + 0.04 * math.sin(now * 3.2 + i * 0.45)           # a gentle ripple in silence
                h = 2 + 26 * max(cur, idle)
                x = x0 + i * step
                cv.coords(f"b{i}", x, cy - h, x, cy + h)
            r = 13 + 5 * loud
            cv.coords("orb", cx - r, cy - r, cx + r, cy + r)
            ring = 22 + 9 * loud
            cv.coords("halo", cx - ring, cy - ring, cx + ring, cy + ring)
            secs = int(now - self._since)
            cv.itemconfigure("timer", text=f"{secs // 60}:{secs % 60:02d}")
        elif self.state in ("thinking", "working"):
            cv.itemconfigure("spin", start=(-now * 300) % 360)
            beat = 0.5 + 0.5 * math.sin(now * 5)
            r = 11 + 2.5 * beat
            cv.coords("orb", cx - r, cy - r, cx + r, cy + r)
        else:
            grow = min(1.0, (now - self._since) / 0.25)
            ring = 16 + 8 * grow
            cv.coords("halo", cx - ring, cy - ring, cx + ring, cy + ring)
