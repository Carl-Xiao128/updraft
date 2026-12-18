"""What every system's backend shares: the element the agent names, the rules
of the keyboard watch, and the record of what changed. Nothing here calls a
system library, so it imports everywhere and the unit tests can use it.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass


class Unsupported(OSError):
    """This system has no backend yet, or the backend cannot do this."""


# ---------------------------------------------------------------- elements

@dataclass
class Element:
    id: int
    type: str
    name: str
    left: int
    top: int
    right: int
    bottom: int
    password: bool = False
    control: object = None

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    @property
    def kind(self) -> str:
        return self.type.removesuffix("Control")


def describe(elements: list[Element], frame) -> str:
    """The element list as the model reads it, in screenshot pixels."""
    from ..safety import clean
    lines = []
    for e in elements:
        cx, cy = e.center
        if not frame.contains_screen(cx, cy):
            continue
        ix, iy = frame.to_image(cx, cy)
        label = "(password field)" if e.password else f'"{clean(e.name)}"'
        lines.append(f"#{e.id} {e.kind} {label} at {ix},{iy}")
    return "\n".join(lines)


# ---------------------------------------------------------------- has the screen changed?

def sample_difference(a: bytes, b: bytes) -> float:
    """The share of cells, 0 to 1, that differ between two screen samples."""
    import numpy as np
    if a is None or b is None or len(a) != len(b):
        return 1.0
    x = np.frombuffer(a, dtype=np.uint32)
    return float(np.count_nonzero(x != np.frombuffer(b, dtype=np.uint32))) / max(1, len(x))


# ---------------------------------------------------------------- keys

class KeyEvents:
    """What the keyboard watch does with a key, whatever system delivered it.

    It reports: Esc pressed twice within a second, the talk key going down and
    up, the ask key, and that the user typed. A backend adds the listening and
    calls `_event(code, down)` for each key the person (not Updraft) pressed.
    """

    escape = -1                    # the backend's code for Esc

    def __init__(self, talk_vk: int, ask_vk: int, on_stop, on_talk, on_ask):
        self.talk_vk, self.ask_vk = talk_vk, ask_vk
        self.on_stop, self.on_talk, self.on_ask = on_stop, on_talk, on_ask
        self.last_user_key = 0.0
        self.alive = False
        self.on_note = None        # optional: called with a short text for the app log
        self._esc_at = 0.0
        self._talk_down = False
        self._noted = None

    def _notable(self, code: int) -> bool:
        """May this key be named in the app log? Modifier and function keys only, never letters or digits."""
        return False

    def _event(self, code: int, down: bool) -> None:
        now = time.monotonic()
        if self.on_note and down and self._notable(code) and code != self._noted:
            self._noted = code
            self._fire(self.on_note, f"key 0x{code:02X} down")
        if code == self.talk_vk:
            if down and not self._talk_down:
                self._talk_down = True
                self._fire(self.on_talk, True)
            elif not down and self._talk_down:
                self._talk_down = False
                self._fire(self.on_talk, False)
            return
        if not down:
            return
        if code == self.escape:
            if now - self._esc_at <= 1.0:
                self._esc_at = 0.0
                self._fire(self.on_stop)
            else:
                self._esc_at = now
            return
        if code == self.ask_vk:
            self._fire(self.on_ask)
            return
        self.last_user_key = now

    @staticmethod
    def _fire(fn, *args) -> None:
        # Never do work where the system delivers keys: slow listeners get dropped.
        threading.Thread(target=fn, args=args, daemon=True).start()


# ---------------------------------------------------------------- what changed? (system events)

class ChangeLog:
    """The record of what the system said changed, and the waiting built on it.
    A backend adds the listening and calls `_heard(event, window)`."""

    names: dict[int, str] = {}     # the backend's event codes, in words

    def __init__(self) -> None:
        self.alive = False
        self.ignore: set[int] = set()
        self._events: list[tuple[float, int, int]] = []     # (when, event, window)
        self._lock = threading.Lock()

    def _heard(self, event: int, window: int) -> None:
        with self._lock:
            self._events.append((time.monotonic(), int(event), int(window or 0)))
            if len(self._events) > 4000:
                del self._events[:2000]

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
        for _when, event, _window in self.since(since):
            name = self.names.get(event, "other")
            counts[name] = counts.get(name, 0) + 1
        order = ("window to front", "created", "shown", "hidden", "removed", "focus moved", "value changed",
                 "name changed", "state changed", "selection", "moved or resized", "reordered")
        return ", ".join(f"{k} x{counts[k]}" for k in order if k in counts)


# ---------------------------------------------------------------- the main thread

class QueueLoop:
    """A main-thread loop for a system whose interface needs none of its own: it runs what other
    threads hand it until told to stop."""

    def __init__(self) -> None:
        self._q: queue.Queue = queue.Queue()

    def run(self) -> None:
        while True:
            fn = self._q.get()
            if fn is None:
                return
            try:
                fn()
            except Exception:
                pass

    def call(self, fn) -> None:
        self._q.put(fn)

    def stop(self) -> None:
        self._q.put(None)
