"""The interface process: `python -m updraft.fx`.

It draws everything the person sees with Qt Quick, so the graphics card
composes every frame at the screen's refresh rate and nothing the agent or the
speech model is doing can make an animation stutter: the edge glow, the voice
capsule, the record panel, the dot, speech bubble and marks (overlay.qml), the
"may I?" and "what should I do?" windows (dialogs.qml) and the history window
(history.qml).

The app sends one JSON object per line on stdin:
  {"t": "cfg", "lang": "zh", "panel_seconds": 60, "glow": true}
  {"t": "status", "state": "...", "text": "..."}        {"t": "feed", "kind": "...", "text": "..."}
  {"t": "spec", "v": [...], "level": 0.1}
  {"t": "dot", "x": 1, "y": 2, "label": ""}             {"t": "say", "text": "..."}
  {"t": "ink", "kind": "box", "coords": [..], "label": ""}   {"t": "clear"}
  {"t": "confirm", "id": 1, "question": "...", "yes": "...", "no": "...", "timeout": 30, "title": "...", "note": "... %1 ..."}
  {"t": "ask", "title": "...", "prompt": "...", "hint": "..."}
  {"t": "history"}                                      {"t": "history_changed"}
and reads answers, one JSON object per line, from stdout:
  {"t": "confirm", "id": 1, "ok": true}                 {"t": "ask", "text": "..."}
When stdin closes, the process ends.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import tempfile
import threading
import time
from ctypes import wintypes as wt
from pathlib import Path

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = (wt.HWND,)
user32.AttachThreadInput.argtypes = (wt.DWORD, wt.DWORD, wt.BOOL)
user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
user32.SetWindowDisplayAffinity.argtypes = (wt.HWND, wt.DWORD)
user32.SetWindowPos.argtypes = (wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)


def edge_mask(w: int, h: int) -> str:
    """A picture whose transparency is the glow's shape: bright at the screen edge, fading inward."""
    import numpy as np
    from PIL import Image
    k = 4                                      # quarter size: it is only a soft falloff
    mw, mh = max(2, w // k), max(2, h // k)
    y, x = np.mgrid[0:mh, 0:mw].astype("float32")
    d = np.minimum(np.minimum(x, mw - 1 - x), np.minimum(y, mh - 1 - y)) * k     # pixels from the edge
    a = 0.55 * np.exp(-d / 46.0) + 0.45 * np.exp(-d / 7.0)
    a *= np.clip((170 - d) / 60.0, 0, 1)
    rgba = np.zeros((mh, mw, 4), dtype="uint8")
    rgba[..., :3] = 255
    rgba[..., 3] = np.clip(a * 255, 0, 255)
    path = os.path.join(tempfile.gettempdir(), f"updraft-edge-{w}x{h}.png")
    Image.fromarray(rgba, "RGBA").save(path)
    return path


def keep_overlays_out() -> bool:
    """Stop other programs from drawing inside these windows.

    Frame-counter tools (RivaTuner/Afterburner and the like) load a DLL into every
    program that draws with the graphics card and paint their numbers into its
    frames; here that would put a counter in the corner of the screen and of every
    dialog. From this call on, Windows loads only Microsoft-signed DLLs into this
    process: the graphics driver and the Chinese input method still load, such a
    tool's DLL does not. Qt's own DLLs are not Microsoft-signed, so every one the
    interface uses is loaded first, and so is every Python extension module: call
    this after all imports and before the first window exists.
    """
    if os.environ.get("UPDRAFT_FX_ALLOW_HOOKS"):
        return False
    import PySide6
    base = Path(PySide6.__file__).parent
    os.add_dll_directory(str(base))
    for pattern in ("plugins/platforms/qwindows.dll", "plugins/imageformats/q[!p]*.dll", "qml/QtQml/*.dll",
                    "qml/QtQml/Models/*.dll", "qml/QtQml/WorkerScript/*.dll", "qml/QtQml/Base/*.dll",
                    "qml/QtQuick/*.dll", "qml/QtQuick/Window/*.dll", "qml/QtQuick/Effects/*.dll",
                    "qml/QtQuick/Shapes/*.dll"):
        for dll in base.glob(pattern):
            try:
                ctypes.WinDLL(str(dll))
            except OSError:
                pass
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    # When Windows refuses such a DLL it would otherwise put up a "Bad Image" error box each time, and the
    # process waits behind that box. 0x8003: report load failures to the caller instead of showing a box.
    kernel32.SetErrorMode(0x8003)
    kernel32.SetProcessMitigationPolicy.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t)
    flags = wt.DWORD(1)                                   # ProcessSignaturePolicy: MicrosoftSignedOnly
    return bool(kernel32.SetProcessMitigationPolicy(8, ctypes.byref(flags), ctypes.sizeof(flags)))


def force_foreground(hwnd: int) -> None:
    """Windows only lets the foreground thread hand over focus; borrow its input queue."""
    fg = user32.GetForegroundWindow()
    me = ctypes.windll.kernel32.GetCurrentThreadId()
    other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    if other and other != me:
        user32.AttachThreadInput(other, me, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(other, me, False)
    else:
        user32.SetForegroundWindow(hwnd)


def history_payload() -> str:
    """The history file as the window wants it: rows newest session first, with totals."""
    from . import history
    records = history.load()
    rows = []
    groups = history.sessions(records)
    for sid, group in groups:
        for r in group:
            steps = []
            for s in r.get("steps", []):
                cmd, _, out = s.partition(" -> ")
                steps.append({"cmd": cmd, "out": out, "bad": history._is_bad(out), "warn": "dry run" in out})
            rows.append({
                "key": f"{r['t']}|{r['request']}", "sid": sid, "head": False, "count": len(group),
                "when": time.strftime("%m-%d  %H:%M", time.localtime(group[0]["t"])),
                "clock": time.strftime("%H:%M:%S", time.localtime(r["t"])),
                "stamp": time.strftime("%Y-%m-%d  %H:%M:%S", time.localtime(r["t"])),
                "request": r["request"], "mode": r.get("mode", ""), "ok": bool(r.get("ok")), "steps": steps,
                "blob": " ".join(r.get("steps", [])), "said": list(r.get("said", [])),
                "summary": r.get("summary", ""), "seconds": r.get("seconds", 0)})
    return json.dumps({
        "rows": rows, "sessions": len(groups), "requests": len(records),
        "ok": sum(1 for r in records if r.get("ok")), "steps": sum(len(r.get("steps", [])) for r in records),
        "seconds": sum(float(r.get("seconds", 0) or 0) for r in records)}, ensure_ascii=False)


def main() -> int:
    if os.environ.get("UPDRAFT_FX_TRACE"):                # where is it stuck? written to the log after 5 s
        import faulthandler
        faulthandler.dump_traceback_later(5, file=sys.stderr)
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    # Pace animations with Qt's own precise timer at the screen's refresh rate, not by waiting for the
    # system's "screen refreshed" signal: when little else on the desktop is changing, Windows sends that
    # signal in irregular bursts (measured here: gaps of 12 to 90 ms), and every animation stalls with it.
    os.environ.setdefault("QSG_NO_VSYNC", "1")
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))     # per monitor, as Qt would set it
    except Exception:
        pass
    mask = edge_mask(user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
    from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from . import history                                 # noqa: F401  (and everything it imports)
    guarded = keep_overlays_out()                         # no imports of new extension modules after this line

    out_lock = threading.Lock()

    def tell(**message) -> None:
        with out_lock:
            print(json.dumps(message, ensure_ascii=False), flush=True)

    class Bridge(QObject):
        status = Signal(str, str)
        feed = Signal(str, str)
        spectrum = Signal(list, float)
        config = Signal(str, float, bool)
        dot = Signal(float, float, str)
        say = Signal(str)
        ink = Signal(str, list, str)
        clearInk = Signal()
        confirm = Signal(int, str, str, str, float, str, str)
        ask = Signal(str, str, str)
        showHistory = Signal()
        historyChanged = Signal()
        langChanged = Signal()
        quit = Signal()

        def __init__(self) -> None:
            super().__init__()
            self._lang = "zh"
            self._dark: set[int] = set()

        @Property(str, notify=langChanged)
        def lang(self) -> str:
            return self._lang

        def set_lang(self, lang: str) -> None:
            if lang != self._lang:
                self._lang = lang
                self.langChanged.emit()

        @Slot(int, bool)
        def confirmAnswer(self, request: int, ok: bool) -> None:
            tell(t="confirm", id=int(request), ok=bool(ok))

        @Slot(str)
        def askSend(self, text: str) -> None:
            tell(t="ask", text=text)

        @Slot(result=str)
        def historyData(self) -> str:
            try:
                return history_payload()
            except Exception as e:
                print(f"history: {e!r}", file=sys.stderr, flush=True)
                return "{}"

        @Slot()
        def clearHistory(self) -> None:
            history.clear()

        @Slot(QObject, bool)
        def toFront(self, window, dark_frame: bool) -> None:
            """Give one of our windows the keyboard; optionally give it a dark title bar."""
            try:
                hwnd = int(window.winId())
                if dark_frame and hwnd not in self._dark:
                    self._dark.add(hwnd)
                    dwm = ctypes.WinDLL("dwmapi")
                    for attr, value in ((20, 1), (35, 0x00161010), (34, 0x00372722)):   # dark, caption, border (BGR)
                        dwm.DwmSetWindowAttribute(wt.HWND(hwnd), attr, ctypes.byref(ctypes.c_int(value)), 4)
                if not os.environ.get("UPDRAFT_FX_NO_FOCUS"):          # tests: do not take the keyboard
                    window.requestActivate()
                    force_foreground(hwnd)
            except Exception as e:
                print(f"toFront: {e!r}", file=sys.stderr, flush=True)

    QQuickWindow.setDefaultAlphaBuffer(True)
    app = QGuiApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    bridge = Bridge()
    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("bridge", bridge)
    ctx.setContextProperty("maskUrl", QUrl.fromLocalFile(mask))
    here = Path(__file__).parent
    for name in ("overlay.qml", "dialogs.qml", "history.qml"):
        before = len(engine.rootObjects())
        engine.load(QUrl.fromLocalFile(str(here / name)))
        if len(engine.rootObjects()) == before:
            return 2
    window = engine.rootObjects()[0]
    hwnd = int(window.winId())
    if not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
        user32.SetWindowDisplayAffinity(hwnd, 0x11)          # the overlay is never part of a screenshot

    stamps: dict[str, list[float]] = {}
    if os.environ.get("UPDRAFT_FX_STATS"):                   # frame timing, written to stderr at exit
        for name, w in zip(("overlay", "history"), (window, engine.rootObjects()[-1])):
            w.frameSwapped.connect(lambda n=name: stamps.setdefault(n, []).append(time.perf_counter()))

    def on_top() -> None:                                    # stay above newly opened windows, without focus
        if window.isVisible():
            user32.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    keep = QTimer()
    keep.timeout.connect(on_top)
    keep.start(1500)
    bridge.quit.connect(app.quit)

    def handle(m: dict) -> bool:
        t = m.get("t")
        text = str(m.get("text", ""))
        if t == "status":
            bridge.status.emit(str(m.get("state", "")), text)
        elif t == "feed":
            bridge.feed.emit(str(m.get("kind", "")), text)
        elif t == "spec":
            bridge.spectrum.emit([float(v) for v in m.get("v", [])], float(m.get("level", 0)))
        elif t == "cfg":
            bridge.set_lang(str(m.get("lang", "zh")))
            bridge.config.emit(str(m.get("lang", "zh")), float(m.get("panel_seconds", 60)), bool(m.get("glow", True)))
        elif t == "dot":
            bridge.dot.emit(float(m.get("x", 0)), float(m.get("y", 0)), str(m.get("label", "")))
        elif t == "say":
            bridge.say.emit(text)
        elif t == "ink":
            bridge.ink.emit(str(m.get("kind", "")), [float(v) for v in m.get("coords", [])], str(m.get("label", "")))
        elif t == "clear":
            bridge.clearInk.emit()
        elif t == "confirm":
            bridge.confirm.emit(int(m.get("id", 0)), str(m.get("question", "")), str(m.get("yes", "")), str(m.get("no", "")),
                                float(m.get("timeout", 30)), str(m.get("title", "")), str(m.get("note", "")))
        elif t == "ask":
            bridge.ask.emit(str(m.get("title", "")), str(m.get("prompt", "")), str(m.get("hint", "")))
        elif t == "history":
            bridge.showHistory.emit()
        elif t == "history_changed":
            bridge.historyChanged.emit()
        elif t == "quit":
            return False
        return True

    def read() -> None:
        try:
            for line in sys.stdin:
                try:
                    if not handle(json.loads(line)):
                        break
                except Exception as e:                       # one bad line must not end the interface
                    print(f"message: {e!r}", file=sys.stderr, flush=True)
        finally:
            bridge.quit.emit()

    threading.Thread(target=read, daemon=True).start()
    print("ready" + ("" if guarded else " (overlay hooks not blocked)"), flush=True)
    began = (time.perf_counter(), time.process_time())
    code = app.exec()
    if stamps:
        wall = time.perf_counter() - began[0]
        print(f"processor: {(time.process_time() - began[1]) / max(wall, 1e-6) * 100:.0f}% of one core over {wall:.1f} s",
              file=sys.stderr, flush=True)
    for name, ts in stamps.items():
        gaps = sorted((b - a) * 1000 for a, b in zip(ts, ts[1:]) if b - a < 0.25)   # skip idle pauses
        if gaps:
            print(f"{name}: frames {len(gaps)}  median {gaps[len(gaps) // 2]:.1f} ms  p95 {gaps[int(len(gaps) * 0.95)]:.1f} ms  "
                  f"p99 {gaps[int(len(gaps) * 0.99)]:.1f} ms  worst {gaps[-1]:.1f} ms  over 20 ms: {sum(g > 20 for g in gaps)}",
                  file=sys.stderr, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
