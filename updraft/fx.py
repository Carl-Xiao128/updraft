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
  {"t": "live", "on": true, "phase": "listening", "mode": "drive"}      (the Live bar)
and reads answers, one JSON object per line, from stdout:
  {"t": "confirm", "id": 1, "ok": true}                 {"t": "ask", "text": "..."}
  {"t": "live_button", "what": "stop"}                  (or "off")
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

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
user32 = ctypes.WinDLL("user32", use_last_error=True) if WINDOWS else None
if WINDOWS:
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


def mac_window(window):
    """The NSWindow behind a Qt window."""
    import objc
    return objc.objc_object(c_void_p=int(window.winId())).window()


def mac_overlay(window, clicks: bool = False) -> None:
    """Make the full-screen layer what it is on Windows: above everything, on every desktop, never
    in the way of a click, never hidden when another program is in front, and left out of captures."""
    import AppKit
    ns = mac_window(window)
    if ns is None:
        return
    ns.setIgnoresMouseEvents_(not clicks)
    ns.setHidesOnDeactivate_(False)
    ns.setLevel_(AppKit.NSStatusWindowLevel + 1)
    ns.setCollectionBehavior_(AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
                              | AppKit.NSWindowCollectionBehaviorStationary
                              | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
                              | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
    if not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
        ns.setSharingType_(AppKit.NSWindowSharingNone)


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
    mask = None
    if WINDOWS:
        # Pace animations with Qt's own precise timer at the screen's refresh rate, not by waiting for the
        # system's "screen refreshed" signal: when little else on the desktop is changing, Windows sends that
        # signal in irregular bursts (measured here: gaps of 12 to 90 ms), and every animation stalls with it.
        os.environ.setdefault("QSG_NO_VSYNC", "1")
        try:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))     # per monitor, as Qt would set it
        except Exception:
            pass
        mask = edge_mask(user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
    from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QFont, QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from . import history                                 # noqa: F401  (and everything it imports)
    guarded = keep_overlays_out() if WINDOWS else True    # Windows: no imports of new extension modules after this line
    front_before = {"app": None}                          # macOS: the program that was in front before one of our windows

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
        live = Signal(bool, str, str)
        setup = Signal(str)               # the setup window: what to show, as JSON (never a key)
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

        @Slot(str)
        def setupSend(self, what: str) -> None:
            """A button of the setup window. A key typed there goes to the app over this pipe and nowhere else."""
            try:
                tell(t="setup", **json.loads(what))
            except Exception:
                pass

        @Slot(str)
        def liveButton(self, what: str) -> None:
            tell(t="live_button", what=what)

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
                if MAC:
                    self._mac_front(window, hwnd)
                    return
                if dark_frame and hwnd not in self._dark:
                    self._dark.add(hwnd)
                    dwm = ctypes.WinDLL("dwmapi")
                    for attr, value in ((20, 1), (35, 0x00161010), (34, 0x00372722)):   # dark, caption, border (BGR)
                        dwm.DwmSetWindowAttribute(wt.HWND(hwnd), attr, ctypes.byref(ctypes.c_int(value)), 4)
                if not os.environ.get("UPDRAFT_FX_NO_FOCUS"):          # tests: do not take the keyboard
                    window.requestActivate()
                    if WINDOWS:
                        force_foreground(hwnd)
            except Exception as e:
                print(f"toFront: {e!r}", file=sys.stderr, flush=True)

        @Slot(QObject)
        def letGo(self, window) -> None:
            """A dialog was answered: give the keyboard back now, not when its closing animation ends.
            The answer releases the agent, and what it types in the next moment went to this window."""
            if not MAC:
                return
            try:
                ns = mac_window(window)
                if ns is not None:
                    ns.orderOut_(None)
                give_back(force=True)
            except Exception as e:
                print(f"letGo: {e!r}", file=sys.stderr, flush=True)

        def _mac_front(self, window, hwnd: int) -> None:
            """macOS: a program takes the keyboard as a whole. Remember who had it, take it, and hand
            it back when this window closes, so what the person asked for lands where they were."""
            import AppKit
            if hwnd not in self._dark:
                self._dark.add(hwnd)
                window.visibleChanged.connect(lambda *_, w=window: None if w.isVisible() else give_back())
            if os.environ.get("UPDRAFT_FX_NO_FOCUS"):
                return
            front = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
            if front is not None and front.processIdentifier() != os.getpid():
                front_before["app"] = front
            AppKit.NSApp.activateIgnoringOtherApps_(True)
            # Newer macOS can ignore the line above when another program is in front; asking the running
            # application object and making the window key are what still work there.
            try:
                AppKit.NSRunningApplication.currentApplication().activateWithOptions_(
                    AppKit.NSApplicationActivateAllWindows | AppKit.NSApplicationActivateIgnoringOtherApps)
                ns = mac_window(window)
                if ns is not None:
                    # A panel marked "non-activating" may hold the keyboard while another program stays in
                    # front, which is how launcher bars take typing. Qt makes a panel for a Qt.Dialog window.
                    if isinstance(ns, AppKit.NSPanel):
                        ns.setStyleMask_(ns.styleMask() | AppKit.NSWindowStyleMaskNonactivatingPanel)
                        ns.setBecomesKeyOnlyIfNeeded_(False)
                        ns.setFloatingPanel_(True)
                    ns.makeKeyAndOrderFront_(None)
                    QTimer.singleShot(400, lambda: print(
                        f"front: panel={isinstance(ns, AppKit.NSPanel)} key={bool(ns.isKeyWindow())}", file=sys.stderr, flush=True))
            except Exception as e:
                print(f"front: {e!r}", file=sys.stderr, flush=True)
            window.raise_()
            window.requestActivate()

    def give_back(force: bool = False) -> None:
        front, front_before["app"] = front_before["app"], None
        if front is not None and (force or not any(w.isVisible() and w is not window for w in app.topLevelWindows())):
            import AppKit
            front.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)

    QQuickWindow.setDefaultAlphaBuffer(True)
    app = QGuiApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    if MAC:
        import AppKit
        AppKit.NSApp.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)   # no Dock icon
        for wanted, here in (("Microsoft YaHei UI", "PingFang SC"), ("Segoe UI", "Helvetica Neue"), ("Consolas", "Menlo")):
            QFont.insertSubstitution(wanted, here)
    if mask is None:
        size = app.primaryScreen().size()
        mask = edge_mask(size.width(), size.height())
    bridge = Bridge()
    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("bridge", bridge)
    ctx.setContextProperty("maskUrl", QUrl.fromLocalFile(mask))
    here = Path(__file__).parent
    for name in ("overlay.qml", "dialogs.qml", "history.qml", "livebar.qml"):
        before = len(engine.rootObjects())
        engine.load(QUrl.fromLocalFile(str(here / name)))
        if len(engine.rootObjects()) == before:
            return 2
    window = engine.rootObjects()[0]
    if MAC:
        # A Qt "tool" window is hidden by macOS whenever another program is in front: not this one.
        window.setFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput
                        | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        mac_overlay(window)
        window.visibleChanged.connect(lambda: mac_overlay(window))     # Qt sets some of it again when it shows the window
    hwnd = int(window.winId())
    if WINDOWS and not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
        user32.SetWindowDisplayAffinity(hwnd, 0x11)          # the overlay is never part of a screenshot
    # The Live bar is ours too: it must stay above other programs, never take the keyboard, and
    # never be in a picture sent to the model (a model that sees a Stop button may click it).
    live_bar = engine.rootObjects()[3]
    if MAC:
        live_bar.setFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                          | Qt.NoDropShadowWindowHint)
        live_bar.visibleChanged.connect(lambda *_: mac_overlay(live_bar, clicks=True))
    elif WINDOWS and not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
        live_bar.visibleChanged.connect(lambda *_: live_bar.isVisible()
                                        and user32.SetWindowDisplayAffinity(int(live_bar.winId()), 0x11))
    # The side panel is a window of its own too (it can be dragged and folded), with the same rules.
    panel_win = next(w for w in app.allWindows() if w.objectName() == "panelWin")
    if MAC:
        panel_win.setFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                           | Qt.NoDropShadowWindowHint)
        panel_win.visibleChanged.connect(lambda *_: panel_win.isVisible() and mac_overlay(panel_win, clicks=True))
    elif WINDOWS and not os.environ.get("UPDRAFT_OVERLAY_CAPTURE"):
        panel_win.visibleChanged.connect(lambda *_: panel_win.isVisible()
                                         and user32.SetWindowDisplayAffinity(int(panel_win.winId()), 0x11))
    # Positions arrive in the system's own units: physical pixels on Windows, which the windows divide
    # by the screen's scale; points on macOS, which need no dividing, so they are scaled up first.
    unit = float(window.devicePixelRatio()) if MAC else 1.0

    stamps: dict[str, list[float]] = {}
    if os.environ.get("UPDRAFT_FX_STATS"):                   # frame timing, written to stderr at exit
        for name, w in zip(("overlay", "history"), (window, engine.rootObjects()[-1])):
            w.frameSwapped.connect(lambda n=name: stamps.setdefault(n, []).append(time.perf_counter()))

    def on_top() -> None:                                    # stay above newly opened windows, without focus
        if not window.isVisible():
            return
        if WINDOWS:
            user32.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        elif MAC:
            mac_overlay(window)
        if MAC and live_bar.isVisible():
            mac_overlay(live_bar, clicks=True)
        if MAC and panel_win.isVisible():
            mac_overlay(panel_win, clicks=True)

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
            bridge.dot.emit(float(m.get("x", 0)) * unit, float(m.get("y", 0)) * unit, str(m.get("label", "")))
        elif t == "say":
            bridge.say.emit(text)
        elif t == "ink":
            bridge.ink.emit(str(m.get("kind", "")), [float(v) * unit for v in m.get("coords", [])], str(m.get("label", "")))
        elif t == "clear":
            bridge.clearInk.emit()
        elif t == "confirm":
            bridge.confirm.emit(int(m.get("id", 0)), str(m.get("question", "")), str(m.get("yes", "")), str(m.get("no", "")),
                                float(m.get("timeout", 30)), str(m.get("title", "")), str(m.get("note", "")))
        elif t == "ask":
            bridge.ask.emit(str(m.get("title", "")), str(m.get("prompt", "")), str(m.get("hint", "")))
        elif t == "setup":
            bridge.setup.emit(json.dumps({k: v for k, v in m.items() if k != "t"}, ensure_ascii=False))
        elif t == "live":
            bridge.live.emit(bool(m.get("on")), str(m.get("phase", "")), str(m.get("mode", "")))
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
