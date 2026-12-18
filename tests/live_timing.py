"""How long Live takes from the end of a spoken request to the first action, against the real service.

Run:  .venv/bin/python tests/live_timing.py [gemini|openai] [runs]
Needs the service's key. The voice is synthesized with the macOS `say` command and the desktop is the
fake one from the unit tests: nothing is clicked or typed for real. Costs a few thousand tokens.
"""
import os
import subprocess
import sys
import tempfile
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.fakes import FakeDesktop, el          # noqa: E402
from updraft import config, live as lv           # noqa: E402
from updraft.agent import Agent                  # noqa: E402
from updraft.livewire import wire_for            # noqa: E402

PHRASES = ["Please scroll down.", "Click the search field and type hello."]


def voice(text: str, rate: int) -> bytes:
    folder = tempfile.mkdtemp(prefix="updraft-timing-")
    aiff, wav = os.path.join(folder, "a.aiff"), os.path.join(folder, "a.wav")
    subprocess.run(["say", "-o", aiff, text], check=True)
    subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{rate}", "-c", "1", aiff, wav], check=True)
    with wave.open(wav) as w:
        return w.readframes(w.getnframes())


def one(provider: str, text: str) -> dict:
    cfg = {**config.DEFAULTS, "mode": "drive", "live_provider": provider, "language": "en", "live_voice": False,
           "live_for_me": False, "consent": []}
    wire = wire_for(cfg)
    desk = FakeDesktop([el(1, "Edit", "Search"), el(2, "Button", "Go")])
    agent = Agent(cfg, desk, None, confirm=lambda *a, **k: False)
    s = lv.Live(cfg, config.get_key(wire.key_name), agent, desk, agent.ui, microphone=False)
    marks, t0, notes = [], [0.0], []
    on, tool = s._on, s._tool

    def seen(ev):
        if ev[0] in ("speech", "heard", "call", "done"):
            marks.append((time.monotonic(), ev[0] + (":" + str(ev[1]) if ev[0] == "speech" else ":" + ev[2] if ev[0] == "call" else "")))
        on(ev)

    def ran(name, args):
        out = tool(name, args)
        marks.append((time.monotonic(), "ran:" + name))
        notes.append(f"{name} {args.get('lines') if args else args} -> " + str({k: v for k, v in out.items() if k != 'screen'})[:160])
        return out
    s._on, s._tool = seen, ran
    for name in ("click", "scroll", "type_text", "set_value", "key"):       # when the desktop was first touched
        real = getattr(desk, name, None)
        if real is not None:
            setattr(desk, name, lambda *a, _real=real, **k: (marks.append((time.monotonic(), "desk")), _real(*a, **k))[1])
    s.start()
    end = time.monotonic() + 20
    while s.state != "on" and time.monotonic() < end:
        time.sleep(0.05)
    if s.state != "on":
        s.stop()
        return {"error": f"not connected: {s.state} {s.why}"}
    time.sleep(1.0)
    rate = wire.mic_rate
    pcm, step = voice(text, rate), rate // 25 * 2            # 40 ms of 16-bit sound
    quiet = b"\x00" * step
    for i in range(0, len(pcm), step):
        s._on_mic(pcm[i:i + step], force=True)
        time.sleep(0.04)
    t0[0] = time.monotonic()                                  # the last sound has been sent
    stop_at = t0[0] + 20
    while time.monotonic() < stop_at:
        s._on_mic(quiet, force=True)
        time.sleep(0.04)
        if any(k == "done" for t, k in marks if t > t0[0]) and s._jobs.empty() and not any(
                k.startswith("call") for t, k in marks[-1:]) and time.monotonic() - marks[-1][0] > 1.5:
            break
    s.stop()

    def first(kind):
        return next((round(t - t0[0], 2) for t, k in marks if k.startswith(kind) and t > t0[0] - 0.5), None)
    return {"turn ended": first("speech:False"), "first call": first("call"), "first call is": next(
                (k[5:] for t, k in marks if k.startswith("call")), None),
            "desktop touched": first("desk"), "act answered": first("ran:act"), "calls": [k[5:] for t, k in marks if k.startswith("call")],
            "did": [c[0] for c in desk.calls], "tokens in": s.usage["in"], "notes": notes}


if __name__ == "__main__":
    provider = sys.argv[1] if len(sys.argv) > 1 else "gemini"
    runs = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    print("seconds after the last sound was sent;", provider)
    for text in PHRASES:
        for _ in range(runs):
            print(f"  {text!r}: {one(provider, text)}", flush=True)
