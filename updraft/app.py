"""The tray app: wires the hotkeys, microphone, overlay and agent together."""
from __future__ import annotations

from .i18n import L  # noqa: E402

import queue
import re
import threading
import time

from . import config, providers
from . import setup as setup_mod
from .agent import Agent
from .desktop import Desktop
from .platform import system
from .safety import clean as _clean
from .voice import RATE, Recorder, Speaker, Transcriber


def safety_clean(text: str) -> str:
    return _clean(text, 400)

def drive_notice() -> str:
    return L("Drive 模式会让 Updraft 使用你真实的鼠标和键盘。\n\n"
             "发送、删除、付款或关闭窗口之前它仍会先问你，并且绝不会在密码框里输入。\n\n"
             "随时停止：按两次 Esc，或者直接动一下鼠标或键盘。",
             "Drive mode lets Updraft use your real mouse and keyboard.\n\n"
             "It still asks before sending, deleting, paying or closing things, and never "
             "types into password fields.\n\nTo stop it at any time: press Esc twice, "
             "or just move the mouse or type.")


SESSION_IDLE = 30 * 60        # seconds without a request before the session memory is dropped
NEW_SESSION = re.compile(r"^(start (a )?)?(new|fresh) (session|chat|conversation)[.!]?$|"
                         r"^(forget (that|everything|all that)|clear (the )?(memory|context))[.!]?$", re.I)


SHOW_HISTORY = re.compile(r"^(show|open)( me)?( the| my)? history[.!]?$|"
                          r"^(打开|显示|查看|看看|看一下)?(一下)?(历史|历史记录|历史面板)[。.！!]?$", re.I)


def consent_text(who: str) -> str:
    return L(f"为了工作，每次你提出请求时，Updraft 会把整个屏幕的截图、最前面窗口里按钮和输入框的名称，"
             f"以及你的请求文字发送给 {who}。\n\n你的声音在本机转成文字，不会发送。Updraft 空闲时不发送任何内容。",
             f"To work, Updraft sends a picture of your whole screen, the names of the buttons "
             f"and fields in the window in front, and the text of your request to {who}, each "
             f"time you ask it something.\n\nYour voice is turned into text on this PC and is "
             f"not sent. Nothing is sent while Updraft is idle.")


def live_consent_text(who: str = "OpenAI", free_tier_note: bool = False) -> str:
    text = L(f"Live 开启期间，Updraft 会把麦克风的声音持续发送给 {who}，并在你说话时和每次操作后发送整个屏幕的截图"
             "以及最前面窗口里按钮和输入框的名称。\n\n关闭 Live 后不再发送。密码框的内容从不读取。",
             f"While Live is on, Updraft sends your microphone to {who} the whole time, and a picture of "
             "your whole screen with the names of the buttons and fields in the window in front whenever "
             "you speak and after each action.\n\nNothing is sent once Live is off. Password fields are never read.")
    if free_tier_note:
        text += L("\n\n注意：如果你的 Gemini 密钥是免费层，Google 会把你发送的内容用于改进其产品。付费层不会。",
                  "\n\nNote: if your Gemini key is on the free tier, Google uses what you send to improve its "
                  "products. The paid tier does not.")
    return text


class App:
    def __init__(self, cfg: dict | None = None, tray: bool = True) -> None:
        self.cfg = cfg or config.load()
        from . import i18n
        i18n.set_language(self.cfg.get("language", "en"))
        self.overlay = system.overlay_class()()
        self.overlay.feed_seconds = float(self.cfg.get("panel_seconds", 60))
        self.overlay.level_fn = lambda: self.recorder.level
        self.overlay.spectrum_fn = lambda: self.recorder.spectrum()
        from . import history
        self.recorded = history.Recorder()
        # The built-in (Tk) history window exists only where the overlay draws with Tk.
        self.history_window = (history.HistoryWindow(self.overlay.root, on_front=self.overlay.bring_front)
                               if self.overlay.root is not None else None)
        self.recorded.on_saved = self._history_saved
        self.overlay.edge_glow = bool(self.cfg.get("edge_glow", True))
        self.overlay.pointer_dot = bool(self.cfg.get("pointer_dot", False))
        config.HOME.mkdir(parents=True, exist_ok=True)      # a first run has no folder yet, and the logs live there
        if self.cfg.get("smooth_ui", True):
            self.overlay.fx_note = lambda seconds, why: self.note(
                f"smooth animation process did not start ({why}); drawing here" if why
                else f"smooth animation process started ({seconds:.1f} s)")
            if not self.overlay.start_fx(config.HOME / "fx.log"):
                self.note(f"smooth animation process did not start ({self.overlay.fx_why}); drawing here")
        self.desktop = Desktop()
        self.tasks: queue.Queue = queue.Queue()
        self.recorder = Recorder()
        self.stt = Transcriber(self.cfg["stt_model"], self.cfg["stt_language"])
        self.speaker = Speaker()
        self.agent: Agent | None = None
        self._provider = None
        self._provider_spec = None
        self._talk_started = 0.0
        self._icon = None
        self.results: list = []
        self.history: list[tuple[str, str]] = []   # this session's (request, outcome), in memory only
        self._last_request_at = 0.0
        self.watch = system.KeyboardWatch(
            system.key_code(self.cfg["talk_key"], config.DEFAULTS["talk_key"]),
            system.key_code(self.cfg["ask_key"], config.DEFAULTS["ask_key"]),
            self.on_stop, self.on_talk, self.on_ask)
        self._tray = tray
        self.watch.on_note = self.note
        self.live = None
        self.overlay.level_fn = lambda: self.live.mic.level if self.live and self.live.alive else self.recorder.level
        self.overlay.spectrum_fn = lambda: (self.live.mic.spectrum() if self.live and self.live.alive
                                            else self.recorder.spectrum())
        self.overlay.on_live = self.on_live_button
        self.overlay.on_setup = self.on_setup_message

    def transcript(self, kind: str, text: str) -> None:
        """The live record shown by `updraft watch`: what you said, each action, each reply."""
        if self.cfg.get("side_panel", True):
            self.overlay.feed(kind, text)
        if not self.cfg.get("transcript", True):
            return
        self.recorded.event(kind, text)
        label = {"you": "YOU    ", "step": "  did  ", "say": "UPDRAFT", "result": "  end  "}.get(kind, kind)
        from .safety import scrub
        try:
            with open(config.HOME / "transcript.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')} {label} {scrub(' '.join(text.split()))}\n")
        except OSError:
            pass

    def note(self, text: str) -> None:
        """One line in ~/.updraft/app.log: what the app saw, never what was typed or said."""
        try:
            with open(config.HOME / "app.log", "a", encoding="utf-8") as f:
                f.write(time.strftime("%H:%M:%S ") + text + "\n")
        except OSError:
            pass

    # ---------------------------------------------------------------- start / quit

    def start(self) -> None:
        self.watch.start()
        self.note(f"started; keyboard hook {'on' if self.watch.alive else 'FAILED'}; "
                  f"talk key 0x{self.watch.talk_vk:02X}")
        threading.Thread(target=self._worker, name="updraft-agent", daemon=True).start()
        missing = system.request_permissions() if self._tray else []
        if missing:
            self.note("permissions missing: " + ", ".join(missing))
        if self._tray:
            self._start_tray()
            name = self._provider_name()
            if self.cfg.get("live"):
                self.overlay.status("done", L(f"Updraft 已就绪（{self.cfg['mode']}）· 正在开启 Live，直接说话就行",
                                              f"Updraft is ready ({self.cfg['mode']}) · turning Live on: just talk"))
            else:
                self.overlay.status("done", L(
                    f"Updraft 已就绪（{name}，{self.cfg['mode']}）· 按住 {self.cfg['talk_key'].title()} 说话，"
                    f"{self.cfg['ask_key'].upper()} 输入",
                    f"Updraft is ready ({name}, {self.cfg['mode']}) · hold {self.cfg['talk_key'].title()} "
                    f"to talk, {self.cfg['ask_key'].upper()} to type"))
                threading.Thread(target=self._warm_stt, daemon=True).start()   # push to talk needs the local speech model
        if missing:
            # Said last so it is what stays on screen: without these nothing Updraft does can work.
            names = "、".join(missing) if self.cfg.get("language") == "zh" else ", ".join(missing)
            self.overlay.status("error", L(
                f"还差系统权限：{names}。已为你打开“系统设置”，把 Updraft 打开，然后退出并重新启动 Updraft。"
                f"如果开关已经是开的但仍然提示，那是旧版本留下的：用“−”删掉它，再用“+”重新添加 Updraft。",
                f"Still needs permission: {names}. System Settings is open for you: turn on Updraft there, "
                f"then quit Updraft and start it again. If the switch is already on and this still appears, "
                f"the entry is from an older build: remove it with − and add Updraft again with +."))
        if self.cfg.get("live"):
            threading.Thread(target=self.start_live, daemon=True).start()
        elif self._tray and setup_mod.needed(self.cfg):
            threading.Thread(target=self.show_setup, daemon=True).start()     # a first start: nothing is set up yet

    # ---------------------------------------------------------------- the setup window

    def _setup_state(self) -> dict:
        planner = self._provider_name()
        return setup_mod.state(self.cfg, checks=getattr(system, "checks", None),
                               planner="" if planner in ("demo", "no model") else planner,
                               can_restart=system.relaunch(start=False), claude_ready=self._claude_ready())

    def _claude_ready(self) -> bool:
        """Is Claude usable as the planner? Asking Claude Code takes a moment, so the answer is kept a minute."""
        at, ok = getattr(self, "_claude_seen", (0.0, False))
        if time.monotonic() - at > 60:
            ok = providers.resolve_auto() != "demo"
            self._claude_seen = (time.monotonic(), ok)
        return ok

    def set_planner(self, spec: str, ask_for_key: bool = True) -> None:
        """Choose who plans the longer jobs, from the menu or the setup window. Takes effect on the next job."""
        offered = dict(setup_mod.PLANNERS)
        if spec not in offered or spec == self.cfg.get("provider"):
            return
        self.cfg["provider"] = spec
        config.save(self.cfg)
        self._provider = None
        self._menu_changed()
        self.note(f"planner: {spec}")
        if not setup_mod.planner_ready(spec, claude_ready=self._claude_ready()):
            if ask_for_key:
                self.show_setup()                          # nothing to run it with yet: the window says what is missing
        else:
            self.overlay.status("done", L("较长的任务现在交给：", "Longer jobs now go to: ") + offered[spec])

    def show_setup(self) -> None:
        if not self.overlay.setup(show=True, state=self._setup_state()):
            self.overlay.status("error", L("设置窗口打不开。可以改用命令：updraft key set openai",
                                           "The setup window could not be shown. Use the command instead: updraft key set openai"))

    def on_setup_message(self, m: dict) -> None:
        """A button of the setup window. Off the interface's thread: checking a key talks to its service."""
        threading.Thread(target=self._setup_do, args=(m,), daemon=True).start()

    def _setup_do(self, m: dict) -> None:
        what, more = str(m.get("what", "")), {}
        if what == "key":
            vendor, value = str(m.get("vendor", "")), str(m.get("value", ""))
            verdict, why = setup_mod.check_key(vendor, value)
            if verdict == "refused":
                more = {"note": L(f"这个密钥没有通过：{why}", f"That key did not pass: {why}"), "bad": True}
            else:
                try:
                    where = setup_mod.save_key(vendor, value)
                except Exception as e:
                    where, more = "", {"note": L(f"密钥保存失败：{type(e).__name__}", f"The key could not be saved: {type(e).__name__}"),
                                       "bad": True}
                if where:
                    self.note(f"setup: {vendor} key saved ({where}); check: {verdict}")     # never the key itself
                    unchecked = "" if verdict == "ok" else L("（没能连上服务，未验证）", " (the service could not be reached, so it is unchecked)")
                    more = {"note": L("密钥已保存，可以用了。", "Key saved and working.") if verdict == "ok"
                            else L("密钥已保存", "Key saved") + unchecked, "bad": False}
            del value
        elif what == "service":
            if str(m.get("value")) in setup_mod.SERVICES:
                self.cfg["live_provider"], self.cfg["decide_provider"] = str(m["value"]), "auto"
                config.save(self.cfg)
                self._menu_changed()
        elif what == "planner":
            self.set_planner(str(m.get("value", "")), ask_for_key=False)
        elif what == "model":
            value = str(m.get("value", "")).strip()[:80]
            if value != str(self.cfg.get("live_model") or ""):
                self.cfg["live_model"] = value
                config.save(self.cfg)
        elif what == "open":
            system.open_settings(str(m.get("which", "")))
        elif what == "restart":
            if system.relaunch():
                self.quit()
            return
        elif what == "done":
            self.cfg["setup_done"], self.cfg["live"] = True, True
            config.save(self.cfg)
            self.overlay.setup(close=True)
            self.stop_live()
            self.start_live()
            return
        self.overlay.setup(state=self._setup_state(), **more)

    def set_service(self, service: str) -> None:
        """Switch Live between OpenAI and Google from the menu, without a restart."""
        if service not in setup_mod.SERVICES:
            return
        self.cfg["live_provider"], self.cfg["decide_provider"] = service, "auto"
        config.save(self.cfg)
        self._menu_changed()
        if not config.get_key(service):
            self.show_setup()                              # no key for it yet: the window asks for one
        elif self.live is not None and self.live.alive:
            def again() -> None:
                self.stop_live()
                self.start_live()
            threading.Thread(target=again, daemon=True).start()

    def run(self) -> None:
        self.start()
        self.overlay.run()

    # ---------------------------------------------------------------- live mode

    def start_live(self) -> bool:
        """Turn Live on: one realtime model that keeps listening. Asks first, the first time."""
        if self.live is not None and self.live.alive:
            return True
        from .livewire import wire_for
        wire = wire_for(self.cfg)
        key = config.get_key(wire.key_name)
        if not key:
            self.overlay.status("error", L(f"Live 需要 {wire.recipient} 密钥：运行 updraft key set {wire.key_name}",
                                           f"Live needs a {wire.recipient} key: run `updraft key set {wire.key_name}`"))
            return False
        from . import live as live_mod
        from .decide import decider_for
        who = wire.recipient + " Live"
        if who not in self.cfg.get("consent", []):
            if not self.overlay.confirm(live_consent_text(wire.recipient, wire.free_tier_note), yes=L("同意", "Agree"), no=L("暂不", "Not now"),
                                        timeout=120, title=L("哪些内容会离开这台电脑", "What leaves this computer")):
                return False
            self.cfg.setdefault("consent", []).append(who)
            config.save(self.cfg)

        def heard(kind: str, text: str) -> None:
            self.transcript(kind, text)
            if kind == "say" and self.cfg.get("speak_replies") and not self.cfg.get("live_voice"):
                self.speaker.say(text)

        agent = Agent(self.cfg, self.desktop, None, ui=self.overlay, confirm=self.overlay.confirm,
                      watch=self.watch, log_dir=config.HOME / "runs", on_event=self.transcript)
        checker = decider_for(self.cfg, config.get_key)      # None: no key for one; Live does without
        if checker is not None:
            self.note(f"live checks: {checker.model}")
        self.live = live_mod.Live(self.cfg, key, agent, self.desktop, self.overlay, decider=checker,
                                  on_event=heard, on_task=self.submit, note=self.note, muted=self.speaker.busy,
                                  on_off=self.stop_live)
        self.live.start()
        self._menu_changed()
        return True

    def stop_live(self) -> None:
        live, self.live = self.live, None
        if live is not None:
            live.stop()
            self.overlay.feed("cancel")          # Live is over: its panel goes with it
            self.overlay.clear()
            self.overlay.status("done", L("Live 已关闭", "Live is off"))
        self._menu_changed()

    def on_live_button(self, what: str) -> None:
        """A button on the Live bar."""
        self.note(f"live bar: {what}")
        if what == "off":
            self.stop_live()
        elif what == "stop":
            self.on_stop()
            self.overlay.status("paused", L("已停止", "Stopped"))

    def toggle_live(self) -> None:
        if self.live is not None and self.live.alive:
            self.stop_live()
        else:
            threading.Thread(target=self.start_live, daemon=True).start()

    def _menu_changed(self) -> None:
        """Redraw the icon's menu. macOS ends the whole program when its menu bar is touched from
        any thread but the main one, so there it is handed to the main loop."""
        icon = self._icon
        if icon is None:
            return

        def redraw() -> None:
            try:
                icon.update_menu()
            except Exception:
                pass
        if getattr(system, "MENU_ON_MAIN_THREAD", False):
            system.loop.call(redraw)
        else:
            redraw()

    def quit(self) -> None:
        self.on_stop()
        if self.live is not None:
            self.live.stop()
        self.watch.stop()
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
        self.overlay.quit()

    def _warm_stt(self) -> None:
        try:
            self.stt.load()
        except Exception:
            pass

    # ---------------------------------------------------------------- hotkeys

    def on_stop(self) -> None:
        self.speaker.stop()
        if self.live is not None and self.live.alive:
            self.live.halt()
        try:                      # stop means everything, queued requests included
            while True:
                self.tasks.get_nowait()
        except queue.Empty:
            pass
        if self.agent is not None and self.agent.busy:
            self.agent.stop()
            self.overlay.status("paused", L("已停止（按了两次 Esc）", "Stopped (Esc twice)"))

    def on_ask(self) -> None:
        self.overlay.ask_text(self.submit)

    def _live_on(self) -> bool:
        return self.live is not None and self.live.state == "on"

    def on_talk(self, down: bool) -> None:
        self.note(f"talk key {'down' if down else 'up'}")
        if self._live_on():
            if self.live.listen == "hold":   # hold-to-talk: Live hears you only while the key is down
                if down:
                    self.speaker.stop()
                self.live.talk(down)
            elif down:                       # Live is already listening: the key just cuts it short
                self.speaker.stop()
                self.live.halt()
            return
        if down:
            self.speaker.stop()
            if self.agent is not None and self.agent.busy:
                self.agent.stop()               # talking over it interrupts it
            try:
                self.recorder.start()
            except Exception as e:
                self.overlay.status("error", f"Microphone unavailable: {e}")
                return
            self._talk_started = time.monotonic()
            self._warm_up()
            self.overlay.status("listening", L("松开按键结束", "let go when you are done"))
            if self.cfg.get("side_panel", True):
                self.overlay.feed("hear", "")
            return
        audio = self.recorder.stop()
        peak = float(abs(audio).max()) if len(audio) else 0.0
        self.note(f"heard {len(audio) / RATE:.1f} s, loudest {peak:.3f}")
        if not self._talk_started or len(audio) < RATE * 0.35:
            self.overlay.status("idle")         # a tap, e.g. Ctrl used in a shortcut
            self.overlay.feed("cancel")
            return
        self._talk_started = 0.0
        self.overlay.status("thinking", L("正在识别语音", "turning speech into text") + ("" if self.stt.device else L("（首次使用需加载模型）", " (first use loads the model)")))
        try:
            text = self.stt.transcribe(audio)
        except Exception as e:
            self.overlay.status("error", f"Speech to text failed: {e}")
            self.overlay.feed("result", "error: " + L(f"语音识别失败：{e}", f"speech to text failed: {e}"))
            return
        if not text:
            self.overlay.status("error", L("没有听清，请再说一次", "I did not catch that; please say it again"))
            self.overlay.feed("result", "error: " + L("没有听清，请再说一次", "I did not catch that; please say it again"))
            return
        self.submit(text)

    def show_history(self) -> None:
        if not self.overlay.show_history() and self.history_window:     # the new window; otherwise the built-in one
            self.overlay.call(self.history_window.show)

    def _history_saved(self) -> None:
        self.overlay.history_changed()
        if self.history_window:
            self.overlay.call(self.history_window.refresh)

    def submit(self, text: str) -> None:
        if NEW_SESSION.match(text.strip()):
            self.new_session()
            return
        if SHOW_HISTORY.match(text.strip()):
            self.overlay.feed("cancel")
            self.show_history()
            return
        if self._live_on() and threading.current_thread().name != "updraft-live-tools":
            self.live.say_text(text)      # typed while Live is on: the live model takes it, like speech
            return
        self.tasks.put(text)

    def new_session(self) -> None:
        self.history.clear()
        self.recorded.new_session()
        self.note("new session")
        self.overlay.status("done", L("新会话：已忘记之前的请求", "New session: earlier requests forgotten"))

    # ---------------------------------------------------------------- agent thread

    def _provider_name(self) -> str:
        try:
            return self._get_provider().name
        except providers.ProviderError:
            return "no model"

    def _warm_up(self) -> None:
        """A request is coming: get the model's program started while the person is still speaking."""
        def go() -> None:
            try:
                warm = getattr(self._get_provider(), "prepare", None)
                if warm and self.cfg.get("mode") != "dry-run":
                    warm()
            except Exception:
                pass
        threading.Thread(target=go, daemon=True).start()

    def _get_provider(self):
        spec = self.cfg["provider"]
        if self._provider is None or spec != self._provider_spec:
            self._provider = providers.make(spec, self.cfg)
            self._provider_spec = spec
        return self._provider

    def _worker(self) -> None:
        self.desktop.init_thread()
        while True:
            text = self.tasks.get()
            if text is None:
                return
            try:
                provider = self._get_provider()
            except providers.ProviderError as e:
                self.overlay.status("error", str(e))
                continue
            self.overlay.clear()
            if time.monotonic() - self._last_request_at > SESSION_IDLE:
                if self._last_request_at:
                    self.recorded.new_session()
                self.history.clear()             # a long pause starts a fresh session
            self.agent = Agent(
                self.cfg, self.desktop, provider, ui=self.overlay,
                confirm=self.overlay.confirm,
                consent=lambda who: self.overlay.confirm(
                    consent_text(who), yes=L("同意", "Agree"), no=L("暂不", "Not now"), timeout=120,
                    title=L("哪些内容会离开这台电脑", "What leaves this PC")),
                watch=self.watch, log_dir=config.HOME / "runs", history=list(self.history),
                on_event=self.transcript)
            result = self.agent.run(text)
            self.results.append(result)
            self._last_request_at = time.monotonic()
            outcome = " ".join(result.said + [result.summary]).strip() or "no result"
            if not result.ok:
                outcome = f"not finished ({result.stopped or 'problem'}): {outcome}"
            self.history.append((text, outcome))
            del self.history[:-12]
            if self._live_on():
                self.live.tell(f"The job handed to the planner ended. {safety_clean(outcome)}")
            if self.cfg.get("speak_replies"):
                spoken = " ".join(result.said) or (result.summary if not result.ok else "")
                if spoken:
                    self.speaker.say(spoken)

    # ---------------------------------------------------------------- tray

    def set_mode(self, mode: str) -> None:
        if mode == "drive" and self.cfg["mode"] != "drive":
            def ask() -> None:
                if self.overlay.confirm(drive_notice(), yes=L("开启 Drive", "Turn on Drive"), no=L("取消", "Cancel"),
                                        timeout=120, title=L("Drive 模式", "Drive mode")):
                    self._apply_mode("drive")
            threading.Thread(target=ask, daemon=True).start()
        else:
            self._apply_mode(mode)

    def set_language(self, code: str) -> None:
        from . import i18n
        i18n.set_language(code)
        self.cfg["language"] = i18n.language()
        config.save(self.cfg)
        if self.history_window:
            self.overlay.call(self.history_window.refresh)
        self.overlay.status("done", L("界面语言：中文", "Interface language: English"))
        self._menu_changed()

    def _apply_mode(self, mode: str) -> None:
        self.cfg["mode"] = mode
        config.save(self.cfg)
        self.overlay.status("done", L(f"模式：{mode}", f"Mode: {mode}"))
        self._menu_changed()
        if self.live is not None and self.live.alive:
            self.live._phase(self.live.phase)          # the Live bar shows the mode

    def _talk_name(self) -> str:
        return str(self.cfg.get("talk_key") or "").title()

    def set_listen(self, how: str) -> None:
        """The two ways Live hears you: all the time, or only while the talk key is held."""
        self.cfg["live_listen"] = "hold" if how == "hold" else "always"
        config.save(self.cfg)
        if self.live is not None and self.live.alive:
            self.live.set_listen(self.cfg["live_listen"])
        self.overlay.status("done", L(f"Live：按住 {self._talk_name()} 说话", f"Live: hold {self._talk_name()} to talk")
                            if how == "hold" else L("Live：一直听着", "Live: listening all the time"))
        self._menu_changed()

    def _start_tray(self) -> None:
        import pystray
        from PIL import Image, ImageDraw
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=(27, 29, 34, 255), outline=(57, 208, 184, 255), width=4)
        d.line((18, 38, 32, 22, 46, 38), fill=(57, 208, 184, 255), width=6, joint="curve")
        d.line((18, 50, 32, 36, 46, 50), fill=(122, 162, 255, 255), width=5, joint="curve")

        def lang_item(code: str, label: str):
            return pystray.MenuItem(label, lambda: self.set_language(code),
                                    checked=lambda item: self.cfg.get("language", "en") == code, radio=True)

        def mode_item(mode: str, label):
            return pystray.MenuItem(label, lambda: self.set_mode(mode),
                                    checked=lambda item: self.cfg["mode"] == mode, radio=True)

        def listen_item(how: str, label):
            return pystray.MenuItem(label, lambda: self.set_listen(how),
                                    checked=lambda item: self.cfg.get("live_listen", "always") == how, radio=True)

        def service_item(service: str, label: str):
            return pystray.MenuItem(label, lambda: self.set_service(service),
                                    checked=lambda item: str(self.cfg.get("live_provider") or "openai") == service, radio=True)

        def planner_item(spec: str, label: str):
            return pystray.MenuItem(label, lambda: self.set_planner(spec),
                                    checked=lambda item: str(self.cfg.get("provider") or "auto") == spec, radio=True)

        def own_planner() -> bool:
            return str(self.cfg.get("provider") or "auto") not in dict(setup_mod.PLANNERS)

        def toggle_speak() -> None:
            self.cfg["speak_replies"] = not self.cfg["speak_replies"]
            config.save(self.cfg)

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: L("输入请求…", "Ask…") + f"  ({self.cfg['ask_key'].upper()})",
                             lambda: self.on_ask(), default=True),
            pystray.MenuItem(lambda item: L("模型：", "Model: ") + self._provider_name(), None, enabled=False),
            pystray.MenuItem(lambda item: L("Live 实时对话", "Live"), lambda: self.toggle_live(),
                             checked=lambda item: self.live is not None and self.live.alive),
            pystray.MenuItem(lambda item: L("Live 服务", "Live service"), pystray.Menu(
                service_item("openai", "OpenAI"), service_item("gemini", "Google"))),
            pystray.MenuItem(lambda item: L("较长任务交给", "Longer jobs go to"), pystray.Menu(
                *[planner_item(spec, label) for spec, label in setup_mod.PLANNERS],
                pystray.MenuItem(lambda item: str(self.cfg.get("provider")), None, checked=lambda item: True, radio=True,
                                 enabled=False, visible=lambda item: own_planner()))),
            pystray.MenuItem(lambda item: L("Live 怎么听", "Live listens"), pystray.Menu(
                listen_item("always", lambda item: L("一直听着，直接说", "All the time: just talk")),
                listen_item("hold", lambda item: L(f"按住 {self._talk_name()} 才听", f"Only while I hold {self._talk_name()}")))),
            pystray.MenuItem(lambda item: L("模式", "Mode"), pystray.Menu(
                mode_item("dry-run", lambda item: L("Dry-run：只计划和展示，不动手", "Dry-run: plan and show, press nothing")),
                mode_item("drive", lambda item: L("Drive：使用我的鼠标和键盘", "Drive: use my mouse and keyboard")),
                mode_item("guide", lambda item: L("Guide：只讲解和指示，不操作", "Guide: explain and point, never act")))),
            pystray.MenuItem(lambda item: L("语言", "Language"), pystray.Menu(
                lang_item("zh", "中文"), lang_item("en", "English"))),
            pystray.MenuItem(lambda item: L("朗读回复", "Speak replies"), toggle_speak, checked=lambda item: self.cfg["speak_replies"]),
            pystray.MenuItem(lambda item: L("历史记录…", "History…"), lambda: self.show_history()),
            pystray.MenuItem(lambda item: L("设置（密钥和权限）…", "Setup (keys and permissions)…"),
                             lambda: threading.Thread(target=self.show_setup, daemon=True).start()),
            pystray.MenuItem(lambda item: L("新会话（忘记之前的请求）", "New session (forget earlier requests)"),
                             lambda: self.new_session()),
            pystray.MenuItem(lambda item: L("停止（按两次 Esc）", "Stop  (Esc twice)"), lambda: self.on_stop()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: L("退出 Updraft", "Quit Updraft"), lambda: self.quit()),
        )
        self._icon = pystray.Icon("updraft", img, "Updraft", menu)
        if getattr(system, "MENU_ON_MAIN_THREAD", False):
            # The library shows the icon from a thread of its own; do that on the main loop instead.
            self._icon.run_detached(setup=lambda icon: system.loop.call(lambda: setattr(icon, "visible", True)))
        else:
            self._icon.run_detached()


already_running = system.already_running
