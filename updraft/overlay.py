"""The on-screen companion: a click-through, always-on-top layer that shows
where Updraft is about to act, what it is doing, and what it says. It is
hidden from screen capture, so the model never sees it.

Tk runs on the main thread. Every public method may be called from any
thread; it only queues work for the Tk loop.
"""
from __future__ import annotations

from .i18n import L  # noqa: E402

import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes as wt

KEY = "#010203"            # the transparent colour
INK = "#ffb000"
STATE_COLOR = {"idle": "#8a8f98", "listening": "#ff4d4f", "thinking": "#7aa2ff",
               "working": "#39d0b8", "paused": "#ffb000", "error": "#ff4d4f", "done": "#52c41a"}
STATE_WORD = {"listening": "Listening", "thinking": "Thinking", "working": "Working",
              "paused": "Paused", "error": "Problem", "done": "Done", "idle": ""}
FONT = "Segoe UI"

# The drawing here is Windows only for now (docs/MACOS.md, step 5). Elsewhere the module still
# imports, so the app's shared code and its tests load; making an Overlay there fails.
user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None
if user32 is not None:
    user32.GetParent.argtypes = (wt.HWND,)
    user32.GetParent.restype = wt.HWND
    user32.GetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int)
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = (wt.HWND, ctypes.c_int, ctypes.c_ssize_t)
    user32.SetWindowDisplayAffinity.argtypes = (wt.HWND, wt.DWORD)
    user32.SetForegroundWindow.argtypes = (wt.HWND,)
    user32.GetForegroundWindow.restype = wt.HWND
    user32.AttachThreadInput.argtypes = (wt.DWORD, wt.DWORD, wt.BOOL)
    user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))


def _hwnd(widget) -> int:
    return user32.GetParent(widget.winfo_id()) or widget.winfo_id()


def _force_foreground(hwnd: int) -> None:
    """Windows only lets the foreground thread hand over focus; borrow its input queue."""
    fg = user32.GetForegroundWindow()
    me = ctypes.windll.kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    if other and other != me:
        user32.AttachThreadInput(other, me, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(other, me, False)
    else:
        user32.SetForegroundWindow(hwnd)


class Overlay:
    def __init__(self) -> None:
        if user32 is None:
            from .platform import Unsupported
            raise Unsupported(f"Updraft's on-screen interface is not built for this system yet ({sys.platform}).")
        self.q: queue.Queue = queue.Queue()
        from .fxlink import apply_capture_choice
        apply_capture_choice()                   # before any window is made: may they be in screenshots?
        front = user32.GetForegroundWindow()     # creating our window must not steal the focus
        self.root = tk.Tk()
        self.root.withdraw()
        self.w = user32.GetSystemMetrics(0)
        self.h = user32.GetSystemMetrics(1)
        r = self.root
        r.overrideredirect(True)
        r.geometry(f"{self.w}x{self.h}+0+0")
        r.configure(bg=KEY)
        r.attributes("-topmost", True)
        r.attributes("-transparentcolor", KEY)
        self.cv = tk.Canvas(r, width=self.w, height=self.h, bg=KEY, highlightthickness=0)
        self.cv.pack()
        r.deiconify()
        r.update_idletasks()
        hwnd = _hwnd(r)
        ex = user32.GetWindowLongPtrW(hwnd, -20)
        # layered + transparent to clicks + no taskbar button + never takes focus
        user32.SetWindowLongPtrW(hwnd, -20, ex | 0x80000 | 0x20 | 0x80 | 0x08000000)
        if not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
            user32.SetWindowDisplayAffinity(hwnd, 0x11)   # excluded from screen capture

        if front and user32.GetForegroundWindow() != front:
            user32.SetForegroundWindow(front)
        self._pos = (self.w // 2, self.h - 160)
        self._fly = None
        self._hide_status_at = 0.0
        self._hide_say_at = 0.0
        self._hide_ink_at = 0.0
        self._hide_dot_at = 0.0
        self._state = "idle"
        self._dialog = None
        self.fx = None                    # the animation process (fx.py); None: draw here instead
        self.panel = self.capsule = self.glow = None      # the built-in drawing, made only if needed
        self._fx_cfg = None
        self._fx_used = False
        self.fx_note = None            # (seconds, why) -> None: the animation process came up, or did not
        self.spectrum_fn = None           # () -> the voice spectrum, for the listening capsule
        self.edge_glow = True             # the light around the screen edge
        self.pointer_dot = False          # the dot that flies to where Updraft is about to act
        self.level_fn = None              # () -> microphone level, for the listening bars
        self.feed_seconds = 60.0          # how long the record panel stays after a request ends
        self.root.after(30, self._pump)

    def start_fx(self, log_path=None) -> bool:
        """Hand the capsule, panel and glow to the animation process. False: it could not start."""
        from .fxlink import Fx
        fx = Fx(log_path)
        fx.spectrum_fn = lambda: self.spectrum_fn() if self.spectrum_fn else []
        fx.level_fn = lambda: self.level_fn() if self.level_fn else 0.0
        fx.on_ask = self._asked
        fx.on_live = lambda what: getattr(self, "on_live", None) and self.on_live(what)
        fx.on_setup = lambda m: getattr(self, "on_setup", None) and self.on_setup(m)
        fx.on_ready = lambda seconds, why: self.fx_note and self.fx_note(seconds, why)
        if fx.start(wait=0):               # no waiting here: until it is up, the built-in drawing is used
            self.fx = fx
        self.fx_why = fx.why
        return self.fx is not None

    def _sync_fx(self) -> None:
        """Tell the animation process the language and settings, when they have changed."""
        from .i18n import language
        cfg = (language(), float(self.feed_seconds), bool(self.edge_glow))
        if self.fx and cfg != self._fx_cfg and self.fx.send(t="cfg", lang=cfg[0], panel_seconds=cfg[1], glow=cfg[2]):
            self._fx_cfg = cfg

    def _asked(self, text: str) -> None:
        """Text typed into the ask box. Let the window that was in front take the focus back first."""
        on_text, self._on_text = getattr(self, "_on_text", None), None
        if on_text and text.strip():
            timer = threading.Timer(0.35, on_text, args=(text.strip(),))
            timer.daemon = True
            timer.start()

    def setup(self, **what) -> bool:
        """Show or update the setup window (drawn by the animation process only)."""
        if self.fx and self.fx.ready:
            self._sync_fx()
            return bool(self.fx.send(t="setup", **what))
        return False

    def live(self, on: bool, phase: str = "", mode: str = "") -> None:
        """Show or hide the Live bar (drawn by the animation process only)."""
        if self.fx and self.fx.ready:
            self._sync_fx()
            self.fx.send(t="live", on=bool(on), phase=phase, mode=mode)

    def show_history(self) -> bool:
        """Open the history window in the animation process. False: it is not available."""
        self._sync_fx()
        return bool(self.fx and self.fx.send(t="history"))

    def history_changed(self) -> None:
        if self.fx:
            self.fx.send(t="history_changed")

    def _to_fx(self, send) -> bool:
        """Try the animation process; if it has gone, switch to the built-in drawing for good."""
        if self.fx is None:
            return False
        if not self.fx.ready and self.fx.alive:
            return False                   # still starting
        if not self._fx_used:
            self._fx_used = True
            if self.capsule is not None:   # something was drawn here while it was starting
                self.capsule.set("idle", "")
        self._sync_fx()
        if send(self.fx):
            return True
        self.fx.stop()
        self.fx = None
        return False

    def _builtin(self) -> None:
        if self.panel is not None:
            return
        from .panel import Panel
        self.panel = Panel(self.root, self.w, self.h)
        from .capsule import Capsule
        self.capsule = Capsule(self.root, self.w, self.h)
        self._builtin_glow()

    def _builtin_glow(self) -> None:
        try:
            from .glow import Glow
            self.glow = Glow(self.root, self.w, self.h)
        except Exception:
            self.glow = None

    # ---------------------------------------------------------------- thread-safe API

    def status(self, state: str, text: str = "") -> None:
        self.q.put(("status", state, text))

    def target(self, x: int, y: int, label: str = "") -> None:
        if self.pointer_dot:               # off unless asked for: `updraft set pointer_dot true`
            self.q.put(("target", x, y, label))

    def say(self, text: str) -> None:
        self.q.put(("say", text))

    def ink(self, kind: str, coords: tuple, label: str = "") -> None:
        self.q.put(("ink", kind, coords, label))

    def clear(self) -> None:
        self.q.put(("clear",))

    def confirm(self, question: str, yes: str = "", no: str = "",
                timeout: float = 30.0, title: str = "") -> bool:
        """Blocks the calling thread until the person answers. No answer means no."""
        yes, no = yes or L("允许", "Allow"), no or L("取消", "Cancel")
        title = title or L("Updraft 需要你确认", "Updraft needs your OK")
        if self.fx and self.fx.ready:
            self._sync_fx()
            answer = self.fx.confirm(question, yes, no, timeout, title,
                                     L(f"%1 秒内不回答视为“{no}”。", f"No answer in %1 s counts as “{no}”."))
            if answer is not None:
                return answer              # None: the window could not be shown; ask with the built-in one
        done, box = threading.Event(), {"ok": False}
        self.q.put(("confirm", question, yes, no, timeout, title, done, box))
        done.wait(timeout + 5)
        return box["ok"]

    def ask_text(self, on_text) -> None:
        if self.fx and self.fx.ready:
            self._sync_fx()
            self._on_text = on_text
            if self.fx.send(t="ask", title=L("向 Updraft 提出请求", "Ask Updraft"),
                            prompt=L("想让 Updraft 做什么？", "What should Updraft do?"),
                            hint=L("Enter 发送  ·  Esc 关闭  ·  任何时候按两次 Esc 停止 Updraft",
                                   "Enter to send  ·  Esc to close  ·  Esc twice stops Updraft anywhere")):
                return
        self.q.put(("ask_text", on_text))

    def feed(self, kind: str, text: str = "") -> None:
        """A line for the record panel at the right edge: hear | you | step | say | result."""
        self.q.put(("feed", kind, text))

    @staticmethod
    def bring_front(window) -> None:
        """Give one of our own windows the keyboard focus (Tk thread)."""
        window.update_idletasks()
        _force_foreground(_hwnd(window))
        window.focus_force()

    def call(self, fn) -> None:
        self.q.put(("call", fn))

    def quit(self) -> None:
        self.q.put(("quit",))

    def run(self) -> None:
        self.root.mainloop()

    # ---------------------------------------------------------------- Tk side

    def _pump(self) -> None:
        try:
            while True:
                item = self.q.get_nowait()
                getattr(self, "_on_" + item[0])(*item[1:])
        except queue.Empty:
            pass
        except tk.TclError:
            return
        now = time.monotonic()
        if self._fly:
            self._step_fly(now)
        if self._hide_status_at and now > self._hide_status_at:
            self.cv.delete("status")
            self._hide_status_at = 0.0
        if self._hide_say_at and now > self._hide_say_at:
            self.cv.delete("say")
            self._hide_say_at = 0.0
        if self._hide_ink_at and now > self._hide_ink_at:
            self.cv.delete("ink")
            self._hide_ink_at = 0.0
        if self.panel:
            self.panel.tick()
            self.capsule.tick()
        if self.glow:
            try:
                self.glow.level_fn = self.level_fn
                self.glow.tick()
            except Exception:
                self.glow = None
        if self._hide_dot_at and now > self._hide_dot_at:
            self.cv.delete("dot")
            self._hide_dot_at = 0.0
        if now - getattr(self, "_topmost_at", 0.0) > 0.5:
            self._topmost_at = now
            self.root.attributes("-topmost", True)
        busy = self._fly or (self.panel and (self.panel._visible or self.capsule._visible)) or (
            self.glow and self.glow.state != "off")
        self.root.after(16 if busy else 40, self._pump)

    def _on_quit(self) -> None:
        if self.fx:
            self.fx.stop()
        self.root.quit()

    def _on_call(self, fn) -> None:
        fn()

    def _pill(self, x1, y1, x2, y2, fill, tag) -> None:
        r = (y2 - y1) // 2
        self.cv.create_oval(x1, y1, x1 + 2 * r, y2, fill=fill, outline=fill, tags=tag)
        self.cv.create_oval(x2 - 2 * r, y1, x2, y2, fill=fill, outline=fill, tags=tag)
        self.cv.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline=fill, tags=tag)

    def _on_status(self, state: str, text: str) -> None:
        self._state = state
        if self._to_fx(lambda fx: fx.status(state, " ".join(text.split()))):
            return
        self._builtin()
        self.capsule.spectrum_fn = self.spectrum_fn
        self.capsule.set(state, text)
        if state == "idle":
            return
        self._draw_dot(*self._pos)
        if state in ("done", "error"):
            self._hide_dot_at = time.monotonic() + 4

    def _on_feed(self, kind: str, text: str) -> None:
        if self._to_fx(lambda fx: fx.send(t="feed", kind=kind, text=text)):
            return
        self._builtin()
        if kind == "cancel":               # a tap on the talk key: nothing was asked
            self.panel.dismiss()
            if self.glow:
                self.glow.set("off")
            return
        self.panel.seconds = self.feed_seconds
        self.panel.level_fn = self.level_fn
        self.panel.feed(kind, text)
        if self.glow and self.edge_glow:
            self.glow.set({"hear": "hear", "result": "good" if text.startswith("ok") else "bad"}.get(kind, "work"))

    def _on_target(self, x: int, y: int, label: str) -> None:
        if self._to_fx(lambda fx: fx.send(t="dot", x=int(x), y=int(y), label=label)):
            return
        self._fly = (self._pos, (int(x), int(y)), time.monotonic(), label)
        self._hide_dot_at = time.monotonic() + 30

    def _step_fly(self, now: float) -> None:
        (x0, y0), (x1, y1), t0, label = self._fly
        t = min(1.0, (now - t0) / 0.28)
        e = t * t * (3 - 2 * t)
        x, y = x0 + (x1 - x0) * e, y0 + (y1 - y0) * e
        self._pos = (int(x), int(y))
        self._draw_dot(x, y, label if t >= 1.0 else "")
        if t >= 1.0:
            self._fly = None

    def _draw_dot(self, x: float, y: float, label: str = "") -> None:
        self.cv.delete("dot")
        c = STATE_COLOR.get(self._state, "#39d0b8")
        self.cv.create_oval(x - 16, y - 16, x + 16, y + 16, outline=c, width=3, tags="dot")
        self.cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill=c, outline=c, tags="dot")
        if label:
            label = label if len(label) <= 40 else label[:39] + "…"
            tx, ty = x + 24, y + 22
            t = self.cv.create_text(tx + 8, ty + 4, text=label, font=(FONT, 10, "bold"),
                                    fill="#111318", anchor="nw", tags="dot")
            b = self.cv.bbox(t)
            bg = self.cv.create_rectangle(b[0] - 8, b[1] - 4, b[2] + 8, b[3] + 4, fill=c, outline=c, tags="dot")
            self.cv.tag_lower(bg, t)

    def _on_say(self, text: str) -> None:
        if self._to_fx(lambda fx: fx.send(t="say", text=text)):
            return
        self.cv.delete("say")
        text = text.strip()
        if not text:
            return
        width = min(720, self.w - 200)
        t = self.cv.create_text(self.w // 2, self.h - 130, text=text, font=(FONT, 14),
                                fill="#f2f3f5", width=width, anchor="s", justify="center", tags="say")
        b = self.cv.bbox(t)
        bg = self.cv.create_rectangle(b[0] - 18, b[1] - 12, b[2] + 18, b[3] + 12,
                                      fill="#23262d", outline="#3a3f4a", width=1, tags="say")
        self.cv.tag_lower(bg, t)
        self._hide_say_at = time.monotonic() + max(5.0, len(text) * 0.07)

    def _on_ink(self, kind: str, coords: tuple, label: str) -> None:
        if self._to_fx(lambda fx: fx.send(t="ink", kind=kind, coords=[float(c) for c in coords], label=label)):
            return
        cv = self.cv
        if kind == "box":
            x1, y1, x2, y2 = coords
            cv.create_rectangle(x1, y1, x2, y2, outline=INK, width=4, tags="ink")
            lx, ly = x1, y1 - 8
        elif kind == "arrow":
            x1, y1, x2, y2 = coords
            cv.create_line(x1, y1, x2, y2, fill=INK, width=5, arrow="last",
                           arrowshape=(22, 26, 9), tags="ink")
            lx, ly = x1, y1 - 8
        else:
            x, y = coords
            cv.create_oval(x - 30, y - 30, x + 30, y + 30, outline=INK, width=4, tags="ink")
            lx, ly = x + 36, y - 8
        if label:
            t = cv.create_text(lx + 8, ly, text=label, font=(FONT, 12, "bold"), fill="#111318",
                               anchor="sw", tags="ink", width=420)
            b = cv.bbox(t)
            if b[1] < 4:   # no room above: put it below
                cv.move(t, 0, 4 - b[1] + 40)
                b = cv.bbox(t)
            bg = cv.create_rectangle(b[0] - 8, b[1] - 4, b[2] + 8, b[3] + 4, fill=INK, outline=INK, tags="ink")
            cv.tag_lower(bg, t)
        self._hide_ink_at = time.monotonic() + 25

    def _on_clear(self) -> None:
        if self._to_fx(lambda fx: fx.send(t="clear")):
            return
        self.cv.delete("ink")
        self.cv.delete("say")

    # ---------------------------------------------------------------- dialogs

    def _toplevel(self, title: str) -> tk.Toplevel:
        if self._dialog is not None:
            try:
                self._dialog.destroy()
            except tk.TclError:
                pass
        d = tk.Toplevel(self.root)
        d.title(title)
        d.configure(bg="#1b1d22", padx=22, pady=18)
        d.attributes("-topmost", True)
        d.resizable(False, False)
        self._dialog = d
        return d

    def _place(self, d: tk.Toplevel) -> None:
        d.update_idletasks()
        x = (self.w - d.winfo_reqwidth()) // 2
        y = self.h - d.winfo_reqheight() - 220
        d.geometry(f"+{x}+{max(40, y)}")
        d.lift()
        d.update()
        try:
            _force_foreground(_hwnd(d))
        except Exception:
            pass

    def _on_confirm(self, question, yes, no, timeout, title, done, box) -> None:
        d = self._toplevel(title)
        tk.Label(d, text=question, font=(FONT, 12), fg="#f2f3f5", bg="#1b1d22",
                 wraplength=520, justify="left").pack(anchor="w")
        left = tk.Label(d, text="", font=(FONT, 9), fg="#8a8f98", bg="#1b1d22")
        left.pack(anchor="w", pady=(8, 0))
        row = tk.Frame(d, bg="#1b1d22")
        row.pack(anchor="e", pady=(14, 0))
        end = time.monotonic() + timeout

        def finish(ok: bool) -> None:
            if done.is_set():
                return
            box["ok"] = ok
            done.set()
            self._dialog = None
            try:
                d.destroy()
            except tk.TclError:
                pass

        def tick() -> None:
            if done.is_set():
                return
            remaining = int(end - time.monotonic())
            if remaining <= 0:
                finish(False)
                return
            left.configure(text=L(f"{remaining} 秒内不回答视为“{no}”。", f"No answer in {remaining} s counts as “{no}”."))
            d.after(500, tick)

        tk.Button(row, text=no, width=12, command=lambda: finish(False), font=(FONT, 10)).pack(side="left", padx=6)
        tk.Button(row, text=yes, width=12, command=lambda: finish(True), font=(FONT, 10, "bold"),
                  bg="#39d0b8", activebackground="#2fb8a2").pack(side="left")
        d.bind("<Escape>", lambda e: finish(False))
        d.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        self._place(d)
        tick()

    def _on_ask_text(self, on_text) -> None:
        d = self._toplevel(L("向 Updraft 提出请求", "Ask Updraft"))
        tk.Label(d, text=L("想让 Updraft 做什么？", "What should Updraft do?"), font=(FONT, 11), fg="#f2f3f5",
                 bg="#1b1d22").pack(anchor="w")
        e = tk.Entry(d, width=64, font=(FONT, 12), bg="#23262d", fg="#f2f3f5",
                     insertbackground="#f2f3f5", relief="flat")
        e.pack(pady=(10, 4), ipady=6)
        tk.Label(d, text=L("Enter 发送  ·  Esc 关闭  ·  任何时候按两次 Esc 停止 Updraft", "Enter to send  ·  Esc to close  ·  Esc twice stops Updraft anywhere"),
                 font=(FONT, 9), fg="#8a8f98", bg="#1b1d22").pack(anchor="w")

        def close() -> None:
            self._dialog = None
            try:
                d.destroy()
            except tk.TclError:
                pass

        def send(_evt=None) -> None:
            text = e.get().strip()
            close()
            if text:
                # let the window that was in front take focus back before acting
                self.root.after(350, lambda: threading.Thread(target=on_text, args=(text,), daemon=True).start())

        e.bind("<Return>", send)
        d.bind("<Escape>", lambda evt: close())
        d.protocol("WM_DELETE_WINDOW", close)
        self._place(d)
        e.focus_force()
