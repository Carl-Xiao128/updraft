"""First-run setup: which Live service, its key, the permissions the system wants.

The window is in dialogs.qml (drawn by the interface process); this is what it shows and what
its buttons do. A key typed there is checked against its own service, stored, and never written
to a log or sent anywhere else.
"""
from __future__ import annotations

import os
from pathlib import Path

from . import config

# The services Live can talk to. `check` is one harmless request (list the models) that tells a
# good key from a refused one; the key travels in a header, never in the address.
SERVICES = {
    "openai": {"name": "OpenAI", "check": "https://api.openai.com/v1/models",
               "header": lambda key: {"Authorization": f"Bearer {key}"}},
    "gemini": {"name": "Google", "check": "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",
               "header": lambda key: {"x-goog-api-key": key}},
}


# The planners a person can pick for longer jobs, without typing a model name. "auto" is OpenAI's
# planner when there is an OpenAI key, else Claude (an Anthropic key, then Claude Code). Anything
# else set by hand (`updraft set provider …`) is kept and shown as it is.
PLANNERS = (("auto", "Automatic"), ("openai:gpt-6.3-astra", "OpenAI · gpt-6.3-astra"),
            ("claude-cli:opus", "Claude · Opus (Claude Code)"))


def planner_ready(spec: str, get_key=None, claude_ready: bool = False) -> bool:
    """Is there what this planner needs: a key for a hosted one, Claude Code or a key for Claude?"""
    vendor = spec.partition(":")[0].lower()
    if vendor == "auto":
        return bool(claude_ready) or bool((get_key or config.get_key)("openai"))
    if vendor in ("anthropic", "claude-cli"):
        return bool(claude_ready)
    if vendor in ("openai", "openrouter"):
        return bool((get_key or config.get_key)(vendor))
    return True


def needed(cfg: dict, get_key=None) -> bool:
    """Show the setup window unasked? Only to someone who has not been through it and has no Live key."""
    get_key = get_key or config.get_key          # looked up now, not when this file was loaded
    return not cfg.get("setup_done") and not any(get_key(v) for v in SERVICES)


def state(cfg: dict, get_key=None, checks=None, planner: str = "", can_restart: bool = False,
          claude_ready: bool = False) -> dict:
    """Everything the window shows. No key is in it: only whether there is one."""
    get_key = get_key or config.get_key
    service = str(cfg.get("live_provider") or "openai").lower()
    chosen = str(cfg.get("provider") or "auto")
    offered = list(PLANNERS) + ([] if chosen in dict(PLANNERS) else [(chosen, chosen)])
    return {
        "service": service if service in SERVICES else "openai",
        "keys": {v: bool(get_key(v)) for v in SERVICES},
        "permissions": [{"name": what.split(":")[0].strip(), "what": what.partition(":")[2].strip(), "ok": bool(ok)}
                        for ok, what, _ in (checks() if checks else [])],
        "planner": planner,                    # "" when the chosen planner cannot be used yet
        "planner_spec": chosen,
        "planners": [{"spec": spec, "label": label, "ok": planner_ready(spec, get_key, claude_ready)}
                     for spec, label in offered],
        "live_model": str(cfg.get("live_model") or ""),
        "can_restart": bool(can_restart),
    }


def check_key(vendor: str, key: str, fetch=None) -> tuple[str, str]:
    """Ask the key's own service whether it is good: ("ok" | "refused" | "unreachable", why).
    `fetch(url, headers) -> status code` is for tests."""
    service = SERVICES.get(vendor)
    key = key.strip()
    if service is None:
        return "refused", "unknown service"
    if len(key) < 12 or any(c.isspace() for c in key):
        return "refused", "that does not look like a key"
    try:
        status = (fetch or _fetch)(service["check"], service["header"](key))
    except Exception as e:
        return "unreachable", type(e).__name__
    if status == 200:
        return "ok", ""
    if status in (400, 401, 403):
        return "refused", f"{service['name']} refused it ({status})"
    return "unreachable", f"{service['name']} answered {status}"


def _fetch(url: str, headers: dict) -> int:
    import httpx
    from .live import system_trust
    with httpx.Client(timeout=12, verify=system_trust()) as client:
        return client.get(url, headers=headers).status_code


def save_key(vendor: str, key: str, home: Path | None = None, store=None) -> str:
    """Keep the key: in the system's credential store when that works, else in Updraft's own .env
    file (readable by this user only). Returns where it went: "store" or "file"."""
    key = key.strip()
    try:
        (store or _store)(vendor, key)
        return "store"
    except Exception:
        pass
    path = (home or config.HOME) / ".env"
    name = config.KEY_ENV[vendor]
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = ["# Read by Updraft. Keep this file to yourself."]
    lines = [line for line in lines if line.strip().removeprefix("export ").split("=")[0].strip() != name]
    lines.append(f"{name}={key}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return "file"


def _store(vendor: str, key: str) -> None:
    """Into the credential store, and read back: a store that silently keeps nothing is no store."""
    import keyring
    keyring.set_password("updraft", vendor, key)
    if keyring.get_password("updraft", vendor) != key:
        raise OSError("the credential store did not keep the key")
