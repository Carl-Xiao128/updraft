"""The system Updraft runs on. This is the only place that asks which one.

`system` is the backend for input, windows, the keyboard watch, change events
and starting programs; `elements` is the backend for the accessibility view.
Everything else in Updraft uses these two names (the agent only through
`desktop.py`) and the portable pieces in `common`.

A new system is one module with the names `windows.py` has and one with the
names `windows_elements.py` has, chosen here. `macos.py` and
`macos_elements.py` are the second pair.
"""
from __future__ import annotations

import sys

from . import common
from .common import Element, Unsupported, describe, sample_difference

if sys.platform == "win32":
    from . import windows as system
    from . import windows_elements as elements
    name = "windows"
elif sys.platform == "darwin":
    from . import macos as system
    from . import macos_elements as elements
    name = "macos"
else:
    from . import unsupported as system
    elements = system
    name = "unsupported"

__all__ = ["Element", "Unsupported", "common", "describe", "elements", "name", "sample_difference", "system"]
