"""The loop: look at the screen, ask the model for command lines, pass each
through the safety gate, run it, look again."""
from __future__ import annotations

from .i18n import L  # noqa: E402

import json
import threading
import time
from dataclasses import dataclass, field

from . import config, instant, safety
from .grammar import Action, LineSplitter, ParseError, parse_line
from .providers import SYSTEM, Provider, ProviderError
from .safety import ALLOW, CONFIRM, Context

TAKEOVER_PX = 60


class NullUI:
    def status(self, state: str, text: str = "") -> None: ...
    def target(self, x: int, y: int, label: str = "") -> None: ...
    def say(self, text: str) -> None: ...
    def ink(self, kind: str, coords: tuple, label: str = "") -> None: ...
    def clear(self) -> None: ...


@dataclass
class Result:
    ok: bool
    summary: str
    steps: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    stopped: str = ""          # "", "user", "takeover", "denied", "error", "limit"


class Stop(Exception):
    def __init__(self, why: str, message: str):
        super().__init__(message)
        self.why = why


class Agent:
    def __init__(self, cfg: dict, desktop, provider: Provider, ui=None,
                 confirm=None, consent=None, watch=None, log_dir=None, history=None, on_event=None):
        self.on_event = on_event          # (kind, text) for a live transcript: you | step | say | result
        self.cfg = cfg
        self.history = history or []      # earlier (request, outcome) pairs of this session
        self.desktop = desktop
        self.provider = provider
        self.ui = ui or NullUI()
        self.confirm = confirm            # (reason) -> bool
        self.consent = consent            # (recipient) -> bool
        self.watch = watch                # has .last_user_key (monotonic seconds)
        self.log_dir = log_dir
        self.stop_event = threading.Event()
        self.busy = False
        self._expect_pointer: tuple[int, int] | None = None
        self._acting_since = 0.0

    # ---------------------------------------------------------------- public

    def stop(self) -> None:
        self.stop_event.set()

    def run(self, request: str) -> Result:
        self.stop_event.clear()
        self.busy = True
        self._expect_pointer = None
        self._acting_since = 0.0
        self._steps: list[str] = []
        self._said: list[str] = []
        self._summary = ""
        self._problems = 0
        self._t0 = time.monotonic()
        self._emit("you", f"[{self.cfg.get('mode', 'dry-run')}] {request.strip()}")
        try:
            res = self._run(request.strip())
        except Stop as s:
            res = Result(False, str(s), self._steps, self._said, s.why)
        except ProviderError as e:
            res = Result(False, str(e), self._steps, self._said, "error")
        except Exception as e:  # never let a task take the app down
            res = Result(False, safety.scrub(f"{type(e).__name__}: {e}"), self._steps, self._said, "error")
        finally:
            self.busy = False
        state = "done" if res.ok else ("paused" if res.stopped in ("user", "takeover") else "error")
        self.ui.status(state, res.summary)
        self._emit("result", ("ok" if res.ok else f"stopped ({res.stopped or 'problem'})") + f": {res.summary}")
        self._log({"event": "result", "ok": res.ok, "stopped": res.stopped,
                   "steps": len(res.steps), "seconds": round(time.monotonic() - self._t0, 3)})
        return res

    # ---------------------------------------------------------------- live mode

    def view(self, tier: str = "standard"):
        """Look at the screen and remember what was seen: `lines` acts on exactly this picture
        and element list, so a number or position the model was given means the same thing here."""
        frame = self.desktop.frame(tier)
        elements = self.desktop.elements()
        self._view = (frame, elements)
        self._seen = self._fingerprint()
        return frame, elements

    def lines(self, lines: list[str], request: str) -> tuple[list[str], str]:
        """Run command lines for a live session, each through the safety gate, against the last
        `view`. `request` is what the person said, in their words: the gate uses it to tell what
        they named. Returns (what happened to each line, why it stopped or '')."""
        self.stop_event.clear()
        self.busy = True
        self._expect_pointer = None
        self._acting_since = 0.0
        self._steps, self._said, self._summary, self._problems = [], [], "", 0
        self._t0 = time.monotonic()
        self._request = request.strip()
        mode = self.cfg.get("mode", "dry-run")
        frame, elements = getattr(self, "_view", None) or self.view()
        stopped = ""
        try:
            acted = False
            for line in lines:
                outcome = self._do_line(line, frame, elements, mode)
                acted = acted or outcome == "acted"
                if outcome in ("refused", "error", "done"):
                    break
            if acted and mode != "dry-run":
                self._settle_seen(0.6)
        except Stop as s:
            stopped = f"{s.why}: {s}"
        except Exception as e:  # never let a line take the session down
            stopped = "error: " + safety.scrub(f"{type(e).__name__}: {e}")
        finally:
            self.busy = False
            self._view = None          # the screen has moved on: the next lines need a fresh look
        return list(self._steps), stopped

    # ---------------------------------------------------------------- loop

    def _run(self, request: str) -> Result:
        if not request:
            return Result(False, "Nothing was asked.", stopped="error")
        mode = self.cfg.get("mode", "dry-run")
        self._log({"event": "request", "mode": mode, "provider": self.provider.name,
                   "chars": len(request)})

        self._request = request
        lines = instant.match(request, time.monotonic())
        if lines is not None and any(
                l.startswith("open ") and self.desktop.resolve_open(parse_line(l).text, exact=True) is None
                for l in lines):
            lines = None      # not exactly an app, folder or address: let the model work it out
        if lines is not None:
            self.ui.status("working", request)
            frame = self.desktop.frame("standard")   # local only: nothing is sent
            px, py = frame.to_image(*self.desktop.pointer())
            for line in lines:
                self._do_line(line.replace("@pointer", f"{px} {py}"), frame, [], mode)
            if self._problems:
                return Result(False, "; ".join(self._steps), self._steps, self._said, "denied")
            tail = " (dry run: nothing was pressed)" if mode == "dry-run" else ""
            return Result(True, "; ".join(self._steps) + tail, self._steps, self._said)

        who = self.provider.recipient
        if who and who not in self.cfg.get("consent", []):
            self.ui.status("paused", f"Waiting for your OK to share the screen with {who}")
            before = self.desktop.foreground().get("hwnd")
            if not (self.consent and self.consent(who)):
                raise Stop("denied", f"Not started: you have not agreed to share your screen with {who}.")
            self._return_front(before)
            self.cfg.setdefault("consent", []).append(who)
            config.save(self.cfg)

        empty_turns = 0
        refusals = 0
        for step in range(int(self.cfg.get("max_steps", 25))):
            self._check_stop()
            self.ui.status("thinking", request)
            t_look = time.monotonic()
            frame = self.desktop.frame(self.provider.tier)
            elements = self.desktop.elements()
            self._seen = self._fingerprint()
            prompt = self._prompt(request, mode, frame, elements)
            t_ask = time.monotonic()

            acted = finished = any_line = False
            said_before, problems_before = len(self._said), self._problems
            first_line_at = None
            splitter = LineSplitter()
            stream = self.provider.stream(SYSTEM, prompt, frame.jpeg_b64())
            try:
                for chunk in stream:
                    self._check_stop()
                    pending = splitter.feed(chunk)
                    for line in pending:
                        first_line_at = first_line_at or time.monotonic()
                        outcome = self._do_line(line, frame, elements, mode)
                        any_line = any_line or outcome != "skip"
                        if outcome == "done":
                            finished = True
                        elif outcome == "acted":
                            if not acted and mode != "dry-run":
                                self._warm_next()      # another round is likely: start its program now
                            acted = True
                        elif outcome == "refused":
                            refusals += 1
                        if outcome in ("done", "refused", "error"):
                            break
                    else:
                        continue
                    break
                else:
                    for line in splitter.flush():
                        outcome = self._do_line(line, frame, elements, mode)
                        any_line = any_line or outcome != "skip"
                        finished = finished or outcome == "done"
                        acted = acted or outcome == "acted"
                        refusals += outcome == "refused"
            finally:
                close = getattr(stream, "close", None)
                if close:
                    close()
            self._log({"event": "turn", "step": step, "elements": len(elements),
                       "look_ms": int((t_ask - t_look) * 1000),
                       "first_line_ms": int(((first_line_at or time.monotonic()) - t_ask) * 1000),
                       "turn_ms": int((time.monotonic() - t_look) * 1000)})

            if finished:
                return Result(True, self._summary or "Done.", self._steps, self._said)
            if acted and mode != "dry-run":
                self._warm_next()
            if refusals >= 3:
                raise Stop("denied", "Stopped: the safety gate refused three steps.")
            if mode == "dry-run":
                return Result(True, f"Dry run: planned {len(self._steps)} step(s), pressed nothing. "
                              "Switch to Drive to let it act.", self._steps, self._said)
            if not acted and len(self._said) > said_before and self._problems == problems_before:
                return Result(True, self._said[-1], self._steps, self._said)   # it answered
            empty_turns = 0 if any_line else empty_turns + 1
            if empty_turns >= 2:
                if self._said:
                    return Result(True, self._said[-1], self._steps, self._said)
                raise Stop("error", "The model gave no usable steps.")
            if acted:
                self._settle_seen(0.6)
            else:
                self._settle(0.2)
        raise Stop("limit", f"Stopped after {self.cfg.get('max_steps', 25)} rounds without finishing.")

    _summary = ""

    def _prompt(self, request, mode, frame, elements) -> str:
        from .platform import describe
        fg = self.desktop.foreground()
        px, py = frame.to_image(*self.desktop.pointer())
        w, h = frame.size
        log = "\n".join(self._steps[-40:]) or "(nothing yet)"
        listing = describe(elements, frame) or "(none found; use coordinates)"
        earlier = "".join(
            f'- asked: "{safety.clean(q, 200)}" -> {safety.clean(a, 300)}\n' for q, a in self.history[-8:])
        return (f"REQUEST: {request}\n"
                f"MODE: {mode}\n"
                + (f"EARLIER IN THIS SESSION (oldest first):\n{earlier}" if earlier else "") +
                f"SCREENSHOT: {w}x{h} pixels\n"
                f"WINDOW IN FRONT: {safety.clean(fg.get('title', ''), 120)} ({fg.get('process', '')})\n"
                f"POINTER: {px},{py}\n"
                f"ELEMENTS:\n{listing}\n"
                f"LOG:\n{log}\n")

    # ---------------------------------------------------------------- one line

    def _do_line(self, line: str, frame, elements, mode: str) -> str:
        """Run one command line. Returns acted | shown | done | refused | error | skip."""
        try:
            a = parse_line(line)
        except ParseError as e:
            self._problems += 1
            self._steps.append(f"{line.strip()} -> not understood: {e}")
            self._emit("step", self._steps[-1])
            return "error"
        if a is None:
            return "skip"
        self._check_stop()
        t = time.monotonic()
        try:
            outcome, note = self._execute(a, frame, elements, mode)
        except Stop:
            raise
        except Exception as e:
            outcome, note = "error", safety.scrub(f"failed: {e}")
        self._problems += outcome in ("refused", "error")
        self._steps.append(f"{a.raw} -> {note}")
        if a.verb != "say":
            self._emit("step", self._steps[-1])
        self._log({"event": "line", "verb": a.verb, "outcome": outcome,
                   "ms": int((time.monotonic() - t) * 1000)})
        return outcome

    def _execute(self, a: Action, frame, elements, mode: str) -> tuple[str, str]:
        d, ui = self.desktop, self.ui
        by_id = {e.id: e for e in elements}
        element = None
        if a.element is not None:
            element = by_id.get(a.element)
            if element is None:
                return "error", f"there is no element #{a.element}"

        # where on the real screen this lands
        sx = sy = None
        if element is not None:
            sx, sy = element.center
        elif a.x is not None and a.verb != "box":
            sx, sy = frame.to_screen(a.x, a.y)

        # ---- things that never touch the desktop
        if a.verb == "say":
            self._said.append(a.text)
            self._emit("say", a.text)
            if not (self.on_event is not None and self.cfg.get("side_panel", True)):
                ui.say(a.text)                           # the side panel shows it otherwise: once is enough
            return "shown", "said"
        if a.verb == "done":
            self._summary = a.text or (self._said[-1] if self._said else "Done.")
            return "done", "finished"
        if a.verb == "wait":
            self._settle(a.ms / 1000)
            return "shown", "waited"
        if a.verb == "clear":
            ui.clear()
            return "shown", "cleared"
        if a.verb == "point":
            ui.target(sx, sy, a.text)
            ui.ink("point", (sx, sy), a.text)
            return "shown", "pointed"
        if a.verb == "box":
            x1, y1 = frame.to_screen(a.x, a.y)
            x2, y2 = frame.to_screen(a.x + a.x2, a.y + a.y2)
            ui.ink("box", (x1, y1, x2, y2), a.text)
            return "shown", "drawn"
        if a.verb == "arrow":
            ui.ink("arrow", (*frame.to_screen(a.x, a.y), *frame.to_screen(a.x2, a.y2)))
            return "shown", "drawn"
        if a.verb == "ask":
            if mode == "dry-run":
                return "shown", "would ask you first"
            if self._ask(a.text):
                return "shown", "the person said yes"
            raise Stop("denied", f"Stopped: you declined “{a.text}”.")

        # ---- everything below acts, so it goes through the gate
        ctx = self._context(a, element, sx, sy, mode)
        verdict = safety.check(a, ctx)
        if verdict.outcome == safety.DENY:
            ui.status("error", verdict.reason)
            return "refused", f"REFUSED: {verdict.reason}"

        label = element.name if element is not None and element.name else a.verb
        if sx is not None:
            ui.target(sx, sy, label)
        ui.status("working", a.raw)

        if mode == "dry-run":
            extra = " (would ask you first)" if verdict.outcome == CONFIRM else ""
            return "acted", "dry run, nothing pressed" + extra

        if verdict.outcome == CONFIRM:
            if not self._ask(L(f"Updraft 想要执行：{verdict.reason}\n\n允许吗？", f"Updraft wants to {verdict.reason}. Allow?")):
                raise Stop("denied", f"Stopped: you declined to {verdict.reason}.")
        assert verdict.outcome in (ALLOW, CONFIRM)

        opening = None
        if a.verb == "open":
            opening = d.resolve_open(a.text)
            if opening is None:
                return "error", f"nothing called {a.text!r} was found to open"
        if element is not None and not d.still_there(element):
            return "error", f"element #{element.id} moved or changed; look again"
        self._takeover_check()
        self._wait_modifiers()

        if a.verb == "click":
            d.click(sx, sy, a.button, a.double)
            self._expect_pointer = (sx, sy)
        elif a.verb == "move":
            d.move(sx, sy)
            self._expect_pointer = (sx, sy)
        elif a.verb == "drag":
            ex, ey = frame.to_screen(a.x2, a.y2)
            d.drag(sx, sy, ex, ey)
            self._expect_pointer = (ex, ey)
        elif a.verb == "scroll":
            if sx is not None:
                d.move(sx, sy)
                self._expect_pointer = (sx, sy)
            d.scroll(a.direction, a.amount)
        elif a.verb == "key":
            d.press(a.keys)
        elif a.verb == "type":
            if element is not None:
                if not d.set_value(element, a.text):
                    d.click(sx, sy)
                    self._expect_pointer = (sx, sy)
                    time.sleep(0.15)
                    if d.focus_is_password():
                        return "refused", "REFUSED: that is a password field"
                    for combo in getattr(d, "SELECT_ALL", (["ctrl", "home"], ["ctrl", "shift", "end"])):
                        d.press(list(combo))
                    d.type_text(a.text, self._typing_interrupted)
            else:
                n = d.type_text(a.text, self._typing_interrupted)
                if n < len(a.text):
                    self._check_stop()
                    raise Stop("takeover", L("你接手了键盘，Updraft 已停止输入。", "You took over, so Updraft stopped typing."))
        elif a.verb == "open":
            d.open(opening[1])
            self._acting_since = self._acting_since or time.monotonic()
            self._settle_seen(2.0, least=0.3, front=True)
            return "acted", f"opened {opening[0]}"
        self._acting_since = self._acting_since or time.monotonic()
        return "acted", "ok"

    # ---------------------------------------------------------------- helpers

    def _context(self, a: Action, element, sx, sy, mode: str) -> Context:
        d = self.desktop
        fg = d.foreground()
        # what the person named: this request and their earlier ones in the session
        named = " ".join([getattr(self, "_request", "")] + [q for q, _ in self.history[-8:]])
        ctx = Context(mode=mode, request=named,
                      process=fg.get("process", ""), window_title=fg.get("title", ""),
                      window_class=fg.get("class", ""),
                      confirm_risky=bool(self.cfg.get("confirm_risky", True)),
                      confirm=str(self.cfg.get("confirm") or "always"))
        if element is not None:
            ctx.target_name, ctx.target_type, ctx.target_password = element.name, element.type, element.password
        elif sx is not None and a.verb in ("click", "drag"):
            ctx.target_name, ctx.target_type, ctx.target_password = d.at_point(sx, sy)
        if a.verb in ("type", "key", "click", "drag"):
            ctx.focus_name = d.focus_name() if hasattr(d, "focus_name") else ""
        if a.verb in ("type", "key") and element is None:
            ctx.focus_password = d.focus_is_password()
        return ctx

    def _ask(self, question: str) -> bool:
        self.ui.status("paused", question)
        before = self.desktop.foreground().get("hwnd")
        focus = self._focus()
        ok = bool(self.confirm and self.confirm(question))
        if ok and before and not self._return_front(before):
            raise Stop("error", "The window in front changed while you were answering, "
                                "so Updraft did not act.")
        if ok and focus:
            # The window can be back in front before the keyboard is back in its field: our dialog held
            # the keyboard, and what is typed in that gap goes nowhere.
            deadline = time.monotonic() + 1.2
            while self._focus() != focus and time.monotonic() < deadline:
                time.sleep(0.05)
        # answering used the mouse or keyboard: that is not a takeover
        self._expect_pointer = None
        self._acting_since = time.monotonic() if self._acting_since else 0.0
        return ok

    def _focus(self) -> tuple:
        """(kind, name) of the control that has the keyboard, or () when the desktop cannot say."""
        try:
            info = self.desktop.focus_info() if hasattr(self.desktop, "focus_info") else ()
            return tuple(info[:2]) if info and (info[0] or info[1]) else ()
        except Exception:
            return ()

    def _return_front(self, hwnd) -> bool:
        """A dialog of ours took the focus: wait for (and help) the window that had it to get it back."""
        if not hwnd:
            return True
        deadline = time.monotonic() + 2.0
        nudged = False
        while self.desktop.foreground().get("hwnd") != hwnd:
            if time.monotonic() > deadline:
                return False
            if not nudged and time.monotonic() > deadline - 1.6 and hasattr(self.desktop, "bring_front"):
                self.desktop.bring_front(hwnd)
                nudged = True
            time.sleep(0.05)
        time.sleep(0.15)
        return True

    def _check_stop(self) -> None:
        if self.stop_event.is_set():
            raise Stop("user", L("已停止。", "Stopped."))

    def _takeover_check(self) -> None:
        """Your input wins: typing or moving the mouse while Updraft drives stops it."""
        self._check_stop()
        if self._acting_since and self.watch is not None \
                and getattr(self.watch, "last_user_key", 0.0) > self._acting_since:
            raise Stop("takeover", "You started typing, so Updraft stopped.")
        if self._expect_pointer is not None:
            px, py = self.desktop.pointer()
            ex, ey = self._expect_pointer
            if abs(px - ex) > TAKEOVER_PX or abs(py - ey) > TAKEOVER_PX:
                raise Stop("takeover", L("你动了鼠标，Updraft 已停止。", "You moved the mouse, so Updraft stopped."))

    def _typing_interrupted(self) -> bool:
        if self.stop_event.is_set():
            return True
        return bool(self._acting_since and self.watch is not None
                    and getattr(self.watch, "last_user_key", 0.0) > self._acting_since)

    def _wait_modifiers(self) -> None:
        deadline = time.monotonic() + 2.0
        while self.desktop.modifiers_held():
            if time.monotonic() > deadline:
                raise Stop("takeover", "A modifier key is held down; let go and ask again.")
            time.sleep(0.05)

    _seen = None

    def _warm_next(self) -> None:
        """Start the model's program for the next round, off this thread, while the actions run."""
        warm = getattr(self.provider, "prepare", None)
        if warm:
            threading.Thread(target=warm, args=(SYSTEM,), daemon=True).start()

    def _fingerprint(self):
        look = getattr(self.desktop, "fingerprint", None)
        try:
            return look() if look else None
        except Exception:
            return None

    def _settle_seen(self, most: float, least: float = 0.12, front: bool = False) -> None:
        """Wait for the screen to react to what was just done and then come to rest, at most `most`
        seconds. It returns early only when a change was seen (front: a different window came to the
        front) and three looks in a row were then alike; with no change seen it waits the whole time,
        as before, so a slow program is never looked at too early. "Alike" allows for something small
        that never stops moving, such as a spinner or a blinking caret: under 0.4% of the screen."""
        from .platform import sample_difference as differ
        before = self._seen
        if before is None:
            return self._settle(1.2 if front else most)
        start = time.monotonic()
        changed, last, same = False, None, 0
        while time.monotonic() - start < most:
            self._check_stop()
            now = self._fingerprint()
            if now is None:
                return self._settle(max(0.0, most - (time.monotonic() - start)))
            changed = changed or (now[0] != before[0] if front
                                  else now[0] != before[0] or differ(now[1], before[1]) > 0.004)
            same = same + 1 if last is not None and now[0] == last[0] and differ(now[1], last[1]) < 0.004 else 0
            last = now
            if changed and same >= 2 and time.monotonic() - start >= least:
                return
            time.sleep(0.01)

    def _settle(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self._check_stop()
            time.sleep(min(0.05, max(0.0, end - time.monotonic())))

    def _emit(self, kind: str, text: str) -> None:
        if self.on_event:
            try:
                self.on_event(kind, text)
            except Exception:
                pass

    def _log(self, record: dict) -> None:
        """Timing only, to a local file. Never the request text, the screen or typed text."""
        if not self.log_dir:
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            record = {"t": round(time.time(), 3), **record}
            with open(self.log_dir / (time.strftime("%Y-%m-%d") + ".jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass
