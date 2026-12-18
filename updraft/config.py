"""Settings, kept in ~/.updraft/config.json. API keys are never stored here:
they live in Windows Credential Manager (see `keys`) or the environment."""
from __future__ import annotations

import json
import os
from pathlib import Path

HOME = Path(os.environ.get("UPDRAFT_HOME") or Path.home() / ".updraft")
PATH = HOME / "config.json"

DEFAULTS = {
    "provider": "auto",          # auto | demo | anthropic:<model> | claude-cli:<model> |
                                 # openai:<model> | openrouter:<model> | ollama:<model> | compatible:<model>
    "base_url": "",              # for compatible:
    "effort": "low",             # anthropic: low | medium | high
    "mode": "dry-run",           # dry-run | drive | guide
    "talk_key": "right ctrl",    # hold to talk
    "ask_key": "f9",             # tap to type a request
    "stt_model": "small",        # faster-whisper model: tiny | base | small | medium | large-v3
    "stt_language": "",          # "" = detect; or en, zh, ...
    "speak_replies": False,
    "confirm_risky": True,
    "max_steps": 25,
    "consent": [], "transcript": True, "side_panel": True, "panel_seconds": 60, "edge_glow": True, "language": "zh", "smooth_ui": True, "pointer_dot": False,               # services you agreed may receive your screen
}

KEY_ENV = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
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


def get_key(vendor: str) -> str:
    """A key from the environment, else from Windows Credential Manager."""
    env = KEY_ENV.get(vendor, "")
    if env and os.environ.get(env):
        return os.environ[env]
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
