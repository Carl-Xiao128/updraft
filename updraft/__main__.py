"""Command line.

    updraft                      start the tray app
    updraft run "scroll down"    one request, then exit
    updraft doctor               what works, what is missing, how to fix it
    updraft set mode drive       change a setting
    updraft key set anthropic    save an API key in the system's credential store
    updraft transcribe a.wav     speech to text on this PC
"""
from __future__ import annotations

import argparse
import sys
import threading
import time

from . import __version__, config, providers
from .platform import elements, system
from .platform import name as platform_name


def main(argv: list[str] | None = None) -> int:
    # The packaged app is one program: these two start it as one of its own helpers.
    first = (sys.argv[1:] if argv is None else argv)[:1]
    if first == ["--fx"]:
        from . import fx
        return fx.main()
    if first == ["--mcp"]:
        from . import mcp_server
        return mcp_server.main()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(prog="updraft", description="Talk, it clicks. A voice and screen agent for Windows and macOS.")
    ap.add_argument("--version", action="version", version=f"updraft {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("app", help="start the tray app (the default)")
    r = sub.add_parser("run", help="run one request and exit")
    r.add_argument("text")
    r.add_argument("--mode", choices=("dry-run", "drive", "guide"))
    r.add_argument("--provider")
    r.add_argument("--yes", action="store_true", help="agree to share the screen with the chosen model")
    r.add_argument("--hold", type=float, default=2.5, help="seconds to keep the overlay up afterwards")
    doc = sub.add_parser("doctor", help="check the setup")
    doc.add_argument("--ask", action="store_true", help="have the system ask for the permissions that are missing")
    s = sub.add_parser("set", help="change a setting")
    s.add_argument("name")
    s.add_argument("value")
    sub.add_parser("config", help="show the settings")
    sub.add_parser("history", help="print every past request with its actions and replies")
    w = sub.add_parser("watch", help="show live what you say, what Updraft does and what it answers")
    w.add_argument("--last", type=int, default=20, help="earlier lines to show first")
    k = sub.add_parser("key", help="save or delete an API key")
    k.add_argument("action", choices=("set", "delete"))
    k.add_argument("vendor", choices=sorted(config.KEY_ENV))
    t = sub.add_parser("transcribe", help="speech to text for a WAV file")
    t.add_argument("wav")
    args = ap.parse_args(argv)

    if args.cmd in (None, "app"):
        system.prepare_process()
        from .app import App, already_running
        if already_running():
            print("Updraft is already running (look in the tray).")
            return 1
        App().run()
        return 0
    if args.cmd == "history":
        from . import history
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        print(history.as_text(history.load()) or "No history yet.")
        return 0
    if args.cmd == "watch":
        return cmd_watch(args.last)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "doctor":
        return cmd_doctor(args.ask)
    if args.cmd == "config":
        print(config.PATH)
        for name, value in config.load().items():
            print(f"  {name} = {value!r}")
        return 0
    if args.cmd == "set":
        return cmd_set(args.name, args.value)
    if args.cmd == "key":
        if args.action == "delete":
            config.delete_key(args.vendor)
            print(f"Deleted the {args.vendor} key.")
            return 0
        import getpass
        value = getpass.getpass(f"Paste the {args.vendor} key (it is not shown): ").strip()
        if not value:
            print("Nothing saved.")
            return 1
        config.set_key(args.vendor, value)
        print(f"Saved in the system's credential store under 'updraft' / '{args.vendor}'.")
        return 0
    if args.cmd == "transcribe":
        from .voice import Transcriber, read_wav
        cfg = config.load()
        tr = Transcriber(cfg["stt_model"], cfg["stt_language"])
        t0 = time.monotonic()
        device = tr.load()
        t1 = time.monotonic()
        text = tr.transcribe(read_wav(args.wav))
        print(text)
        print(f"[{cfg['stt_model']} on {device}: load {t1 - t0:.1f}s, transcribe {time.monotonic() - t1:.2f}s]",
              file=sys.stderr)
        return 0
    return 2


def cmd_set(name: str, value: str) -> int:
    cfg = config.load()
    if name not in config.DEFAULTS or name == "consent":
        print(f"Unknown setting {name!r}. Settings: {', '.join(k for k in config.DEFAULTS if k != 'consent')}")
        return 2
    default = config.DEFAULTS[name]
    if isinstance(default, bool):
        parsed = value.lower() in ("1", "true", "yes", "on")
    elif isinstance(default, int):
        parsed = int(value)
    else:
        parsed = value
    if name == "live_listen" and parsed not in ("always", "hold"):
        print("live_listen is always or hold")
        return 2
    if name == "confirm":
        from .safety import CONFIRM_LEVELS
        if parsed not in CONFIRM_LEVELS:
            print(f"confirm is one of: {', '.join(CONFIRM_LEVELS)}")
            return 2
    if name == "mode" and parsed not in ("dry-run", "drive", "guide"):
        print("mode is dry-run, drive or guide")
        return 2
    if name in ("talk_key", "ask_key") and str(parsed).lower() not in system.KEY_NAMES:
        print(f"Unknown key. Try one of: {', '.join(sorted(system.KEY_NAMES))}")
        return 2
    if name == "provider" and parsed != "auto":
        try:
            providers.make(parsed, cfg)
        except providers.ProviderError as e:
            print(e)
            return 2
    cfg[name] = parsed
    config.save(cfg)
    print(f"{name} = {parsed!r}")
    return 0


def cmd_watch(last: int) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    path = config.HOME / "transcript.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    print(f"Updraft live record ({path}). Ctrl+C to close.\n", flush=True)
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f.readlines()[-last:] if last > 0 else []:
                print(line, end="")
            sys.stdout.flush()
            while True:
                line = f.readline()
                if line:
                    print(line, end="", flush=True)
                else:
                    time.sleep(0.2)
    except KeyboardInterrupt:
        return 0


def cmd_run(args) -> int:
    system.prepare_process()
    from .app import App
    cfg = config.load()
    if args.mode:
        cfg["mode"] = args.mode
    if args.provider:
        cfg["provider"] = args.provider
    app = App(cfg, tray=False)
    if args.yes:
        try:
            who = providers.make(cfg["provider"], cfg).recipient
        except providers.ProviderError as e:
            print(e, file=sys.stderr)
            return 1
        if who and who not in cfg["consent"]:
            cfg["consent"].append(who)
    code = {"v": 1}

    def go() -> None:
        try:
            for _ in range(1200):                 # up to 10 minutes
                if app.results:
                    break
                time.sleep(0.5)
            if app.results:
                res = app.results[0]
                for step in res.steps:
                    print("  " + step)
                for said in res.said:
                    print("says: " + said)
                print(("OK: " if res.ok else f"STOPPED ({res.stopped}): ") + res.summary)
                code["v"] = 0 if res.ok or res.stopped == "user" else 1
            time.sleep(args.hold)
        finally:
            app.quit()

    app.start()
    app.submit(args.text)
    threading.Thread(target=go, daemon=True).start()
    app.overlay.run()
    return code["v"]


def cmd_doctor(ask: bool = False) -> int:
    system.prepare_process()
    cfg = config.load()
    problems: list[str] = []

    def line(ok: bool, what: str, fix: str = "") -> None:
        print(("  ok   " if ok else "  FIX  ") + what)
        if not ok and fix:
            problems.append(fix)

    print(f"Updraft {__version__}   settings: {config.PATH}")
    permissions = system.checks(ask)
    if permissions:
        print("Permissions")
        for ok, what, fix in permissions:
            line(ok, what, fix)
    print("Model")
    spec = cfg["provider"]
    resolved = providers.resolve_auto() if spec == "auto" else spec
    print(f"  provider = {spec}" + (f" -> {resolved}" if spec == "auto" else ""))
    line(bool(config.get_key("anthropic")), "Anthropic API key (environment or Credential Manager)")
    cli = providers.ClaudeCLI.exe()
    signed = providers.cli_signed_in() if cli else False
    from .livewire import wire_for
    wire = wire_for(cfg)
    line(bool(config.get_key(wire.key_name)),
         f"{wire.recipient} API key, for Live mode (live_provider = {wire.name}, "
         f"model {cfg.get('live_model') or wire.default_model})",
         f"Live mode needs a {wire.recipient} key: `updraft key set {wire.key_name}` or a line in .env, "
         "then `updraft set live true` or the menu.")
    line(bool(cli), "Claude Code command installed")
    line(signed, "Claude Code signed in (lets Updraft use your Claude plan, no API key)")
    if resolved == "demo":
        problems.append("No model is set up, so Updraft uses the scripted demo. Pick one:\n"
                        "      - your Claude plan: run `claude` in a terminal, type /login, then restart Updraft\n"
                        "      - an Anthropic API key: `updraft key set anthropic`\n"
                        "      - a local model: install Ollama, pull a vision model, then\n"
                        "        `updraft set provider ollama:<model>` (nothing leaves this PC)")
    print("Screen")
    try:
        from . import screen
        f = screen.capture("high")
        line(True, f"capture works: {f.width}x{f.height} screen, sent to the model as {f.size[0]}x{f.size[1]}")
    except Exception as e:
        line(False, f"capture failed: {e}", "Screen capture failed; is this a remote or locked session?")
    try:
        ok = elements.init_thread()
        n = len(elements.snapshot()) if ok else 0
        fg = system.foreground()
        ok = ok and (n > 0 or not permissions)
        line(ok, f"accessibility works: {n} elements in “{fg['title'][:50]}” ({fg['process']})",
             "No controls could be read from the front window; clicks will use coordinates only.")
    except Exception as e:
        line(False, f"accessibility failed: {e}")
    print("Voice")
    try:
        import sounddevice as sd
        dev = sd.query_devices(kind="input")
        line(True, f"microphone: {dev['name']}")
    except Exception as e:
        line(False, f"no microphone: {e}", "No microphone found; use the type box instead.")
    try:
        from faster_whisper.utils import download_model
        download_model(cfg["stt_model"], local_files_only=True)
        line(True, f"speech model '{cfg['stt_model']}' is downloaded (speech stays on this PC)")
    except Exception:
        line(False, f"speech model '{cfg['stt_model']}' is not downloaded yet",
             f"The speech model '{cfg['stt_model']}' downloads once, the first time you talk "
             "(a few hundred MB from Hugging Face).")
    print("Keys")
    watch = system.KeyboardWatch(system.key_code(cfg["talk_key"], config.DEFAULTS["talk_key"]),
                                 system.key_code(cfg["ask_key"], config.DEFAULTS["ask_key"]),
                                 lambda: None, lambda d: None, lambda: None)
    watch.start()
    line(watch.alive, f"keyboard hook works (talk: hold {cfg['talk_key']}, type: {cfg['ask_key']}, stop: Esc twice)",
         "The keyboard hook could not start; the hotkeys and Esc-twice will not work.")
    watch.stop()
    print(f"Mode\n  {cfg['mode']}")
    if platform_name == "windows":
        print("Note\n  While an administrator window is in front, Windows hides keys from Updraft, so\n"
              "  Esc twice and the talk key do not reach it, and it cannot click there.")
    if problems:
        print("\nTo fix:")
        for p in problems:
            print("  - " + p)
    else:
        print("\nEverything is ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
