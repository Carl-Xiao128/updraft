"""Live end-to-end check on the real desktop, against tests/fixture.ps1.

Run:  .venv\\Scripts\\python.exe tests\\live_check.py
It moves the real mouse and types, but only while the fixture window is in
front: every scripted step first checks that, and gives up otherwise.
"""
import ctypes, os, re, subprocess, sys, tempfile, time
from ctypes import wintypes as wt

os.environ["UPDRAFT_HOME"] = tempfile.mkdtemp(prefix="updraft-live-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from updraft.platform import system as win
from updraft.agent import Agent
from updraft.desktop import Desktop

win.prepare_process()
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
user32 = ctypes.WinDLL("user32")
HERE = os.path.dirname(os.path.abspath(__file__))


def fixture_title():
    found = []
    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        buf = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, buf, 512)
        if buf.value.startswith("Updraft Fixture"):
            found.append((hwnd, buf.value))
        return True
    user32.EnumWindows(cb, 0)
    return found[0] if found else (None, "")


class Plan:
    """Replies built from the element list the agent sent, like a model would."""
    name, recipient, tier = "plan", None, "high"

    def __init__(self, *turns):
        self.turns, self.prompts = list(turns), []

    def stream(self, system, text, image_b64):
        self.prompts.append(text)
        assert image_b64 and len(image_b64) > 1000
        if "Updraft Fixture" not in text.split("WINDOW IN FRONT:", 1)[1].split("\n", 1)[0]:
            yield 'done "the fixture is not in front; not touching anything"\n'
            return
        if not self.turns:
            yield 'done "finished"\n'
            return
        els = {}
        for m in re.finditer(r'#(\d+) (\w+) (?:"([^"]*)"|\(password field\)) at (\d+),(\d+)', text):
            els[m.group(3) if m.group(3) is not None else "PASSWORD"] = (m.group(1), m.group(4), m.group(5))
        yield self.turns.pop(0)(els) + "\n"


def run(desk, mode, *turns, confirm=None):
    p = Plan(*turns)
    ag = Agent({"mode": mode, "max_steps": 8, "confirm_risky": True, "consent": []},
               desk, p, confirm=confirm)
    r = ag.run("drive the fixture window")
    time.sleep(0.4)
    return r, p


def main():
    proc = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                             os.path.join(HERE, "fixture.ps1")],
                            creationflags=subprocess.CREATE_NO_WINDOW)
    failures = []

    def check(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name + (f"   [{detail}]" if detail and not cond else ""))
        if not cond:
            failures.append(name)

    try:
        hwnd = None
        for _ in range(60):
            hwnd, title = fixture_title()
            if hwnd:
                break
            time.sleep(0.25)
        check("fixture window opened", bool(hwnd))
        if not hwnd:
            return 1
        time.sleep(0.8)
        desk = Desktop()
        desk.init_thread()
        fg = win.foreground()
        if not fg["title"].startswith("Updraft Fixture"):
            # Windows did not give a background process the focus: click its title bar once.
            rect = wt.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            win.click(rect.left + 150, rect.top + 12)
            time.sleep(0.5)
            fg = win.foreground()
        check("fixture is in front", fg["title"].startswith("Updraft Fixture"), fg["title"])
        if failures:
            return 1

        # 1. elements: set a field by its Value pattern, press a button by element id
        r, p = run(desk, "drive",
                   lambda e: f'type #{e["Search"][0]} "cats"\nclick #{e["Go"][0]}',
                   lambda e: 'done "searched"')
        t = fixture_title()[1]
        check("element typing + element click", r.ok and "results for [cats]" in t, f"{t} | {r.summary} | {r.steps}")
        check("element list reached the model", '"Search"' in p.prompts[0] and '"Go"' in p.prompts[0])
        check("password field is marked, value never listed", "(password field)" in p.prompts[0])

        # 2. raw screenshot coordinates -> real clicks and Unicode typing
        r, p = run(desk, "drive",
                   lambda e: f'click {e["Search"][1]} {e["Search"][2]}\nkey ctrl+home\nkey ctrl+shift+end\ntype "dogs & 猫 ünï"\nkey enter',
                   lambda e: 'done "searched"')
        t = fixture_title()[1]
        check("coordinate click + keyboard typing (Unicode) + Enter",
              r.ok and "results for [dogs & 猫 ünï]" in t, f"{t} | {r.steps}")

        # 3. multi-line text into the notes box
        r, p = run(desk, "drive",
                   lambda e: f'click {e["Notes"][1]} {e["Notes"][2]}\ntype "line one"\nclick #{e["Go"][0]}',
                   lambda e: 'done "ok"')
        t = fixture_title()[1]
        check("typing after a coordinate click lands in the right field", "notes=[line one]" in t, f"{t} | {r.summary} | {r.steps}")

        # 3b. `type #N` when the field has no Value pattern: click, select all, type
        desk.set_value = lambda e, text: False
        r, p = run(desk, "drive",
                   lambda e: f'type #{e["Search"][0]} "birds"\nclick #{e["Go"][0]}',
                   lambda e: 'done "ok"')
        del desk.set_value
        t = fixture_title()[1]
        check("type #N falls back to click + select all + typing", "results for [birds]" in t, t)

        # 4. password field: refused by element, and refused when it has focus
        r, p = run(desk, "drive",
                   lambda e: f'type #{e["PASSWORD"][0]} "hunter2"',
                   lambda e: f'click {e["PASSWORD"][1]} {e["PASSWORD"][2]}\ntype "hunter2"',
                   lambda e: f'click #{e["Go"][0]}',
                   lambda e: 'done "ok"')
        t = fixture_title()[1]
        refused = sum("REFUSED" in s for s in r.steps)
        check("password field never typed into (by element or by focus)", "pw=0" in t and refused == 2,
              f"{t} | {r.steps}")

        # 5. a risky button asks first; no means no
        asked = []
        r, p = run(desk, "drive", lambda e: f'click #{e["Send"][0]}', confirm=lambda q: asked.append(q) or False)
        t = fixture_title()[1]
        check("Send asks first, and a no stops it", r.stopped == "denied" and "SENT" not in t and asked, f"{t} | {asked}")
        r, p = run(desk, "drive", lambda e: f'click {e["Send"][1]} {e["Send"][2]}', lambda e: 'done "sent"',
                   confirm=lambda q: asked.append(q) or True)
        t = fixture_title()[1]
        check("Send by raw coordinates also asks; a yes lets it through", "SENT" in t and len(asked) == 2, f"{t} | {asked}")

        # 6. dry-run and guide touch nothing
        before = fixture_title()[1]
        r, p = run(desk, "dry-run", lambda e: f'type #{e["Search"][0]} "zzz"\nclick #{e["Go"][0]}')
        r2, p = run(desk, "guide", lambda e: f'point #{e["Go"][0]} "press this"\nclick #{e["Go"][0]}', lambda e: 'done "x"')
        check("dry-run and guide change nothing", fixture_title()[1] == before, fixture_title()[1])

        # 7. instant commands need no model
        r, p = run(desk, "drive")
        ag = Agent({"mode": "drive", "max_steps": 3, "confirm_risky": True, "consent": []}, desk, Plan())
        if win.foreground()["title"].startswith("Updraft Fixture"):
            t0 = time.perf_counter()
            r = ag.run("press tab")
            ms = (time.perf_counter() - t0) * 1000
            check(f"instant command ran with no model ({ms:.0f} ms incl. a local frame)", r.ok and ag.provider.prompts == [])
    finally:
        proc.kill()
    print("\n%d failure(s)" % len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
