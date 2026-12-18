"""Interface language. `L("中文", "English")` returns the text for the current language.

The language is one setting (`language`: zh or en) and can be switched while
Updraft runs; text is looked up when it is drawn, so the next thing shown is
already in the new language.
"""
from __future__ import annotations

LANGUAGES = {"zh": "中文", "en": "English"}
_current = "en"


def set_language(code: str) -> None:
    global _current
    _current = code if code in LANGUAGES else "en"


def language() -> str:
    return _current


def L(zh: str, en: str) -> str:
    return zh if _current == "zh" else en
