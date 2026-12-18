"""The accessibility view of the window in front (macOS Accessibility API).

A model that can say `click #7` instead of guessing pixels is far more
accurate. Password values are never read: a secure field is recognised by its
role and its value is not asked for.

Roles are reported under the names the Windows backend uses ("ButtonControl",
"EditControl", ...) so the model, the safety gate and the tests see one
vocabulary on every system.
"""
from __future__ import annotations

import time

from ApplicationServices import (
    AXUIElementCopyAttributeValue, AXUIElementCopyElementAtPosition, AXUIElementCopyMultipleAttributeValues,
    AXUIElementCreateApplication, AXUIElementCreateSystemWide, AXUIElementIsAttributeSettable,
    AXUIElementSetAttributeValue, AXUIElementSetMessagingTimeout, AXValueGetValue, kAXValueCGPointType,
    kAXValueCGSizeType)

from .common import Element
from .macos import front_pid, trusted

ROLE_TYPE = {
    "AXButton": "ButtonControl", "AXDisclosureTriangle": "ButtonControl", "AXDockItem": "ButtonControl",
    "AXTextField": "EditControl", "AXTextArea": "EditControl", "AXSearchField": "EditControl",
    "AXSecureTextField": "EditControl", "AXComboBox": "ComboBoxControl", "AXPopUpButton": "ComboBoxControl",
    "AXMenuButton": "SplitButtonControl", "AXCheckBox": "CheckBoxControl", "AXRadioButton": "RadioButtonControl",
    "AXLink": "HyperlinkControl", "AXMenuItem": "MenuItemControl", "AXMenuBarItem": "MenuItemControl",
    "AXSlider": "SliderControl", "AXIncrementor": "SpinnerControl", "AXRow": "ListItemControl",
    "AXCell": "DataItemControl", "AXTab": "TabItemControl", "AXStaticText": "TextControl",
    "AXWebArea": "DocumentControl",
}
SUBROLE_TYPE = {"AXTabButton": "TabItemControl", "AXSecureTextField": "EditControl", "AXSwitch": "CheckBoxControl",
                "AXToggle": "CheckBoxControl", "AXOutlineRow": "TreeItemControl"}
NAMELESS_OK = {"EditControl", "DocumentControl", "ComboBoxControl"}
SECURE = "AXSecureTextField"
_FACTS = ("AXRole", "AXSubrole", "AXTitle", "AXDescription", "AXPosition", "AXSize", "AXEnabled", "AXChildren")

_woken: set[int] = set()
last_texts: list[str] = []      # the plain text seen in the window during the last snapshot


def init_thread() -> bool:
    """Can controls be read? False until the Accessibility permission is granted."""
    return trusted()


def _get(element, attribute: str):
    err, value = AXUIElementCopyAttributeValue(element, attribute, None)
    return value if err == 0 else None


def _facts(element) -> dict:
    """Several attributes in one call to the other program. An attribute the control does not have
    comes back as an error value: only values of the kind each attribute should have are kept."""
    err, values = AXUIElementCopyMultipleAttributeValues(element, _FACTS, 0, None)
    out: dict = {}
    if err != 0 or values is None:
        return out
    for name, value in zip(_FACTS, values):
        if name in ("AXPosition", "AXSize"):
            out[name] = value                                # read through _point and _size, which check it
        elif name == "AXEnabled":
            if isinstance(value, (bool, int)):
                out[name] = bool(value)
        elif name == "AXChildren":
            if not isinstance(value, str) and hasattr(value, "__len__"):
                out[name] = value
        elif isinstance(value, str):
            out[name] = value
    return out


def _point(value) -> tuple[float, float] | None:
    try:
        ok, p = AXValueGetValue(value, kAXValueCGPointType, None)
        return (p.x, p.y) if ok else None
    except Exception:
        return None


def _size(value) -> tuple[float, float] | None:
    try:
        ok, s = AXValueGetValue(value, kAXValueCGSizeType, None)
        return (s.width, s.height) if ok else None
    except Exception:
        return None


def _box(facts: dict) -> tuple[int, int, int, int] | None:
    p, s = _point(facts.get("AXPosition")), _size(facts.get("AXSize"))
    if p is None or s is None:
        return None
    return int(p[0]), int(p[1]), int(p[0] + s[0]), int(p[1] + s[1])


def _type(facts: dict) -> str:
    return SUBROLE_TYPE.get(str(facts.get("AXSubrole") or "")) or ROLE_TYPE.get(str(facts.get("AXRole") or ""), "")


def _secure(facts: dict) -> bool:
    return SECURE in (facts.get("AXRole"), facts.get("AXSubrole"))


def _name(element, facts: dict) -> str:
    """What the control is called: its title, else its description, else the text drawn inside it."""
    name = str(facts.get("AXTitle") or "").strip() or str(facts.get("AXDescription") or "").strip()
    if not name:
        for child in list(facts.get("AXChildren") or [])[:4]:
            if _get(child, "AXRole") == "AXStaticText":
                name = str(_get(child, "AXValue") or "").strip()
                if name:
                    break
    return name


def _wake(app, pid: int) -> None:
    """Electron and Chromium programs build their accessibility tree only when asked."""
    if pid not in _woken:
        _woken.add(pid)
        AXUIElementSetMessagingTimeout(app, 1.0)
        AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)
        # Chrome and other Chromium browsers keep the page's own controls (a site's search box, its
        # buttons) to themselves until this is set; the call reports an error there and works anyway.
        # The page's controls show up a second or two later.
        AXUIElementSetAttributeValue(app, "AXEnhancedUserInterface", True)


def _roots(app) -> list:
    """Where to look: the window that has the keyboard, then the program's menu bar."""
    window = _get(app, "AXFocusedWindow") or _get(app, "AXMainWindow")
    if window is None:
        windows = _get(app, "AXWindows") or []
        window = windows[0] if windows else None
    roots = [window] if window is not None else []
    menu = _get(app, "AXMenuBar")
    if menu is not None:
        roots.append(menu)
    return roots


def snapshot(limit: int = 120, budget: float = 1.2) -> list[Element]:
    """Interactive elements of the window in front, visible ones only."""
    global last_texts
    out: list[Element] = []
    texts: list[str] = []
    last_texts = texts
    if not trusted():
        return out
    deadline = time.monotonic() + budget
    try:
        pid = front_pid()
        if not pid:
            return out
        app = AXUIElementCreateApplication(pid)
        _wake(app, pid)
        for root in _roots(app):
            clip = _box(_facts(root))
            stack = [(root, 0)]
            while stack:
                if time.monotonic() > deadline or len(out) >= limit:
                    return out
                element, depth = stack.pop()
                try:
                    facts = _facts(element) if depth else {"AXChildren": _get(element, "AXChildren")}
                    children = list(facts.get("AXChildren") or [])
                    kind = _type(facts)
                    box = _box(facts)
                    seen = box is not None and (clip is None or _overlap(box, clip))
                    if depth and box is not None and not seen and kind != "DocumentControl":
                        continue                                # scrolled out of the window, and so is what it holds
                    if depth < 40 and facts.get("AXRole") != "AXMenuBarItem":   # a closed menu's items are not on screen
                        stack.extend((c, depth + 1) for c in reversed(children[:400]))
                    if kind == "TextControl":                   # what the window says: results, labels, messages
                        said = str(_get(element, "AXValue") or "").strip() if len(texts) < 60 and seen else ""
                        if said:
                            texts.append(said[:200])
                        continue
                    if not kind or not seen or facts.get("AXEnabled") is False:
                        continue
                    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
                        continue
                    secure = _secure(facts)
                    name = _name(element, facts)
                    if not name and kind not in NAMELESS_OK:
                        continue
                    out.append(Element(len(out) + 1, kind, name[:80], *box, secure, element))
                except Exception:
                    continue
    except Exception:
        pass
    return out


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def still_there(e: Element) -> bool:
    """Is the element where the model saw it? Checked right before acting."""
    if e.control is None:
        return False
    facts = _facts(e.control)
    box = _box(facts)
    if box is None or _type(facts) != e.type or (e.name and _name(e.control, facts)[:80] != e.name):
        return False
    return all(abs(now - was) <= 8 for now, was in zip(box, (e.left, e.top, e.right, e.bottom)))


def at_point(x: int, y: int) -> tuple[str, str, bool]:
    """(name, type, is password field) of whatever is under a screen point."""
    if not trusted():
        return "", "", False
    try:
        err, element = AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), float(x), float(y), None)
        if err != 0 or element is None:
            return "", "", False
        facts = _facts(element)
        return _name(element, facts), _type(facts), _secure(facts)
    except Exception:
        return "", "", False


def _focused():
    return _get(AXUIElementCreateSystemWide(), "AXFocusedUIElement") if trusted() else None


def focus_is_password() -> bool:
    try:
        c = _focused()
        return bool(c is not None and _secure(_facts(c)))
    except Exception:
        return False


def focus_name() -> str:
    try:
        c = _focused()
        if c is None:
            return ""
        facts = _facts(c)
        if _secure(facts):
            return ""
        return f"{_name(c, facts)} {facts.get('AXRole') or ''}".strip()[:120]
    except Exception:
        return ""


def read(control, limit: int = 4000) -> str:
    """The text a control holds: a field's value, a document's text. Never a password field."""
    if control is None:
        return ""
    try:
        if _secure(_facts(control)):
            return "(password field: not read)"
        value = _get(control, "AXValue")
        if isinstance(value, str):
            return value[:limit]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)
    except Exception:
        pass
    return ""


def focus_info(limit: int = 300) -> tuple[str, str, str]:
    """(kind, name, text) of the control that has the keyboard."""
    try:
        c = _focused()
        if c is None:
            return "", "", ""
        facts = _facts(c)
        return _type(facts).removesuffix("Control"), _name(c, facts)[:80], read(c, limit)
    except Exception:
        return "", "", ""


def set_value(e: Element, text: str) -> bool:
    """Put text into a field through its value attribute. Never a password field."""
    if e.password or e.control is None:
        return False
    try:
        if _secure(_facts(e.control)):
            return False
        err, settable = AXUIElementIsAttributeSettable(e.control, "AXValue", None)
        if err != 0 or not settable:
            return False
        return AXUIElementSetAttributeValue(e.control, "AXValue", text) == 0
    except Exception:
        return False
