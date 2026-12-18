"""The on-screen companion without a drawing of its own: everything the person
sees is drawn by the interface process (fx.py), and the main thread runs the
system's own event loop (`platform.system.loop`). This is the overlay on macOS,
where the menu bar icon needs that loop; `overlay.py` is the Windows one, which
can also draw with Tk when the interface process is missing.

Every public method may be called from any thread.
"""
from __future__ import annotations

import threading
import time

from .i18n import L
from .platform import system


class FxOverlay:
    root = None                       # no Tk here: the history window is the interface process's

    def __init__(self) -> None:
        self.fx = None
        self.fx_why = ""
        self.fx_note = None           # (seconds, why) -> None: the interface process came up, or did not
        self.spectrum_fn = None       # () -> the voice spectrum, for the listening capsule
        self.level_fn = None          # () -> microphone level
        self.edge_glow = True
        self.pointer_dot = False
        self.feed_seconds = 60.0
        self._fx_cfg = None
        self._on_text = None
        self.on_live = None           # (what) -> None: "stop" or "off" was pressed on the Live bar
        self.on_setup = None          # (message) -> None: a button of the setup window
        self._waiting: list[dict] = []          # what was to be shown before the process was up
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- the interface process

    def start_fx(self, log_path=None) -> bool:
        from .fxlink import Fx
        fx = Fx(log_path)
        fx.spectrum_fn = lambda: self.spectrum_fn() if self.spectrum_fn else []
        fx.level_fn = lambda: self.level_fn() if self.level_fn else 0.0
        fx.on_ask = self._asked
        fx.on_live = lambda what: self.on_live and self.on_live(what)
        fx.on_setup = lambda m: self.on_setup and self.on_setup(m)
        fx.on_ready = self._came_up
        if fx.start(wait=0):
            self.fx = fx
        self.fx_why = fx.why
        return self.fx is not None

    def _came_up(self, seconds: float, why: str) -> None:
        if self.fx_note:
            self.fx_note(seconds, why)
        with self._lock:
            waiting, self._waiting = self._waiting, []
        for message in waiting:
            self._send(**message)

    def _sync(self) -> None:
        from .i18n import language
        cfg = (language(), float(self.feed_seconds), bool(self.edge_glow))
        if self.fx and cfg != self._fx_cfg and self.fx.send(t="cfg", lang=cfg[0], panel_seconds=cfg[1], glow=cfg[2]):
            self._fx_cfg = cfg

    def _send(self, **message) -> bool:
        fx = self.fx
        if fx is None:
            return False
        if not fx.ready:
            if fx.alive:                         # still starting: show it when it is up
                with self._lock:
                    self._waiting = (self._waiting + [message])[-40:]
            return False
        self._sync()
        return fx.send(**message)

    def _ready(self, wait: float) -> bool:
        end = time.monotonic() + wait
        while self.fx and self.fx.alive and not self.fx.ready and time.monotonic() < end:
            time.sleep(0.05)
        return bool(self.fx and self.fx.ready)

    # ---------------------------------------------------------------- what the agent and the app call

    def live(self, on: bool, phase: str = "", mode: str = "") -> None:
        """Show or hide the Live bar, and what it says."""
        self._send(t="live", on=bool(on), phase=phase, mode=mode)

    def setup(self, **what) -> bool:
        """Show or update the setup window. False: there is no interface process to draw it."""
        self._sync() if self.fx and self.fx.ready else None
        return self._send(t="setup", **what)

    def status(self, state: str, text: str = "") -> None:
        text = " ".join(text.split())
        if self.fx and self.fx.ready:
            self._sync()
            self.fx.status(state, text)
        else:
            self._send(t="status", state=state, text=text)

    def target(self, x: int, y: int, label: str = "") -> None:
        if self.pointer_dot:
            self._send(t="dot", x=int(x), y=int(y), label=label)

    def say(self, text: str) -> None:
        self._send(t="say", text=text)

    def ink(self, kind: str, coords: tuple, label: str = "") -> None:
        self._send(t="ink", kind=kind, coords=[float(c) for c in coords], label=label)

    def clear(self) -> None:
        self._send(t="clear")

    def feed(self, kind: str, text: str = "") -> None:
        self._send(t="feed", kind=kind, text=text)

    def confirm(self, question: str, yes: str = "", no: str = "", timeout: float = 30.0, title: str = "") -> bool:
        """Blocks the calling thread until the person answers. No answer, or no window to ask in, means no."""
        yes, no = yes or L("允许", "Allow"), no or L("取消", "Cancel")
        if not self._ready(10.0):
            return False
        self._sync()
        answer = self.fx.confirm(question, yes, no, timeout, title or L("Updraft 需要你确认", "Updraft needs your OK"),
                                 L(f"%1 秒内不回答视为“{no}”。", f"No answer in %1 s counts as “{no}”."))
        return bool(answer)

    def ask_text(self, on_text) -> None:
        if not self._ready(5.0):
            return
        self._sync()
        self._on_text = on_text
        self.fx.send(t="ask", title=L("向 Updraft 提出请求", "Ask Updraft"),
                     prompt=L("想让 Updraft 做什么？", "What should Updraft do?"),
                     hint=L("Enter 发送  ·  Esc 关闭  ·  任何时候按两次 Esc 停止 Updraft",
                            "Enter to send  ·  Esc to close  ·  Esc twice stops Updraft anywhere"))

    def _asked(self, text: str) -> None:
        """Text typed into the ask box. Let the window that was in front take the focus back first."""
        on_text, self._on_text = self._on_text, None
        if on_text and text.strip():
            timer = threading.Timer(0.35, on_text, args=(text.strip(),))
            timer.daemon = True
            timer.start()

    def show_history(self) -> bool:
        return self._send(t="history")

    def history_changed(self) -> None:
        if self.fx and self.fx.ready:
            self.fx.send(t="history_changed")

    @staticmethod
    def bring_front(window) -> None: ...

    # ---------------------------------------------------------------- the main thread

    def call(self, fn) -> None:
        system.loop.call(fn)

    def run(self) -> None:
        system.loop.run()

    def quit(self) -> None:
        if self.fx:
            self.fx.stop()
        system.loop.stop()
