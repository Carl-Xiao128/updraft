"""The accessibility view of the foreground window (Windows UI Automation).

A model that can say `click #7` instead of guessing pixels is far more
accurate on a 3440 px wide screen. Password values are never read.

All calls must come from one thread; `init_thread` sets that thread up.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

INTERACTIVE = {
    "ButtonControl", "EditControl", "CheckBoxControl", "ComboBoxControl",
    "HyperlinkControl", "ListItemControl", "MenuItemControl", "TabItemControl",
    "TreeItemControl", "RadioButtonControl", "SplitButtonControl",
    "SliderControl", "DocumentControl", "SpinnerControl", "DataItemControl",
}

_auto = None
_init = None
last_texts: list[str] = []      # the plain text seen in the window during the last snapshot


def init_thread() -> bool:
    """Start UI Automation for the calling thread. False when it is unavailable."""
    global _auto, _init
    try:
        import uiautomation as auto
        _init = auto.UIAutomationInitializerInThread()
        type(_init).__del__ = lambda self: None   # its cleanup fails noisily at interpreter exit
        auto.SetGlobalSearchTimeout(1)
        _auto = auto
        return True
    except Exception:
        _auto = None
        return False


@dataclass
class Element:
    id: int
    type: str
    name: str
    left: int
    top: int
    right: int
    bottom: int
    password: bool = False
    control: object = None

    @property
    def center(self) -> tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2

    @property
    def kind(self) -> str:
        return self.type.removesuffix("Control")


def _describe(c) -> tuple[str, str, tuple[int, int, int, int], bool] | None:
    try:
        r = c.BoundingRectangle
        return (c.ControlTypeName, (c.Name or "").strip(),
                (r.left, r.top, r.right, r.bottom), bool(c.IsPassword))
    except Exception:
        return None


def snapshot(limit: int = 120, budget: float = 1.2) -> list[Element]:
    """Interactive elements of the foreground window, visible ones only."""
    global last_texts
    if _auto is None:
        return []
    out: list[Element] = []
    texts: list[str] = []
    last_texts = texts
    deadline = time.monotonic() + budget
    try:
        root = _auto.GetForegroundControl()
        if root is None:
            return []
        for c, _depth in _auto.WalkControl(root, includeTop=False, maxDepth=14):
            if time.monotonic() > deadline or len(out) >= limit:
                break
            try:
                tname = c.ControlTypeName
                if tname == "TextControl":          # what the window says: results, labels, messages
                    if len(texts) < 60 and not c.IsOffscreen:
                        said = (c.Name or "").strip()
                        if said and not all(0xE000 <= ord(ch) <= 0xF8FF for ch in said):   # not an icon glyph
                            texts.append(said[:200])
                    continue
                if tname not in INTERACTIVE:
                    continue
                if c.IsOffscreen or not c.IsEnabled:
                    continue
                r = c.BoundingRectangle
                if r.right - r.left < 4 or r.bottom - r.top < 4:
                    continue
                pw = bool(c.IsPassword) if tname == "EditControl" else False
                name = (c.Name or "").strip()
                if not name and tname not in ("EditControl", "DocumentControl", "ComboBoxControl"):
                    continue
                out.append(Element(len(out) + 1, tname, "" if pw and not name else name[:80],
                                   r.left, r.top, r.right, r.bottom, pw, c))
            except Exception:
                continue
    except Exception:
        pass
    return out


def still_there(e: Element) -> bool:
    """Is the element where the model saw it? Checked right before acting."""
    d = _describe(e.control) if e.control is not None else None
    if d is None:
        return False
    tname, name, (l, t, r, b), _pw = d
    if tname != e.type or (e.name and name[:80] != e.name):
        return False
    return abs(l - e.left) <= 8 and abs(t - e.top) <= 8 and abs(r - e.right) <= 8 and abs(b - e.bottom) <= 8


def at_point(x: int, y: int) -> tuple[str, str, bool]:
    """(name, type, is password field) of whatever is under a screen point."""
    if _auto is None:
        return "", "", False
    try:
        c = _auto.ControlFromPoint(int(x), int(y))
        if c is None:
            return "", "", False
        return (c.Name or "").strip(), c.ControlTypeName, bool(c.IsPassword)
    except Exception:
        return "", "", False


def focus_is_password() -> bool:
    if _auto is None:
        return False
    try:
        c = _auto.GetFocusedControl()
        return bool(c is not None and c.IsPassword)
    except Exception:
        return False


def focus_name() -> str:
    if _auto is None:
        return ""
    try:
        c = _auto.GetFocusedControl()
        if c is None or c.IsPassword:
            return ""
        return f"{c.Name or ''} {c.ClassName or ''}".strip()[:120]
    except Exception:
        return ""


def read(control, limit: int = 4000) -> str:
    """The text a control holds: a field's value, a document's text. Never a password field."""
    if control is None:
        return ""
    try:
        if bool(control.IsPassword):
            return "(password field: not read)"
    except Exception:
        return ""
    for get in (lambda: control.GetValuePattern().Value,
                lambda: control.GetTextPattern().DocumentRange.GetText(limit),
                lambda: control.GetLegacyIAccessiblePattern().Value):
        try:
            text = get()
            if text:
                return str(text)[:limit]
        except Exception:
            continue
    return ""


def focus_info(limit: int = 300) -> tuple[str, str, str]:
    """(kind, name, text) of the control that has the keyboard."""
    if _auto is None:
        return "", "", ""
    try:
        c = _auto.GetFocusedControl()
        if c is None:
            return "", "", ""
        return (c.ControlTypeName.removesuffix("Control"), (c.Name or "").strip()[:80], read(c, limit))
    except Exception:
        return "", "", ""


def set_value(e: Element, text: str) -> bool:
    """Put text into a field through its Value pattern. Never a password field."""
    if e.password or e.control is None:
        return False
    try:
        if bool(e.control.IsPassword):
            return False
        p = e.control.GetValuePattern()
        if p is None or p.IsReadOnly:
            return False
        p.SetValue(text)
        return True
    except Exception:
        return False


def _clean(name: str) -> str:
    from .safety import clean
    return clean(name)


def describe(elements: list[Element], frame) -> str:
    """The element list as the model reads it, in screenshot pixels."""
    lines = []
    for e in elements:
        cx, cy = e.center
        if not frame.contains_screen(cx, cy):
            continue
        ix, iy = frame.to_image(cx, cy)
        label = "(password field)" if e.password else f'"{_clean(e.name)}"'
        lines.append(f"#{e.id} {e.kind} {label} at {ix},{iy}")
    return "\n".join(lines)
