"""The record panel at the right edge of the screen.

A small window of its own: rounded, slightly see-through, click-through and
hidden from screen capture. It slides in when you start talking, shows what
you said, each action and each reply as a timeline, and fades out a while
after the request ends. Runs entirely on the Tk thread.
"""
from __future__ import annotations

from .i18n import L  # noqa: E402

import ctypes
import math
import os
import time
import tkinter as tk
from ctypes import wintypes as wt

W = 470                      # panel width
TOP, MARGIN = 96, 18
BG = "#0e1016"
CN = "Microsoft YaHei UI"
MONO = "Consolas"
DIM, TEXT, LINE = "#7d8597", "#eef0f5", "#2a2e3a"
C_YOU, C_STEP, C_SAY, C_OK, C_BAD, C_WARN = "#7aa2ff", "#39d0b8", "#ffd666", "#52c41a", "#ff5c5c", "#ffb000"
MODE_COLOR = {"drive": C_STEP, "dry-run": "#9aa3b5", "guide": "#b37feb"}
ACCENT = [(57, 208, 184), (122, 162, 255), (179, 127, 235), (255, 122, 182), (57, 208, 184)]

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetParent.argtypes = (wt.HWND,)
user32.GetParent.restype = wt.HWND
user32.GetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int)
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.SetWindowDisplayAffinity.argtypes = (wt.HWND, wt.DWORD)


def _bad(outcome: str) -> bool:
    return outcome.lower().startswith(("refused", "error", "not understood", "you said no", "stopped"))


class Panel:
    def __init__(self, root: tk.Tk, screen_w: int, screen_h: int) -> None:
        self.root, self.sw, self.sh = root, screen_w, screen_h
        self.seconds = 60.0            # how long it stays after a request ends
        self.level_fn = None           # () -> microphone level 0..1 while listening
        self.entries: list[tuple[str, str]] = []
        self.mode = ""
        self.hearing = False
        self.ended = False
        self._t_start = self._t_end = 0.0
        self._shown_at = 0.0
        self._hide_at = 0.0
        self._fading_from = 0.0
        self._visible = False
        self._height = 120
        self._levels = [0.0] * 28
        self._placed = (0, 0, -1.0)
        self._topmost_at = 0.0

        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.configure(bg=BG)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.0)
        self.maxh = max(300, screen_h - TOP - 200)
        self.cv = tk.Canvas(self.win, width=W, height=self.maxh, bg=BG, highlightthickness=0)
        self.cv.pack()
        self._images()
        self.win.geometry(f"{W}x{self._height}+{self.sw}+{TOP}")
        self.win.deiconify()
        self.win.update_idletasks()
        hwnd = user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
        ex = user32.GetWindowLongPtrW(hwnd, -20)
        user32.SetWindowLongPtrW(hwnd, -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000)
        if not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
            user32.SetWindowDisplayAffinity(hwnd, 0x11)
        try:                              # Windows 11: real rounded corners and a thin border
            dwm = ctypes.WinDLL("dwmapi")
            dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 33, ctypes.byref(ctypes.c_int(2)), 4)
            dwm.DwmSetWindowAttribute(wt.HWND(hwnd), 34, ctypes.byref(ctypes.c_int(0x00453A33)), 4)
        except Exception:
            pass
        self.win.withdraw()

    # ---------------------------------------------------------------- pictures

    def _images(self) -> None:
        """A soft background glow and the moving accent strip. Plain colours if Pillow is missing."""
        self._bg = self._strip = None
        try:
            import numpy as np
            from PIL import Image, ImageTk
            h = self.maxh
            y, x = np.mgrid[0:h, 0:W].astype("float32")
            base = np.array([14, 16, 22], dtype="float32")
            img = np.broadcast_to(base, (h, W, 3)).copy()
            img += (1 - np.clip(y / 420, 0, 1))[..., None] * np.array([6, 7, 12], dtype="float32")
            for (cx, cy, rad, col) in ((W + 40, -30, 330, (60, 90, 190)), (-60, 40, 260, (30, 140, 125))):
                d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / rad
                img += (np.clip(1 - d, 0, 1) ** 2)[..., None] * np.array(col, dtype="float32") * 0.42
            self._bg = ImageTk.PhotoImage(Image.fromarray(np.clip(img, 0, 255).astype("uint8")), master=self.win)
            n = len(ACCENT) - 1
            t = np.linspace(0, n, W, endpoint=False)
            i = np.minimum(t.astype(int), n - 1)
            f = (t - i)[:, None]
            a = np.array(ACCENT, dtype="float32")
            row = a[i] * (1 - f) + a[i + 1] * f
            strip = np.tile(np.concatenate([row, row])[None, :, :], (3, 1, 1))
            self._strip = ImageTk.PhotoImage(Image.fromarray(strip.astype("uint8")), master=self.win)
        except Exception:
            pass

    # ---------------------------------------------------------------- events

    def feed(self, kind: str, text: str) -> None:
        now = time.monotonic()
        text = " ".join(text.split())
        fresh = kind == "hear" or (kind == "you" and not self.hearing)
        if fresh or self.ended:
            self.entries, self.ended, self.mode = [], False, ""
            self._t_start = now
        if kind == "hear":
            self.hearing = True
        elif kind == "you":
            self.hearing = False
            if text.startswith("[") and "]" in text:
                self.mode, text = text[1:text.index("]")], text[text.index("]") + 1:].strip()
            self.entries.append(("you", text))
            self._t_start = now
        elif kind == "result":
            self.hearing = False
            self.ended, self._t_end = True, now
            self.entries.append(("result", text))
        else:
            self.entries.append((kind, text))
        self._hide_at = now + (self.seconds if kind == "result" else 240)
        self._fading_from = 0.0
        if not self._visible:
            self._visible, self._shown_at = True, now
            self.win.deiconify()
        self._layout()

    def dismiss(self) -> None:
        if self._visible and not self._fading_from:
            self._fading_from = time.monotonic()

    # ---------------------------------------------------------------- drawing

    def _text(self, x, y, text, font, fill, width=None, tags="body"):
        item = self.cv.create_text(x, y, text=text, font=font, fill=fill, anchor="nw",
                                   width=width, tags=tags)
        return self.cv.bbox(item)[3]

    def _layout(self) -> None:
        cv = self.cv
        cv.delete("all")
        if self._bg:
            cv.create_image(0, 0, image=self._bg, anchor="nw")
        if self._strip:
            cv.create_image(0, 0, image=self._strip, anchor="nw", tags="strip")
        else:
            cv.create_rectangle(0, 0, W, 3, fill=C_YOU, outline="")
        # header
        cv.create_oval(20, 22, 32, 34, fill=C_STEP, outline="", tags="pulse")
        cv.create_text(42, 28, text="U P D R A F T", font=("Segoe UI", 9, "bold"), fill="#aab2c5", anchor="w")
        if self.mode:
            col = MODE_COLOR.get(self.mode, DIM)
            label = self.mode.upper()
            cv.create_rectangle(150, 19, 150 + 12 + 8 * len(label), 37, outline=col, width=1)
            cv.create_text(156, 28, text=label, font=("Segoe UI", 8, "bold"), fill=col, anchor="w")
        cv.create_text(W - 20, 28, text="", font=(MONO, 10), fill=DIM, anchor="e", tags="timer")
        cv.create_line(20, 50, W - 20, 50, fill=LINE)

        y = 64
        entries = self.entries
        steps = [e for e in entries if e[0] == "step"]
        hidden = max(0, len(steps) - 9)
        skipped = 0
        x_node, x_text = 30, 52
        rail_top = y + 8
        last_node_y = rail_top
        if self.hearing:
            cv.create_text(x_text, y, text=L("正在听…  松开右 Ctrl 结束", "Listening…  let go of Right Ctrl to finish"), font=(CN, 11), fill=TEXT, anchor="nw")
            cv.create_oval(x_node - 5, y + 4, x_node + 5, y + 14, fill=C_BAD, outline="", tags="pulse2")
            y += 34
            self._bars_y = y + 26
            for i in range(len(self._levels)):
                x = x_text + i * 13
                cv.create_rectangle(x, self._bars_y - 2, x + 7, self._bars_y + 2, fill=C_BAD, outline="",
                                    tags=("bar", f"bar{i}"))
            y += 62
        for kind, text in entries:
            if kind == "step" and skipped < hidden:
                skipped += 1
                if skipped == 1:
                    y = self._text(x_text, y, L(f"… 前面还有 {hidden} 步", f"… {hidden} earlier steps"), (CN, 9), DIM) + 8
                continue
            if kind == "you":
                node = C_YOU
                bottom = self._text(x_text, y - 2, text or "…", (CN, 12, "bold"), TEXT, W - x_text - 24)
            elif kind == "step":
                cmd, _, outcome = text.partition(" -> ")
                node = C_BAD if _bad(outcome) else (C_WARN if "dry run" in outcome else C_STEP)
                if len(cmd) > 120:
                    cmd = cmd[:117] + "…"
                bottom = self._text(x_text, y, cmd, (MONO, 10), "#cfd6e4", W - x_text - 24)
                if outcome:
                    mark = "✕ " if node == C_BAD else ("○ " if node == C_WARN else "✓ ")
                    bottom = self._text(x_text, bottom + 1, mark + outcome[:160], (CN, 9), node if node != C_STEP else DIM,
                                        W - x_text - 24)
            elif kind == "say":
                node = C_SAY
                bottom = self._text(x_text, y - 1, text, (CN, 11), "#ffe9a8", W - x_text - 24)
            else:   # result
                ok = text.startswith("ok")
                node = C_OK if ok else C_BAD
                took = max(0.0, self._t_end - self._t_start)
                head = (L("✓ 完成", "✓ Done") if ok else L("✕ 未完成", "✕ Not finished")) + f"  ·  {took:.1f} " + L("秒", "s")
                bottom = self._text(x_text, y - 1, head, (CN, 10, "bold"), node)
                summary = text.split(": ", 1)[-1]
                if summary and not ok:
                    bottom = self._text(x_text, bottom + 2, summary[:220], (CN, 9), DIM, W - x_text - 24)
            r = 5 if kind != "step" else 3
            cy = y + 8
            cv.create_oval(x_node - r, cy - r, x_node + r, cy + r, fill=node, outline="", tags="node")
            last_node_y = cy
            y = bottom + (12 if kind != "step" else 8)
        if not self.ended and not self.hearing and entries:
            cv.create_text(x_text, y, text="", font=(CN, 10), fill=DIM, anchor="nw", tags="busy")
            cv.create_oval(x_node - 3, y + 5, x_node + 3, y + 11, outline=C_YOU, width=1, tags="node")
            last_node_y = y + 8
            y += 26
        if entries and last_node_y > rail_top:
            rail = cv.create_line(x_node, rail_top, x_node, last_node_y, fill=LINE, width=1)
            cv.tag_lower(rail, "node")
        self._height = int(min(self.maxh, y + 10))
        self._place()

    def _place(self) -> None:
        now = time.monotonic()
        t = min(1.0, (now - self._shown_at) / 0.26)
        ease = 1 - (1 - t) ** 3
        x = int(self.sw - (W + MARGIN) * ease)
        alpha = 0.95 * ease
        if self._fading_from:
            alpha *= max(0.0, 1 - (now - self._fading_from) / 0.5)
        want = (x, self._height, round(alpha, 2))
        if want != self._placed:          # window calls are slow: only when something moved
            if want[:2] != self._placed[:2]:
                self.win.geometry(f"{W}x{self._height}+{x}+{TOP}")
            if want[2] != self._placed[2]:
                self.win.attributes("-alpha", want[2])
            self._placed = want
            self.win.update_idletasks()   # a busy timer loop would otherwise starve the move

    def tick(self) -> None:
        """Called by the overlay's loop, about 25 to 60 times a second."""
        if not self._visible:
            return
        now = time.monotonic()
        if self._hide_at and now > self._hide_at and not self._fading_from:
            self._fading_from = now
        if self._fading_from and now - self._fading_from > 0.5:
            self._visible, self._fading_from = False, 0.0
            self.win.withdraw()
            return
        self._place()
        cv = self.cv
        active = not self.ended
        if self._strip and active:
            cv.coords("strip", -int((now * 140) % W), 0)
        beat = 0.5 + 0.5 * math.sin(now * (6.0 if active else 0.0))
        g = int(120 + 135 * beat) if active else 150
        cv.itemconfigure("pulse", fill=(f"#{int(g * 0.25):02x}{g:02x}{int(g * 0.85):02x}" if not self.hearing
                                        else f"#{g:02x}3a3a"))
        end = self._t_end if self.ended else now
        if self._t_start:
            cv.itemconfigure("timer", text=f"{max(0.0, end - self._t_start):.1f}s")
        if self.hearing:
            level = 0.0
            if self.level_fn:
                try:
                    level = float(self.level_fn())
                except Exception:
                    level = 0.0
            level = min(1.0, (level * 7) ** 0.7)
            self._levels = self._levels[1:] + [level]
            n = len(self._levels)
            for i, v in enumerate(self._levels):
                wob = 0.5 + 0.5 * math.sin(now * 9 + i * 0.7)
                hgt = 2 + 22 * v * (0.55 + 0.45 * wob)
                x = 52 + i * 13
                cv.coords(f"bar{i}", x, self._bars_y - hgt, x + 7, self._bars_y + hgt)
                c = int(110 + 145 * (i + 1) / n)
                cv.itemconfigure(f"bar{i}", fill=f"#{c:02x}{int(c * 0.36):02x}{int(c * 0.42):02x}")
        elif active:
            dots = "●" * (1 + int(now * 3) % 3)
            cv.itemconfigure("busy", text=L("思考中", "Thinking") + f" {dots}")
        if now - self._topmost_at > 1.0:
            self._topmost_at = now
            self.win.attributes("-topmost", True)
