"""The MCP server: the protocol, and that every tool goes through the same safety gate as the agent."""
from fakes import FakeDesktop, el
from updraft.mcp_server import Server, TOOLS


class Quiet:
    """No windows: records what would be shown, answers questions with a fixed reply."""
    def __init__(self, answer=False):
        self.answer, self.asked = answer, []
    def status(self, *a, **k): ...
    def target(self, *a, **k): ...
    def say(self, *a, **k): ...
    def ink(self, *a, **k): ...
    def clear(self, *a, **k): ...
    def close(self): ...
    def confirm(self, question):
        self.asked.append(question)
        return self.answer


def server(desktop=None, answer=False):
    s = Server(desktop=desktop or FakeDesktop([el(1, "Button", "OK"), el(2, "Edit", "Name")]),
               screen=Quiet(answer), watch=False)
    s.agent._settle_seen = lambda *a, **k: None
    s.agent._settle = lambda *a, **k: None
    return s


def call(s, name, **args):
    r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    return r["result"]


def text(result):
    return "\n".join(c["text"] for c in result["content"] if c["type"] == "text")


def test_protocol_basics():
    s = server()
    r = s.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
    assert r["result"]["protocolVersion"] == "2025-03-26" and "tools" in r["result"]["capabilities"]
    assert s.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    names = [t["name"] for t in s.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
    assert names == [t["name"] for t in TOOLS] and "look" in names and "click" in names
    assert s.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"] == -32601


class Telling(FakeDesktop):
    """A desktop whose programs say what they show: text, the focused control, field contents."""
    said = ["Display is 0"]
    focus = ("Edit", "Name", "")
    def screen_size(self): return (1920, 1080)
    def texts(self): return list(self.said)
    def focus_info(self): return self.focus
    def read(self, e=None, limit=4000): return self.focus[2][:limit]
    def click(self, x, y, button="left", double=False):
        super().click(x, y, button, double)
        self.said = ["Display is 408"]
    def type_text(self, text, should_stop):
        self.focus = ("Edit", "Name", text)
        return super().type_text(text, should_stop)


def test_look_is_text_unless_a_picture_is_asked_for():
    s = server(Telling([el(1, "Button", "OK"), el(2, "Edit", "Name"), el(3, "Button", "No")]))
    r = call(s, "look")
    assert [c["type"] for c in r["content"]] == ["text"] and not r["isError"]
    assert '#1 Button "OK"' in text(r) and "SCREEN: " in text(r) and "Display is 0" in text(r)
    assert [c["type"] for c in call(s, "look", image=True)["content"]] == ["image", "text"]


def test_program_that_reports_nothing_gets_a_picture():
    r = call(server(FakeDesktop([])), "look")
    assert [c["type"] for c in r["content"]] == ["image", "text"]


def test_action_says_what_changed_and_confirms_the_expected_text():
    s = server(Telling([el(1, "Button", "Equals"), el(2, "Edit", "Name"), el(3, "Button", "No")]))
    call(s, "look")
    r = call(s, "click", element=1, expect="408")
    t = text(r)
    assert "FOUND in the window's text" in t and "'Display is 408'" in t and "text gone" in t
    assert not any(c["type"] == "image" for c in r["content"])


def test_expected_text_missing_is_reported_with_a_picture(monkeypatch):
    import updraft.mcp_server as m
    clock = [0.0]
    monkeypatch.setattr(m.time, "monotonic", lambda: clock.__setitem__(0, clock[0] + 0.3) or clock[0])
    monkeypatch.setattr(m.time, "sleep", lambda s: None)
    s = server(Telling([el(1, "Button", "Equals"), el(2, "Edit", "Name"), el(3, "Button", "No")]))
    r = call(s, "click", element=1, expect="9999")
    assert "NOT FOUND" in text(r) and any(c["type"] == "image" for c in r["content"])


def test_read_text_and_typed_text_is_read_back():
    d = Telling([el(1, "Button", "OK"), el(2, "Edit", "Name"), el(3, "Button", "No")])
    s = server(d, answer=True)
    r = call(s, "type_text", text="hello there", expect="hello there")
    assert "FOUND in the control that has the keyboard" in text(r)
    assert "hello there" in text(call(s, "read_text"))
    d2 = FakeDesktop([el(1, "Edit", "Password", password=True)])
    d2.read = lambda e=None, limit=4000: "secret"
    d2.focus_info = lambda: ("Edit", "Password", "")
    s2 = server(d2)
    call(s2, "look")
    assert "secret" not in text(call(s2, "read_text", element=1))


def test_click_element_acts_and_looks_again():
    d = FakeDesktop([el(1, "Button", "OK")])
    r = call(server(d), "click", element=1)
    assert d.calls == [("click", 150, 120, "left", False)]
    assert not r["isError"] and "click #1 -> ok" in text(r) and any(c["type"] == "image" for c in r["content"])


def test_bad_arguments_are_an_error_answer():
    r = call(server(), "click")
    assert r["isError"] and "element number" in text(r)
    assert call(server(), "nonexistent")["isError"]


def test_password_field_is_refused():
    d = FakeDesktop([el(1, "Edit", "Password", password=True)])
    r = call(server(d), "type_text", element=1, text="hunter2")
    assert r["isError"] and "REFUSED" in text(r) and d.calls == []


def test_typing_keeps_quotes_and_line_breaks():
    d = FakeDesktop()
    r = call(server(d, answer=True), "type_text", text='say "hi"\\there', look_after=False)
    assert not r["isError"], text(r)
    assert d.calls[-1] == ("type", 'say "hi"\\there')


def test_opening_something_not_named_asks_first_and_no_means_no():
    d = FakeDesktop()
    s = server(d, answer=False)
    r = call(s, "open_target", target="calc")
    assert r["isError"] and s.screen.asked and not [c for c in d.calls if c[0] == "open"]


def test_named_app_opens_without_a_question():
    d = FakeDesktop()
    s = server(d)
    r = call(s, "open_target", target="notepad", request="open notepad for me")
    assert not r["isError"], text(r)
    assert ("open", "app", "notepad") in d.calls and not s.screen.asked


def test_person_moving_the_mouse_stops_the_next_action():
    d = FakeDesktop([el(1, "Button", "OK")])
    s = server(d)
    call(s, "click", element=1, look_after=False)
    d.ptr = (900, 900)                                   # the person grabbed the mouse
    r = call(s, "click", element=1, look_after=False)
    assert r["isError"] and "takeover" in text(r) and len(d.calls) == 1


def test_esc_twice_blocks_everything_until_resume():
    d = FakeDesktop([el(1, "Button", "OK")])
    s = server(d)
    s._on_stop()
    r = call(s, "click", element=1)
    assert r["isError"] and "Esc twice" in text(r) and d.calls == []
    assert not call(s, "look")["isError"]                # looking is still allowed
    call(s, "resume")
    assert not call(s, "click", element=1, look_after=False)["isError"]
