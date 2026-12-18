"""Settings, kept in ~/.updraft/config.json. API keys are never stored here:
they live in the environment, in a `.env` file that git ignores (in the
checkout or in ~/.updraft), or in the system's credential store (Windows
Credential Manager, the macOS Keychain); see `get_key`."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .platform import system

HOME = Path(os.environ.get("UPDRAFT_HOME") or Path.home() / ".updraft")
PATH = HOME / "config.json"

DEFAULTS = {
    "provider": "auto",          # auto | demo | anthropic:<model> | claude-cli:<model> |
                                 # openai:<model> | openrouter:<model> | ollama:<model> | compatible:<model>
    "base_url": "",              # for compatible:
    "effort": "low",             # anthropic: low | medium | high
    "mode": "drive",             # drive (really acts; `confirm` says when it asks first) | dry-run | guide
    "talk_key": system.DEFAULT_KEYS["talk_key"],    # hold to talk: right ctrl (Windows), right option (macOS)
    "ask_key": system.DEFAULT_KEYS["ask_key"],      # tap to type a request
    "stt_model": "small",        # faster-whisper model: tiny | base | small | medium | large-v3
    "stt_language": "",          # "" = detect; or en, zh, ...
    "speak_replies": False,
    "confirm_risky": True,
    "confirm": "risky",          # when Updraft stops to ask: always | risky (only what cannot be undone or runs something) | never
    "max_steps": 25,
    "live": False,               # start listening as soon as the app starts (the menu turns it on and off too)
    "live_provider": "openai", "live_model": "", "decide_provider": "auto", "decide_model": "",            # realtime model; "" = gpt-realtime-2.1 (gpt-realtime-2.1-mini costs less)
    "live_voice": False,         # the model answers aloud (off: its answers are written on screen)
    "live_voice_name": "marin",
    "live_headphones": False,    # with headphones the microphone can stay open while it talks
    "setup_done": False,         # the first-run setup window has been finished
    "hide_from_capture": False,  # true: Updraft's panel and bar never appear in screenshots or screen sharing (Windows: the pictures for the model cover them instead)
    "live_listen": "always",     # how Live hears you: always (open microphone) | hold (only while the talk key is down)
    "live_words": "",            # names and terms you say often, separated by commas, so they are heard right
    "live_transcribe": "",       # OpenAI Live: the model that writes down what you said; empty is gpt-4o-transcribe
    "live_silence_ms": 300,      # quiet after speech before the turn counts as finished; raise it if you get cut off
    "live_for_me": False,        # a fast check, before each reply, that the sentence was meant for Updraft
    "consent": [], "transcript": True, "side_panel": True, "panel_seconds": 60, "edge_glow": True, "language": "en", "smooth_ui": True, "pointer_dot": False,               # services you agreed may receive your screen
}

KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "compatible": "OPENAI_COMPATIBLE_API_KEY",
    "ollama": "OLLAMA_API_KEY",
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            cfg.update({k: v for k, v in data.items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg: dict) -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: cfg[k] for k in DEFAULTS if k in cfg}, indent=2), encoding="utf-8")
    tmp.replace(PATH)


ENV_FILES = (Path(__file__).resolve().parent.parent / ".env", HOME / ".env")
QUOTES = ("'", '"')


def read_env_file(path: Path) -> dict[str, str]:
    """The API keys in a .env file: NAME=value lines for the names in KEY_ENV, nothing else.
    They are handed to whoever asks through `get_key`; they are not put into the environment,
    so programs Updraft starts do not inherit them."""
    found: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return found
    wanted = set(KEY_ENV.values())
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, eq, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if not eq or name not in wanted:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in QUOTES:
            value = value[1:-1]
        if value:
            found.setdefault(name, value)
    return found


def get_key(vendor: str) -> str:
    """A key from the environment, else a .env file, else the system's credential store."""
    env = KEY_ENV.get(vendor, "")
    if env and os.environ.get(env):
        return os.environ[env]
    for path in ENV_FILES:
        value = read_env_file(path).get(env)
        if value:
            return value
    try:
        import keyring
        return keyring.get_password("updraft", vendor) or ""
    except Exception:
        return ""


def set_key(vendor: str, value: str) -> None:
    import keyring
    keyring.set_password("updraft", vendor, value)


def delete_key(vendor: str) -> None:
    import keyring
    try:
        keyring.delete_password("updraft", vendor)
    except Exception:
        pass
