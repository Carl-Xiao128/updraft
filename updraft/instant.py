"""Requests that need no model: matched here, answered in about a millisecond.

They return ordinary command lines, so they pass the same safety gate and
mode as everything a model writes.
"""
from __future__ import annotations

import re

from . import platform
from .grammar import ParseError, parse_keys

_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
        "a": 1, "an": 1}

_FIXED = {
    "next tab": "key ctrl+tab",
    "previous tab": "key ctrl+shift+tab",
    "prev tab": "key ctrl+shift+tab",
    "new tab": "key ctrl+t",
    "reopen tab": "key ctrl+shift+t",
    "zoom in": "key ctrl+=",
    "zoom out": "key ctrl+-",
    "reset zoom": "key ctrl+0",
    "go back": "key alt+left",
    "go forward": "key alt+right",
    "refresh": "key f5",
    "reload": "key f5",
    "undo": "key ctrl+z",
    "redo": "key ctrl+y",
    "copy": "key ctrl+c",
    "paste": "key ctrl+v",
    "cut": "key ctrl+x",
    "select all": "key ctrl+a",
    "save": "key ctrl+s",
    "find": "key ctrl+f",
    "show desktop": "key win+d",
    "switch window": "key alt+tab",
    "task view": "key win+tab",
    "page down": "key pagedown",
    "page up": "key pageup",
    "top": "key ctrl+home",
    "bottom": "key ctrl+end",
    "click": "click @pointer",
    "double click": "click @pointer double",
    "right click": "click @pointer right",
    "maximize": "key win+up",
    "minimize": "key win+down",
    "snap left": "key win+left",
    "snap right": "key win+right",
    "screenshot": "key win+shift+s",
}

# macOS: the same requests with the Mac's own shortcuts. None: there is no key for it, ask the model.
_MAC = {
    "new tab": "key cmd+t", "reopen tab": "key cmd+shift+t", "zoom in": "key cmd+=", "zoom out": "key cmd+-",
    "reset zoom": "key cmd+0", "go back": "key cmd+[", "go forward": "key cmd+]", "refresh": "key cmd+r",
    "reload": "key cmd+r", "undo": "key cmd+z", "redo": "key cmd+shift+z", "copy": "key cmd+c",
    "paste": "key cmd+v", "cut": "key cmd+x", "select all": "key cmd+a", "save": "key cmd+s",
    "find": "key cmd+f", "show desktop": "key f11", "switch window": "key cmd+tab", "task view": "key ctrl+up",
    "top": "key cmd+up", "bottom": "key cmd+down", "maximize": "key ctrl+cmd+f", "minimize": "key cmd+m",
    "snap left": None, "snap right": None, "screenshot": "key cmd+shift+4",
}
if platform.name == "macos":
    _FIXED = {said: line for said, line in {**_FIXED, **_MAC}.items() if line}

_last_scroll: dict = {}


def _clean(text: str) -> str:
    t = text.strip().lower()
    t = re.sub(r"^(?:please|hey|ok|okay)[,\s]+", "", t)
    t = re.sub(r"[.!?。！？]+$", "", t).strip()
    t = re.sub(r"\s+please$", "", t)
    return re.sub(r"\s+", " ", t)


def match(text: str, now: float = 0.0) -> list[str] | None:
    """Command lines for an instant request, or None to send it to the model.

    `click @pointer` means: at the mouse pointer. The agent fills it in.
    """
    t = _clean(text)
    if not t:
        return None
    if t in _FIXED:
        return [_FIXED[t]]

    m = re.fullmatch(r"scroll (up|down|left|right)(?: (a bit|a little|a lot|\d+|\w+))?(?: (?:times|pages?|lines?|notches))?", t)
    if m:
        direction, amt = m.group(1), m.group(2)
        n = 5
        if amt in ("a bit", "a little"):
            n = 2
        elif amt == "a lot":
            n = 15
        elif amt and amt.isdigit():
            n = max(1, min(50, int(amt)))
        elif amt in _NUM:
            n = _NUM[amt]
        elif amt:
            return None
        _last_scroll.update(direction=direction, n=n, at=now)
        return [f"scroll {direction} {n}"]

    if t in ("again", "more", "a little more", "a bit more", "keep going"):
        if _last_scroll and (not now or now - _last_scroll.get("at", 0) <= 15):
            n = _last_scroll["n"]
            if "little" in t or "bit" in t:
                n = max(1, n // 2)
            _last_scroll["at"] = now
            return [f"scroll {_last_scroll['direction']} {n}"]
        return None

    m = re.fullmatch(r"(?:press|hit) (.+)", t)
    if m:
        combo = re.sub(r"\s*(?:\+|plus|and|-(?=\w{2}))\s*", "+", m.group(1))
        combo = combo.replace(" ", "+") if "+" not in combo and " " in combo else combo
        try:
            keys = parse_keys(combo)
        except ParseError:
            return None
        return ["key " + "+".join(keys)]

    m = re.fullmatch(r'type (.+)', text.strip().rstrip("."), flags=re.I | re.S)
    if m:
        body = m.group(1).strip()
        if len(body) >= 2 and body[0] == body[-1] and body[0] in "\"'":
            body = body[1:-1]
        elif (re.search(r"\b(into|in the|on the|then|and (?:then|press|send|click))\b", body, re.I)
              or len(body.split()) > 5
              or re.match(r"(up|out|in|a|an|the|this|that|it|me|my|some|something|our|your)\b", body, re.I)):
            return None  # reads like a task ("type up a summary", "type hello into the search box")
        if body:
            return ["type " + quote(body)]

    m = re.fullmatch(r"(?:open|launch|start|go to) (?:the |my )?(.+?)(?: app| folder| website)?", t)
    if m:
        target = m.group(1).strip()
        if re.search(r"\b(and|then|with|in|on|to|it|this|that|over|a|an|up)\b", target):
            return None
        if re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?:/\S*)?", target):
            target = "https://" + target
        return ["open " + quote(target)]
    return None


def quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
