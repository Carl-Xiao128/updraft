"""The first-run setup: what it shows, how a key is checked and kept. No real service, no real keychain."""
import os
import stat

from updraft import config, setup


def test_setup_shows_itself_only_to_someone_with_nothing_set_up():
    none = lambda vendor: ""
    assert setup.needed({}, none) is True
    assert setup.needed({"setup_done": True}, none) is False            # they closed it knowingly: do not nag
    assert setup.needed({}, lambda vendor: "k" if vendor == "gemini" else "") is False


def test_what_the_window_is_told_never_contains_a_key():
    secret = "sk-very-secret-value-000000"
    checks = lambda: [(True, "Accessibility: send clicks and keys", "fix"), (False, "Screen Recording: see windows", "fix")]
    s = setup.state({"live_provider": "gemini", "live_model": "m"}, lambda v: secret if v == "openai" else "", checks,
                    planner="claude-cli:opus", can_restart=True)
    assert secret not in repr(s)
    assert s["keys"] == {"openai": True, "gemini": False} and s["service"] == "gemini"
    assert s["permissions"] == [{"name": "Accessibility", "what": "send clicks and keys", "ok": True},
                                {"name": "Screen Recording", "what": "see windows", "ok": False}]
    assert s["planner"] == "claude-cli:opus" and s["can_restart"] is True and s["live_model"] == "m"
    assert setup.state({"live_provider": "elsewhere"}, lambda v: "")["service"] == "openai"


def test_a_key_is_checked_with_its_own_service_and_travels_in_a_header():
    seen = []

    def fetch(status):
        def go(url, headers):
            seen.append((url, headers))
            return status
        return go
    key = "sk-test-0123456789abcdef"
    assert setup.check_key("openai", key, fetch(200)) == ("ok", "")
    assert setup.check_key("gemini", key, fetch(200))[0] == "ok"
    assert seen[0][0].startswith("https://api.openai.com/") and seen[1][0].startswith("https://generativelanguage.googleapis.com/")
    assert all(key not in url for url, _ in seen)                        # never in an address
    assert seen[0][1] == {"Authorization": "Bearer " + key} and seen[1][1] == {"x-goog-api-key": key}
    assert setup.check_key("openai", key, fetch(401))[0] == "refused"
    assert setup.check_key("openai", key, fetch(503))[0] == "unreachable"

    def down(url, headers):
        raise OSError("no network")
    assert setup.check_key("openai", key, down)[0] == "unreachable"
    before = len(seen)
    assert setup.check_key("openai", "short", fetch(200))[0] == "refused"
    assert setup.check_key("openai", "has a space in it 123", fetch(200))[0] == "refused"
    assert setup.check_key("someone-else", key, fetch(200))[0] == "refused"
    assert len(seen) == before                                           # nothing was sent for those
    assert all(key not in why for _, why in (setup.check_key("openai", key, fetch(401)), setup.check_key("openai", key, down)))


def test_a_key_goes_to_the_credential_store_or_else_to_a_private_file(tmp_path):
    kept = {}
    assert setup.save_key("openai", " sk-one-0123456789 ", home=tmp_path, store=kept.__setitem__) == "store"
    assert kept == {"openai": "sk-one-0123456789"} and not (tmp_path / ".env").exists()

    def broken(vendor, key):
        raise OSError("no store here")
    (tmp_path / ".env").write_text("# mine\nGEMINI_API_KEY=g-keep-0123456789\nOPENAI_API_KEY=old\n", encoding="utf-8")
    assert setup.save_key("openai", "sk-two-0123456789", home=tmp_path, store=broken) == "file"
    found = config.read_env_file(tmp_path / ".env")
    assert found == {"GEMINI_API_KEY": "g-keep-0123456789", "OPENAI_API_KEY": "sk-two-0123456789"}   # replaced, the other kept
    assert (tmp_path / ".env").read_text(encoding="utf-8").count("OPENAI_API_KEY") == 1
    if os.name != "nt":
        assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def test_setup_buttons_reach_the_app_and_every_system_can_be_asked_to_start_again():
    from updraft.fxlink import Fx
    from updraft.platform import system, unsupported
    got = []
    fx = Fx(None)
    fx.on_setup = got.append
    fx._answer({"t": "setup", "what": "service", "value": "gemini"})
    assert got == [{"t": "setup", "what": "service", "value": "gemini"}]
    assert unsupported.relaunch() is False and system.relaunch(start=False) in (True, False)


def test_the_planner_is_a_choice_and_says_whether_it_can_run():
    from updraft import setup as s
    specs = [spec for spec, _ in s.PLANNERS]
    assert specs[0] == "auto" and "openai:gpt-6.3-astra" in specs
    no_key, has_key = (lambda vendor: None), (lambda vendor: "k" * 20 if vendor == "openai" else None)
    assert s.planner_ready("openai:gpt-6.3-astra", no_key) is False and s.planner_ready("openai:gpt-6.3-astra", has_key) is True
    # automatic runs on an OpenAI key or on Claude; with neither there is nothing to run it with
    assert s.planner_ready("auto", has_key, claude_ready=False) is True and s.planner_ready("auto", no_key, claude_ready=True) is True
    assert s.planner_ready("auto", no_key, claude_ready=False) is False
    assert s.planner_ready("claude-cli:opus", has_key, claude_ready=False) is False
    assert s.planner_ready("ollama:llama", no_key) is True                       # a local model needs nothing

    st = s.state({"provider": "openai:gpt-6.3-astra"}, get_key=has_key, claude_ready=False)
    assert st["planner_spec"] == "openai:gpt-6.3-astra"
    assert [(p["spec"], p["ok"]) for p in st["planners"]] == [("auto", True), ("openai:gpt-6.3-astra", True), ("claude-cli:opus", False)]
    st = s.state({"provider": "ollama:llama"}, get_key=no_key)                   # one set by hand is kept and shown
    assert st["planners"][-1] == {"spec": "ollama:llama", "label": "ollama:llama", "ok": True}
    assert "k" * 20 not in str(st)


def test_choosing_a_planner_saves_it_and_only_offered_ones_are_taken(monkeypatch):
    from updraft import app as app_mod, config
    saved, shown = [], []

    class Quiet:
        def status(self, *a, **k): shown.append(a)
        def setup(self, **k): shown.append(("setup", k)); return True
    a = app_mod.App.__new__(app_mod.App)
    a.cfg, a.overlay, a._provider, a._tray = {"provider": "auto"}, Quiet(), object(), None
    a._claude_seen = (10 ** 12, True)
    a.note = lambda *x, **k: None
    a._menu_changed = lambda: None
    monkeypatch.setattr(config, "save", lambda cfg: saved.append(dict(cfg)))
    monkeypatch.setattr(config, "get_key", lambda vendor: "k" * 20)
    a.set_planner("rm -rf:evil")
    assert not saved and a.cfg["provider"] == "auto"                             # not one of the offered ones
    a.set_planner("openai:gpt-6.3-astra")
    assert saved[-1]["provider"] == "openai:gpt-6.3-astra" and a._provider is None      # the next job builds the new one
    a._setup_do({"what": "planner", "value": "auto"})
    assert a.cfg["provider"] == "auto"


def test_automatic_prefers_the_openai_planner_when_there_is_an_openai_key(monkeypatch):
    from updraft import config, providers
    keys = {"openai": "k" * 20, "anthropic": "a" * 20}
    monkeypatch.setattr(config, "get_key", lambda vendor: keys.get(vendor))
    monkeypatch.setattr(providers, "cli_signed_in", lambda: True)
    assert providers.resolve_auto() == "openai:gpt-6.3-astra"
    del keys["openai"]
    assert providers.resolve_auto() == "anthropic:claude-opus-5-5"
    del keys["anthropic"]
    assert providers.resolve_auto() == "claude-cli:opus" and providers.claude_ready() is True
    monkeypatch.setattr(providers, "cli_signed_in", lambda: False)
    assert providers.resolve_auto() == "demo" and providers.claude_ready() is False
