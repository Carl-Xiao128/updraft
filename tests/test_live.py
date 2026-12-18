"""Live mode without a network: what the realtime model asks for goes through the same gate."""
import json
from pathlib import Path

from updraft import live as lv
from updraft.agent import Agent
from updraft.decide import probability, verdict
from fakes import FakeDesktop, el


class Ws:
    """Stands in for the connection: remembers what would have been sent."""
    def __init__(self):
        self.sent = []


def session(desk, mode="drive", confirm=None, decider=None, on_task=None, **cfg):
    c = {"mode": mode, "confirm_risky": True, "consent": [], **cfg}
    agent = Agent(c, desk, None, confirm=confirm)
    s = lv.Live(c, "no-key", agent, desk, agent.ui, decider=decider, on_task=on_task, microphone=False)
    s._send = lambda payload: s.sent.append(payload) or True
    s.sent = []
    return s


# ------------------------------------------------------------- the gate still decides

def test_live_act_runs_harmless_lines_and_returns_a_fresh_look():
    d = FakeDesktop([el(1, "Edit", "Search")])
    s = session(d)
    out = s._tool("act", {"lines": ["scroll down 5", "key ctrl+f"]})
    assert d.calls == [("scroll", "down", 5), ("press", ("ctrl", "f"))]
    assert len(out["results"]) == 2 and "CONTROLS" in out["screen"] and "stopped" not in out


def test_live_risky_click_asks_and_a_no_means_nothing_is_pressed():
    d = FakeDesktop([el(1, "Button", "Send")])
    asked = []
    s = session(d, confirm=lambda q: asked.append(q) or False)
    s._tool("look", {})
    out = s._tool("act", {"lines": ["click #1", "key enter"]})
    assert d.calls == [] and "Send" in asked[0] and out["stopped"].startswith("denied")


def test_live_without_a_confirm_handler_means_no():
    d = FakeDesktop([el(1, "Button", "Delete")])
    s = session(d)
    s._tool("look", {})
    assert s._tool("act", {"lines": ["click #1"]})["stopped"].startswith("denied") and d.calls == []


def test_live_never_types_into_a_password_field():
    d = FakeDesktop([el(1, "Edit", "", password=True)])
    s = session(d, confirm=lambda q: True)
    look = s._tool("look", {})["screen"]
    out = s._tool("act", {"lines": ['type #1 "hunter2"']})
    assert d.calls == [] and "REFUSED" in out["results"][0]
    assert "(password field)" in look and "hunter2" not in json.dumps(s.sent)


def test_live_guide_mode_never_acts_and_dry_run_presses_nothing():
    d = FakeDesktop([el(1, "Button", "OK")])
    for mode in ("guide", "dry-run"):
        s = session(d, mode=mode, confirm=lambda q: True)
        s._tool("look", {})
        s._tool("act", {"lines": ["click #1"]})
        s._tool("act", {"lines": ['type "x"', "key enter", 'open "notepad"']})
    assert d.calls == []


def test_live_open_needs_the_persons_own_words():
    d = FakeDesktop()
    asked = []
    s = session(d, confirm=lambda q: asked.append(q) or False)
    s._tool("act", {"lines": ['open "calculator"']})          # nobody said calculator
    assert d.calls == [] and asked
    s._on(("heard", "open the calculator please"))
    s._tool("act", {"lines": ['open "calculator"']})
    assert d.calls == [("open", "app", "calculator")] and len(asked) == 1
    assert s._tool("act", {"lines": ['open "powershell"']})["results"][0].count("REFUSED") == 1


def test_live_shells_ask_before_anything_is_typed():
    d = FakeDesktop(process="cmd.exe", title="Command Prompt")
    s = session(d)
    s._on(("heard", "tidy my desktop"))
    assert s._tool("act", {"lines": ['type "format c: /y\\n"']})["stopped"].startswith("denied") and d.calls == []


# ------------------------------------------------------------- looks, stops and limits

def test_live_positions_and_numbers_need_a_current_look():
    d = FakeDesktop([el(1, "Button", "OK")])
    s = session(d)
    assert "look" in s._tool("act", {"lines": ["click #1"]})["error"] and d.calls == []
    assert "look" in s._tool("act", {"lines": ["click 10 10"]})["error"]
    s._tool("look", {})
    s._tool("act", {"lines": ["click #1"]})
    assert len(d.calls) == 1
    s._tool("act", {"lines": ["click #1"]})        # act came back with a fresh look: its numbers are current
    assert len(d.calls) == 2


def test_live_spoken_stop_halts_until_the_next_request():
    d = FakeDesktop()
    s = session(d)
    s._on(("heard", "Stop."))
    assert s._halted and {"type": "response.cancel"} in s.sent
    assert "stop" in s._tool("act", {"lines": ["scroll down 5"]})["error"] and d.calls == []
    s._on(("heard", "scroll down"))
    s._tool("act", {"lines": ["scroll down 5"]})
    assert d.calls == [("scroll", "down", 5)]


def test_stop_words_are_whole_utterances():
    for said in ("stop", "Stop!", "please stop", "stop stop", "停", "取消", "never mind", "OK, cancel that."):
        assert lv.is_stop(said), said
    for said in ("stop the timer", "don't stop", "cancel my 3pm meeting", "scroll down", ""):
        assert not lv.is_stop(said), said


def test_live_act_refuses_bad_arguments():
    s = session(FakeDesktop())
    assert "error" in s._tool("act", {"lines": ["scroll down"] * (lv.MAX_LINES + 1)})
    assert "error" in s._tool("act", {}) and "error" in s._tool("act", None)
    assert "error" in s._tool("format_disk", {})


def test_live_keeps_only_the_newest_pictures_in_the_conversation():
    s = session(FakeDesktop())
    for _ in range(4):
        s._tool("look", {})
    made = [m["item"]["id"] for m in s.sent if m["type"] == "conversation.item.create"]
    gone = [m["item_id"] for m in s.sent if m["type"] == "conversation.item.delete"]
    assert len(made) == 4 and gone == made[:4 - lv.KEEP_IMAGES]


def test_live_task_goes_to_the_planner_and_check_to_the_verifier():
    handed = []

    class Yes:
        def ask(self, question, text="", image_b64=None):
            return 0.92
    s = session(FakeDesktop(), decider=Yes(), on_task=handed.append)
    assert s._tool("task", {"text": "book the usual room"})["started"] and handed == ["book the usual room"]
    assert s._tool("check", {"question": "Is the list empty?"}) == {"answer": "yes", "probability": 0.92}
    assert "error" in session(FakeDesktop())._tool("check", {"question": "x"})


# ------------------------------------------------------------- the wire

def test_session_update_shape():
    text = lv.session_update("hi", speak=False)["session"]
    assert text["output_modalities"] == ["text"] and "output" not in text["audio"]
    assert text["audio"]["input"]["turn_detection"]["create_response"] is True
    assert [t["name"] for t in text["tools"]] == ["look", "act", "check", "task"]
    spoken = lv.session_update("hi", speak=True, respond=False)["session"]
    assert spoken["output_modalities"] == ["audio"] and spoken["audio"]["output"]["voice"]
    assert spoken["audio"]["input"]["turn_detection"]["create_response"] is False


def test_read_event():
    call = {"type": "response.output_item.done",
            "item": {"type": "function_call", "status": "completed", "call_id": "c1", "name": "act",
                     "arguments": '{"lines": ["scroll down 5"]}'}}
    assert lv.read_event(call) == ("call", "c1", "act", {"lines": ["scroll down 5"]})
    call["item"]["status"] = "incomplete"                     # cut short: not run
    assert lv.read_event(call) is None
    call["item"].update(status="completed", arguments="{not json")
    assert lv.read_event(call) == ("call", "c1", "act", None)
    assert lv.read_event({"type": "input_audio_buffer.speech_started"}) == ("speech", True)
    assert lv.read_event({"type": "conversation.item.input_audio_transcription.completed", "transcript": " hi "}) == ("heard", "hi")
    assert lv.read_event({"type": "response.output_text.delta", "delta": "ok"}) == ("reply", "ok", False)
    assert lv.read_event({"type": "session.updated"}) is None


def test_decision_replies():
    assert probability({"answers": [{"type": "predicate", "name": "q", "probability": 0.25}]}) == 0.25
    for bad in ({}, {"answers": []}, {"answers": [{"probability": "x"}]}, {"answers": [{"probability": 7}]}):
        assert probability(bad) is None
    assert [verdict(p) for p in (0.9, 0.1, 0.5, None)] == ["yes", "no", "unsure", "unknown"]


def test_turn_off_live_is_heard_as_a_whole_utterance():
    for said in ("turn off live", "Turn off Live mode.", "please exit live mode", "stop live", "关闭 live",
                 "关掉live模式", "退出 Live 模式", "把 live 关掉", "结束live"):
        assert lv.is_off(said), said
    for said in ("turn off the lights", "is this live?", "关闭这个窗口", "stop", "live", "怎么停掉这个live mode"):
        assert not lv.is_off(said), said


def test_saying_turn_off_live_ends_it_without_touching_the_desktop():
    import time
    d = FakeDesktop()
    ended = []
    s = session(d)
    s.on_off = lambda: ended.append(True)
    s._on(("heard", "turn off live mode"))
    time.sleep(0.2)
    assert ended == [True] and s._halted and d.calls == []


def test_the_bar_is_told_what_live_is_doing():
    seen = []
    s = session(FakeDesktop())
    s.state = "on"
    s.ui.live = lambda on, phase, mode: seen.append((on, phase, mode))
    s._on(("speech", True)); s._on(("speech", False)); s._on(("heard", "stop"))
    assert [p for _, p, _ in seen] == ["hearing", "thinking", "stopped"] and all(on and m == "drive" for on, _, m in seen)


def test_hearing_is_tuned_for_a_laptop_and_the_persons_language():
    cfg = lv.session_update("hi", speak=False, hearing=lv.hearing_hint({"language": "zh"}))["session"]["audio"]["input"]
    assert cfg["noise_reduction"] == {"type": "far_field"} and cfg["turn_detection"]["threshold"] > 0.5
    assert "普通话" in cfg["transcription"]["prompt"]
    assert lv.hearing_hint({"stt_language": "en"})["language"] == "en"
    assert lv.session_update("hi", speak=True, close_mic=True)["session"]["audio"]["input"]["noise_reduction"]["type"] == "near_field"


def test_every_live_exchange_is_closed_so_the_panel_can_leave():
    events = []
    s = session(FakeDesktop())
    s.on_event = lambda kind, text: events.append(kind)
    s.state = "on"
    s._on(("done", "completed", {}))                 # a reply to nothing (noise): no request was open
    assert events == []
    s._on(("heard", "scroll down")); s._on(("reply", "Scrolled.", False)); s._on(("reply", "", True))
    s._on(("done", "completed", {}))
    assert events == ["you", "say", "result"]
    s._on(("done", "completed", {}))                 # closed once, not twice
    s._on(("heard", "open notes")); s._on(("heard", "stop"))
    assert events == ["you", "say", "result", "you", "you", "result"]
    s._on(("heard", "what is this")); s.stop()       # turning Live off closes what was open
    assert events[-2:] == ["you", "result"]


# ------------------------------------------------------------- the Gemini wire

def gemini(desk, **cfg):
    return session(desk, live_provider="gemini", **cfg)


def test_gemini_setup_message():
    from updraft.livewire import GeminiWire
    w = GeminiWire()
    setup = w.setup("be brief", lv.TOOLS, {"language": "zh"}, speak=False, respond=True, close_mic=False)[0]["setup"]
    assert setup["model"] == "models/gemini-4-live" and setup["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert [f["name"] for f in setup["tools"][0]["functionDeclarations"]] == ["look", "act", "check", "task"]
    assert "Mandarin" in setup["systemInstruction"]["parts"][0]["text"]
    assert setup["sessionResumption"] == {} and "slidingWindow" in setup["contextWindowCompression"]
    assert w.address("gemini-4-live", "k")[1] == {"x-goog-api-key": "k"}
    w.read({"sessionResumptionUpdate": {"resumable": True, "newHandle": "h1"}})       # the next socket carries on
    again = w.setup("be brief", lv.TOOLS, {}, speak=False, respond=True, close_mic=False)[0]["setup"]
    assert again["sessionResumption"] == {"handle": "h1"}


def test_gemini_messages_become_the_same_events():
    from updraft.livewire import GeminiWire
    w = GeminiWire()
    assert w.read({"serverContent": {"inputTranscription": {"text": "向下"}}}) == [("speech", True)]
    assert w.read({"serverContent": {"inputTranscription": {"text": "滚动"}}}) == []
    call = w.read({"toolCall": {"functionCalls": [{"id": "c1", "name": "act", "args": {"lines": ["scroll down 5"]}}]}})
    assert call == [("speech", False), ("heard", "向下滚动"), ("call", "c1", "act", {"lines": ["scroll down 5"]})]
    said = w.read({"serverContent": {"outputTranscription": {"text": "好了"},
                                     "modelTurn": {"parts": [{"inlineData": {"data": "AAAA", "mimeType": "audio/pcm"}}]}}})
    assert said == [("audio", b"\x00\x00\x00"), ("reply", "好了", False)]
    done = w.read({"serverContent": {"turnComplete": True}, "usageMetadata": {"promptTokenCount": 900, "responseTokenCount": 12}})
    assert done == [("reply", "", True), ("done", "completed", {"input_tokens": 900, "output_tokens": 12})]
    assert w.read({"serverContent": {"modelTurn": {"parts": [{"text": "thinking...", "thought": True}]}}}) == []
    assert w.read({"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota"}}) == [("error", "RESOURCE_EXHAUSTED", "quota")]
    assert w.read({"serverContent": {"interrupted": True}}) == [("speech", True)]


def test_gemini_act_goes_through_the_same_gate():
    d = FakeDesktop([el(1, "Button", "Send")])
    s = gemini(d, confirm=None)
    for ev in s.wire.read({"serverContent": {"inputTranscription": {"text": "click send", "finished": True}}}):
        s._on(ev)
    s._tool("look", {})
    out = s._tool("act", {"lines": ["click #1"]})                 # sending needs a yes, and nobody is there to give it
    assert out["stopped"].startswith("denied") and out["results"] == []
    assert not [c for c in d.calls if c[0] == "click"]
    kinds = [next(iter(m)) for m in s.sent]
    assert "realtimeInput" in kinds and "conversation.item.create" not in json.dumps(s.sent)


def test_gemini_stop_word_halts_and_tool_results_still_go_back():
    d = FakeDesktop()
    s = gemini(d)
    for ev in s.wire.read({"serverContent": {"inputTranscription": {"text": "停", "finished": True}}}):
        s._on(ev)
    assert s._halted
    assert "refused" in s._tool("act", {"lines": ["scroll down 5"]})["error"] and d.calls == []
    s._on(("audio", b"\x00\x00"))                                 # what it was still saying is dropped
    assert not s.player._buf
    reply = s.wire.tool_result("c9", "act", "{}", {"error": "refused"}, respond=False)
    assert reply == [{"toolResponse": {"functionResponses": [{"id": "c9", "name": "act", "response": {"error": "refused"}}]}}]


def test_gemini_voice_is_only_played_when_voice_is_on():
    quiet, loud = gemini(FakeDesktop()), gemini(FakeDesktop(), live_voice=True)
    loud.player.feed = lambda pcm: loud.sent.append("played")
    quiet.player.feed = lambda pcm: quiet.sent.append("played")
    quiet._on(("audio", b"\x01\x00")); loud._on(("audio", b"\x01\x00"))
    assert quiet.sent == [] and loud.sent == ["played"]


def test_gemini_cannot_hold_a_reply_so_the_for_me_check_is_off():
    class Yes:
        def ask(self, *a, **k): return 1.0
    assert gemini(FakeDesktop(), decider=Yes(), live_for_me=True).gate_for_me is False
    assert session(FakeDesktop(), decider=Yes(), live_for_me=True).gate_for_me is True


def test_live_follows_the_chosen_service():
    s = gemini(FakeDesktop())
    assert s.model == "gemini-4-live" and s.mic.rate == 16000 and s.wire.recipient == "Google"
    o = session(FakeDesktop())
    assert o.model == "gpt-realtime-2.1" and o.mic.rate == 24000


def test_gemini_chinese_words_lose_the_spaces_so_stop_is_still_stop():
    from updraft.livewire import GeminiWire
    w = GeminiWire()
    w.read({"serverContent": {"inputTranscription": {"text": "请 点击 发送 按钮 。"}}})
    assert w.read({"serverContent": {"turnComplete": True}})[1] == ("heard", "请点击发送按钮。")
    w.read({"serverContent": {"inputTranscription": {"text": "停 下 来"}}})
    heard = w.read({"serverContent": {"turnComplete": True}})[1][1]
    assert lv.is_stop(heard)
    w.read({"serverContent": {"inputTranscription": {"text": "open Safari 浏览器"}}})
    assert w.read({"serverContent": {"turnComplete": True}})[1] == ("heard", "open Safari 浏览器")


def test_gemini_decision_replies_and_which_checker_is_picked():
    from updraft import decide
    ok = {"answers": {"q": {"type": "noul", "noul": 0.91, "confidence": 0.8}}}
    assert decide.gemini_probability(ok) == 0.91
    assert decide.gemini_probability({"answers": {"q": {"type": "choice", "choice": "a"}}}) is None
    assert decide.gemini_probability({"answers": {"q": {"type": "noul", "noul": 1.7}}}) is None
    assert decide.gemini_probability({"promptFeedback": {"blockReason": "SAFETY"}, **ok}) is None
    assert decide.gemini_probability({"answers": []}) is None
    both = {"openai": "o", "gemini": "g"}.get
    assert isinstance(decide.decider_for({"live_provider": "gemini"}, both), decide.GeminiDecider)
    assert isinstance(decide.decider_for({"live_provider": "openai"}, both), decide.Decider)
    assert isinstance(decide.decider_for({"live_provider": "gemini", "decide_provider": "openai"}, both), decide.Decider)
    assert isinstance(decide.decider_for({"live_provider": "gemini"}, {"openai": "o"}.get), decide.Decider)
    assert decide.decider_for({}, {}.get) is None
    assert decide.decider_for({"decide_provider": "gemini"}, {"openai": "o"}.get) is None


def test_an_exchange_whose_action_failed_does_not_end_as_done():
    d = FakeDesktop()
    def blocked(direction, n):
        raise OSError("macOS has not allowed Updraft to control this Mac.")
    d.scroll = blocked
    s = session(d, mode="drive")
    events = []
    s.on_event = lambda kind, text: events.append((kind, text))
    s._on(("heard", "scroll down"))
    out = s._tool("act", {"lines": ["scroll down 5"]})
    assert out["results"][0].split(" -> ", 1)[1].startswith("failed")
    s._on(("done", "completed", {}))
    kind, text = events[-1]
    assert kind == "result" and text.startswith("error") and "not allowed" in text
    # the same request, once the action works, ends as done
    d.scroll = lambda direction, n: d.calls.append(("scroll", direction, n))
    s._on(("heard", "scroll down"))
    s._tool("act", {"lines": ["scroll down 5"]})
    s._on(("done", "completed", {}))
    assert events[-1] == ("result", "ok: " + lv.L("完成", "Done"))


def test_failed_steps_are_drawn_as_failed():
    from updraft.safety import went_wrong
    for bad in ("failed: macOS has not allowed Updraft", "refused: only http links", "error: x", "you said no", "Stopped (user)"):
        assert went_wrong(bad), bad
    for fine in ("ok", "opened Claude", "dry run, nothing pressed", "typed 5 characters"):
        assert not went_wrong(fine), fine
    qml = (Path(lv.__file__).parent / "overlay.qml").read_text(encoding="utf-8")
    assert "refused|error|failed|" in qml                           # the panel uses the same list


def test_a_pushed_look_carries_its_controls_on_both_services_and_the_pause_is_a_setting():
    from updraft.livewire import GeminiWire, OpenAIWire, silence_ms
    g = GeminiWire().image("img_1", "AAAA", "[the screen now, from Updraft]\n#1 Edit Search")
    assert "video" in g[0]["realtimeInput"]
    turn = g[1]["clientContent"]                                   # the words ride along and ask for no reply
    assert "#1 Edit Search" in turn["turns"][0]["parts"][0]["text"] and turn["turnComplete"] is False
    assert len(GeminiWire().image("img_1", "AAAA", None)) == 1     # an asked-for look answers through the tool result
    setup = GeminiWire().setup("p", lv.TOOLS, {"live_silence_ms": 450}, speak=False, respond=True, close_mic=False)[0]["setup"]
    assert setup["realtimeInputConfig"]["automaticActivityDetection"]["silenceDurationMs"] == 450
    update = OpenAIWire().setup("p", lv.TOOLS, {}, speak=False, respond=True, close_mic=False)[0]
    assert update["session"]["audio"]["input"]["turn_detection"]["silence_duration_ms"] == 300
    assert silence_ms({"live_silence_ms": 5}) == 150 and silence_ms({"live_silence_ms": "x"}) == 300
    assert "without calling `look` first" in lv.PROMPT


def test_talking_brings_a_look_the_model_can_act_on_without_asking():
    d = FakeDesktop([el(1, "Edit", "Search")])
    s = gemini(d)
    s._last_view = 0.0
    s._on(("speech", True))
    job = s._jobs.get_nowait()
    assert job == ("glance",)
    s._show(*s.agent.view(), respond_with="")                      # what the worker does with that job
    assert any("clientContent" in m for m in s.sent)
    s._on(("heard", "click search"))
    out = s._tool("act", {"lines": ["click #1"]})                  # no look call in between
    assert out["results"] == ["click #1 -> ok"]


def test_words_the_person_says_often_reach_the_transcriber_and_the_model():
    cfg = {"language": "zh", "live_words": "JEPA， Updraft,  , 捷豹、Claude Code"}
    assert lv.spoken_words(cfg) == ["JEPA", "Updraft", "捷豹", "Claude Code"]
    hint = lv.hearing_hint(cfg)
    assert "JEPA" in hint["prompt"] and "Claude Code" in hint["prompt"] and "普通话" in hint["prompt"]
    assert "JEPA" in lv.hearing_hint({"stt_language": "en", "live_words": "JEPA"})["prompt"]   # also with a fixed language
    assert "JEPA" in lv.words_note(cfg)
    assert lv.words_note({}) == "" and "prompt" not in lv.hearing_hint({"stt_language": "en"})
    assert len(lv.spoken_words({"live_words": ",".join(f"w{i}" for i in range(99))})) == 40      # a list, not an essay


# ------------------------------------------------------------- hold-to-talk

class _Loop:
    def call_soon_threadsafe(self, fn, *a):
        fn(*a)


class _Queue(list):
    def full(self):
        return False

    def put_nowait(self, x):
        self.append(x)


def _wired(s):
    s._loop, s._audio, s._ws = _Loop(), _Queue(), object()
    return s._audio


def test_hold_to_talk_sends_the_room_only_while_the_key_is_down():
    s = session(FakeDesktop(), live_listen="hold", talk_key="right option")
    q = _wired(s)
    voice = b"\x01\x02" * 80
    s._on_mic(voice)
    assert q[-1] == bytes(len(voice))                  # key up: silence of the same length, never the room
    s.talk(True)
    s._on_mic(voice)
    assert q[-1] == voice
    s.talk(False)
    s._on_mic(voice)
    assert q[-1] == voice                              # a moment of tail, so the last word is not clipped
    s._open_until = 0.0
    s._on_mic(voice)
    assert q[-1] == bytes(len(voice))


def test_always_listening_ignores_the_key_and_the_two_ways_switch_while_live_is_on():
    s = session(FakeDesktop())
    q = _wired(s)
    voice = b"\x05" * 64
    s.talk(True); s.talk(False)                        # the key is not a microphone switch here
    s._on_mic(voice)
    assert s.listen == "always" and q[-1] == voice
    s.set_listen("hold")
    s._on_mic(voice)
    assert q[-1] == bytes(len(voice))
    s.set_listen("always")
    s._on_mic(voice)
    assert q[-1] == voice
    assert session(FakeDesktop(), live_listen="nonsense").listen == "always"


def test_the_live_bar_names_the_key_to_hold():
    shown = []

    class Bar:
        def live(self, on, phase="", mode=""):
            shown.append(phase)

        def __getattr__(self, name):
            return lambda *a, **k: None
    s = session(FakeDesktop(), live_listen="hold", talk_key="right option")
    s.ui = Bar()
    s._phase("listening")
    assert shown[-1] == "hold:Right Option"
    s.talk(True)
    assert shown[-1] == "hearing"
    s.talk(False)
    assert shown[-1] == "hold:Right Option"
    s._phase("working")
    assert shown[-1] == "working"


def test_holding_the_key_means_it_was_for_updraft_so_the_check_is_skipped():
    class Yes:
        asked = 0

        def ask(self, *a, **k):
            Yes.asked += 1
            return 1.0
    s = session(FakeDesktop(), decider=Yes(), live_for_me=True, live_listen="hold")
    assert s.gate_for_me
    s._on(("heard", "scroll down please"))
    assert s._jobs.empty() and {"type": "response.create"} in s.sent and Yes.asked == 0
    s.set_listen("always")
    s._on(("heard", "scroll down please"))
    assert not s._jobs.empty() and s._jobs.get()[0] == "for_me"


def test_a_reply_goes_to_the_side_panel_and_not_also_to_the_middle_of_the_screen():
    def run(**cfg):
        bubble, panel = [], []
        s = session(FakeDesktop(), **cfg)
        s.on_event = lambda kind, text: panel.append((kind, text))
        s.ui.say = lambda text: bubble.append(text)
        s._on(("reply", "All done.", True))
        a = Agent({"mode": "drive", **cfg}, FakeDesktop(), None, on_event=lambda kind, text: panel.append((kind, text)))
        a.ui.say = lambda text: bubble.append(text)
        a.lines(['say "Here it is."'], "show me")
        return bubble, [t for k, t in panel if k == "say"]
    assert run() == ([], ["All done.", "Here it is."])
    assert run(side_panel=False) == (["All done.", "Here it is."], ["All done.", "Here it is."])   # no panel: the bubble stays
    quiet = Agent({"mode": "drive"}, FakeDesktop(), None)           # nobody records replies (the tool server): the bubble stays
    said = []
    quiet.ui.say = lambda text: said.append(text)
    quiet.lines(['say "Hello."'], "hi")
    assert said == ["Hello."]


def test_the_transcriber_is_a_setting_with_a_default():
    from updraft import config, live as lv
    assert config.DEFAULTS["live_transcribe"] == ""
    assert lv.hearing_hint({})["model"] == "gpt-4o-transcribe"
    assert lv.hearing_hint({"live_transcribe": "gpt-live-transcribe"})["model"] == "gpt-live-transcribe"
