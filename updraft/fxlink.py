"""The app's side of the animation process (see fx.py): start it, talk to it, notice when it is gone."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time


class Fx:
    def __init__(self, log_path=None) -> None:
        self.proc = None
        self.log_path = log_path
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._listening = False
        self._answers: dict[int, bool] = {}
        self._answered = threading.Condition()
        self._next_id = 0
        self.why = ""                  # why it did not start, for the log
        self.ready = False             # its windows are up and it is taking messages
        self.on_ready = None           # (seconds, why) -> None: it came up, or was given up on (why set)
        self.on_ask = None             # (text) -> None: what was typed into the ask box
        self.on_live = None            # (what) -> None: a button on the Live bar: "stop" or "off"
        self.on_setup = None           # (message) -> None: a button of the setup window; may carry a typed key
        self.spectrum_fn = None        # () -> 40 values 0..1
        self.level_fn = None           # () -> microphone level 0..1

    def start(self, wait: float = 8.0, pump=None, give_up: float = 45.0) -> bool:
        """wait > 0: True once the window is up; False means use the built-in (slower) drawing instead.
        wait = 0: do not wait. True means it was launched; `ready` turns True when its windows are up
        (usually under a second, but Qt has been seen to take far longer to start on this PC right after
        another copy was stopped), and it is stopped if that takes longer than give_up seconds."""
        self._began = time.monotonic()
        try:
            log = open(self.log_path, "a", encoding="utf-8") if self.log_path else subprocess.DEVNULL
            # A packaged app has no `python` to run a module with: it starts itself again in "interface" mode.
            command = ([sys.executable, "--fx"] if getattr(sys, "frozen", False)
                       else [sys.executable, "-X", "utf8", "-m", "updraft.fx"])
            apply_capture_choice()                        # the interface process inherits it
            env = dict(os.environ)
            self.proc = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                stderr=log, text=True, encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))       # no console window
        except Exception as error:
            self.proc = None
            self.why = f"could not launch: {error!r}"
            return False
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._voice, daemon=True).start()
        if wait <= 0:
            threading.Thread(target=self._watch, args=(give_up,), daemon=True).start()
            return True
        end = time.monotonic() + wait
        while not self._ready.wait(0.02 if pump else wait) and pump and time.monotonic() < end:
            try:
                pump()
            except Exception:
                pass
        if not self._ready.is_set() or not self.alive:
            self.why = (f"ended with code {self.proc.poll()}" if not self.alive else f"not ready after {wait:.0f} s")
            self.stop()
            return False
        return True

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _read(self) -> None:
        try:
            for line in self.proc.stdout:
                if line.startswith("ready"):
                    self.ready = True
                    self._ready.set()
                elif line.startswith("{"):
                    try:
                        self._answer(json.loads(line))
                    except Exception:
                        pass
        except Exception:
            pass
        self.ready = False
        self._ready.set()              # the process ended: stop anyone waiting
        with self._answered:
            self._answered.notify_all()

    def _watch(self, give_up: float) -> None:
        if not self._ready.wait(give_up) or not self.alive:
            self.why = (f"ended with code {self.proc.poll()}" if self.proc and not self.alive
                        else f"not ready after {give_up:.0f} s")
            self.stop()
        if self.on_ready:
            self.on_ready(time.monotonic() - self._began, self.why)

    def _answer(self, m: dict) -> None:
        if m.get("t") == "confirm":
            with self._answered:
                self._answers[int(m.get("id", 0))] = bool(m.get("ok"))
                self._answered.notify_all()
        elif m.get("t") == "ask" and self.on_ask:
            self.on_ask(str(m.get("text", "")))
        elif m.get("t") == "live_button" and self.on_live:
            self.on_live(str(m.get("what", "")))
        elif m.get("t") == "setup" and self.on_setup:
            self.on_setup(m)

    def confirm(self, question: str, yes: str, no: str, timeout: float, title: str, note: str) -> bool | None:
        """The person's answer; False if they do not answer in time; None if the window could not be shown."""
        with self._answered:
            self._next_id += 1
            request = self._next_id
        if not self.send(t="confirm", id=request, question=question, yes=yes, no=no, timeout=timeout,
                         title=title, note=note):
            return None
        end = time.monotonic() + timeout + 5
        with self._answered:
            while request not in self._answers:
                if not self.alive:
                    return None
                left = end - time.monotonic()
                if left <= 0:
                    return False
                self._answered.wait(min(left, 0.5))
            return self._answers.pop(request)

    def send(self, **message) -> bool:
        if not self.alive or not self.ready:
            return False
        try:
            with self._lock:
                self.proc.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
                self.proc.stdin.flush()
            return True
        except Exception:
            return False

    def status(self, state: str, text: str) -> bool:
        self._listening = state == "listening"
        return self.send(t="status", state=state, text=text)

    def _voice(self) -> None:
        """While listening, pass the voice spectrum along about 40 times a second."""
        while self.proc is not None and self.proc.poll() is None:
            if not self._listening:
                time.sleep(0.03)
                continue
            try:
                values = [round(float(v), 3) for v in self.spectrum_fn()] if self.spectrum_fn else []
                level = float(self.level_fn()) if self.level_fn else 0.0
            except Exception:
                values, level = [], 0.0
            self.send(t="spec", v=values, level=round(level, 4))
            time.sleep(0.025)

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()         # the process ends when its input closes
            proc.wait(2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def apply_capture_choice() -> bool:
    """Record for this process, and the ones it starts, whether Updraft's windows may be in screen captures.
    The windows read it when they are made; on Windows the pictures for the model read it too."""
    shows = shows_in_screenshots()
    if shows:
        os.environ["UPDRAFT_OVERLAY_CAPTURE"] = "1"
    else:
        os.environ.pop("UPDRAFT_OVERLAY_CAPTURE", None)
    return shows


def shows_in_screenshots() -> bool:
    """May Updraft's windows appear in screen captures? Only where the pictures Updraft itself takes for
    the model can leave them out (macOS) or cover them (Windows), and unless the person asked for them
    hidden (`hide_from_capture`)."""
    try:
        from . import config
        from .platform import system
        return not config.load().get("hide_from_capture", False) and system.can_leave_out_own_windows()
    except Exception:
        return False
