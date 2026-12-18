"""A desktop that records what it was asked to do and touches nothing."""
from updraft import screen
from updraft.platform import Element


class FakeDesktop:
    def __init__(self, elements=None, process="notepad.exe", title="Untitled - Notepad"):
        self.calls = []
        self.els = elements or []
        self.process, self.title = process, title
        self.ptr = (100, 100)
        self.focus_pw = False
        self.under = ("", "", False)
        self.mods = False
        self.moved = set()      # element ids that changed since the snapshot
        self.value_ok = True
        self.user_moves_after = None

    def init_thread(self): return True
    def frame(self, tier): return screen.fake_frame(1920, 1080, "standard")
    def elements(self): return self.els
    def foreground(self): return {"process": self.process, "title": self.title}
    def pointer(self): return self.ptr
    def at_point(self, x, y): return self.under
    def focus_is_password(self): return self.focus_pw
    def still_there(self, e): return e.id not in self.moved
    def modifiers_held(self): return self.mods

    def _ptr(self, x, y):
        self.ptr = (x, y)
        if self.user_moves_after is not None and len(self.calls) >= self.user_moves_after:
            self.ptr = (x + 500, y + 300)   # the person grabbed the mouse

    def click(self, x, y, button="left", double=False):
        self.calls.append(("click", x, y, button, double)); self._ptr(x, y)
    def move(self, x, y): self.calls.append(("move", x, y)); self._ptr(x, y)
    def drag(self, a, b, c, d): self.calls.append(("drag", a, b, c, d)); self._ptr(c, d)
    def scroll(self, direction, n): self.calls.append(("scroll", direction, n))
    def press(self, keys): self.calls.append(("press", tuple(keys)))
    def type_text(self, text, should_stop):
        self.calls.append(("type", text)); return len(text)
    def set_value(self, e, text):
        if self.value_ok:
            self.calls.append(("set_value", e.id, text))
        return self.value_ok
    def resolve_open(self, target, exact=False):
        return (target, ["app", target]) if target.lower() != "nonesuch" else None
    def open(self, command): self.calls.append(("open", *command))


def el(i, kind, name, box=(100, 100, 200, 140), password=False):
    return Element(i, kind + "Control", name, *box, password=password)


class Script:
    """A provider that replies with fixed text, one reply per turn."""
    name, recipient, tier = "script", None, "standard"

    def __init__(self, *replies, recipient=None, chunk=7):
        self.replies, self.recipient, self.chunk = list(replies), recipient, chunk
        self.prompts = []

    def stream(self, system, text, image_b64):
        self.prompts.append(text)
        reply = self.replies.pop(0) if self.replies else 'done "out of script"'
        for i in range(0, len(reply), self.chunk):
            yield reply[i:i + self.chunk]
