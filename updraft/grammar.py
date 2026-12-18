"""The command lines a model writes, one action per line.

    click X Y [left|right|middle] [double]      click #N [right] [double]
    move X Y                                    drag X1 Y1 X2 Y2
    scroll X Y up|down|left|right [N]           scroll up|down [N]
    type "text"                                 type #N "text"
    key ctrl+s                                  wait MS
    open "notepad" | open "https://..."         ask "question for the user"
    say "short reply"                           done "summary"
    point X Y "label" | point #N "label"        box X Y W H ["label"]
    arrow X1 Y1 X2 Y2                           clear

Coordinates are pixels of the screenshot the model was shown. #N is an
element from the element list sent with that screenshot.
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field

ACTING = {"click", "move", "drag", "scroll", "type", "key", "open"}
GUIDE = {"point", "box", "arrow", "clear", "say", "done", "wait", "ask"}
VERBS = ACTING | GUIDE

KEY_ALIASES = {
    "control": "ctrl", "ctl": "ctrl", "return": "enter", "escape": "esc",
    "windows": "win", "super": "win", "cmd": "win", "command": "win",
    "option": "alt", "del": "delete", "ins": "insert", "pgup": "pageup",
    "pgdn": "pagedown", "pagedn": "pagedown", "spacebar": "space",
    "plus": "+", "minus": "-", "equals": "=", "back": "backspace",
}
MODIFIERS = ("ctrl", "shift", "alt", "win")
NAMED_KEYS = {
    "enter", "esc", "tab", "space", "backspace", "delete", "insert", "home",
    "end", "pageup", "pagedown", "up", "down", "left", "right", "printscreen",
    "capslock", "apps",
} | {f"f{i}" for i in range(1, 25)}


TEXT_VERBS = {"type", "say", "done", "ask", "open"}


class ParseError(ValueError):
    pass


def _unquote(s: str) -> str:
    """Text of a quoted argument. \\n, \\t, \\" and \\\\ are escapes inside quotes."""
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        q, body = s[0], s[1:-1]
        if q == '"':
            body = re.sub(r"\\([\\\"nt])",
                          lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), body)
        return body
    return s


@dataclass
class Action:
    verb: str
    x: int | None = None
    y: int | None = None
    x2: int | None = None
    y2: int | None = None
    element: int | None = None
    text: str = ""
    button: str = "left"
    double: bool = False
    direction: str = ""
    amount: int = 3
    keys: list[str] = field(default_factory=list)
    ms: int = 0
    raw: str = ""

    @property
    def acts(self) -> bool:
        return self.verb in ACTING


def _int(tok: str) -> int:
    try:
        return int(round(float(tok.rstrip(","))))
    except (ValueError, OverflowError):
        raise ParseError(f"expected a number, got {tok!r}") from None


def _element(tok: str) -> int | None:
    m = re.fullmatch(r"#(\d+)", tok)
    return int(m.group(1)) if m else None


def parse_keys(combo: str) -> list[str]:
    """'Ctrl+Shift+T' -> ['ctrl', 'shift', 't']. Modifiers first, one key last."""
    combo = combo.strip().lower()
    if not combo:
        raise ParseError("empty key")
    if combo == "+":
        parts = ["+"]
    else:
        parts = [p for p in re.split(r"\+(?=.)", combo) if p != ""]
    out: list[str] = []
    for p in parts:
        p = KEY_ALIASES.get(p.strip(), p.strip())
        out.append(p)
    mods = [k for k in out if k in MODIFIERS]
    rest = [k for k in out if k not in MODIFIERS]
    if len(rest) > 1:
        raise ParseError(f"more than one non-modifier key in {combo!r}")
    for k in rest:
        if k not in NAMED_KEYS and len(k) != 1:
            raise ParseError(f"unknown key {k!r}")
    ordered = [m for m in MODIFIERS if m in mods] + rest
    if not ordered:
        raise ParseError("empty key")
    return ordered


def _split(line: str) -> list[str]:
    try:
        lex = shlex.shlex(line, posix=True)
        lex.whitespace_split = True
        lex.commenters = ""
        lex.escape = "\\"
        return list(lex)
    except ValueError as e:
        raise ParseError(f"bad quoting: {e}") from None


def parse_line(line: str) -> Action | None:
    """Parse one line. Returns None for blank lines, prose and code fences."""
    raw = line.strip()
    raw = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", raw).strip("`").strip()
    if not raw:
        return None
    head = raw.split(None, 1)[0].lower()
    if head not in VERBS:
        return None
    # `type` and `say` keep their text verbatim when it is quoted
    a = Action(verb=head, raw=raw)
    if head in TEXT_VERBS:
        rest = raw[len(head):].strip()
        m = re.match(r"#(\d+)\s*", rest) if head == "type" else None
        if m:
            a.element, rest = int(m.group(1)), rest[m.end():]
        if head in ("type", "open", "ask") and not (
                len(rest) >= 2 and rest[0] == rest[-1] and rest[0] in "\"'"):
            # unquoted text after these verbs is prose ("Open the file menu"), not a command
            raise ParseError(f'{head}: put the text in double quotes')
        a.text = _unquote(rest)
        if not a.text and head in ("type", "open", "ask"):
            raise ParseError(f"{head}: empty text")
        return a
    try:
        toks = _split(raw)
    except ParseError:
        toks = raw.split()
    args = toks[1:]

    def need(n: int) -> None:
        if len(args) < n:
            raise ParseError(f"{head}: expected at least {n} argument(s)")

    if head == "click":
        need(1)
        el = _element(args[0])
        if el is not None:
            a.element, rest = el, args[1:]
        else:
            need(2)
            a.x, a.y, rest = _int(args[0]), _int(args[1]), args[2:]
        for r in rest:
            r = r.lower()
            if r in ("left", "right", "middle"):
                a.button = r
            elif r in ("double", "x2"):
                a.double = True
            else:
                raise ParseError(f"click: unknown option {r!r}")
    elif head == "move":
        need(2)
        a.x, a.y = _int(args[0]), _int(args[1])
    elif head in ("drag", "arrow"):
        need(4)
        a.x, a.y, a.x2, a.y2 = (_int(t) for t in args[:4])
    elif head == "scroll":
        need(1)
        rest = args
        if len(args) >= 3 and re.fullmatch(r"-?[\d.]+,?", args[0]):
            a.x, a.y, rest = _int(args[0]), _int(args[1]), args[2:]
        if not rest or rest[0].lower() not in ("up", "down", "left", "right"):
            raise ParseError("scroll: direction must be up, down, left or right")
        a.direction = rest[0].lower()
        if len(rest) > 1:
            a.amount = max(1, min(50, _int(rest[1])))
    elif head == "key":
        need(1)
        a.keys = parse_keys("+".join(args) if len(args) > 1 else args[0])
    elif head == "wait":
        need(1)
        a.ms = max(0, min(10000, _int(args[0])))
    elif head == "point":
        need(1)
        el = _element(args[0])
        if el is not None:
            a.element, a.text = el, " ".join(args[1:])
        else:
            need(2)
            a.x, a.y, a.text = _int(args[0]), _int(args[1]), " ".join(args[2:])
    elif head == "box":
        need(4)
        a.x, a.y, a.x2, a.y2 = (_int(t) for t in args[:4])  # x2,y2 hold W,H
        a.text = " ".join(args[4:])
    return a


class LineSplitter:
    """Turns streamed text chunks into complete lines."""

    def __init__(self) -> None:
        self._buf = ""

    def feed(self, chunk: str) -> list[str]:
        self._buf += chunk
        *lines, self._buf = self._buf.split("\n")
        return lines

    def flush(self) -> list[str]:
        rest, self._buf = self._buf, ""
        return [rest] if rest.strip() else []
