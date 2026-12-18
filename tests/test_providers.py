"""Providers against local fake servers: request shape out, streamed text in."""
import json, os, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("UPDRAFT_HOME", tempfile.mkdtemp(prefix="updraft-test-"))

import pytest
from updraft import providers

SEEN = {}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN["path"], SEEN["body"], SEEN["headers"] = self.path, body, dict(self.headers)
        if self.server.mode == "fail":
            self.send_response(401); self.end_headers()
            self.wfile.write(b'{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key sk-ant-SECRETSECRETSECRET"}}')
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        parts = ["click 10", " 20\nkey ", "ctrl+s\n", 'done "ok"']
        if self.path.endswith("/chat/completions"):
            for p in parts:
                self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) + "\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
        else:   # Anthropic Messages API event stream
            def ev(name, data):
                self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
            ev("message_start", {"type": "message_start", "message": {
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"],
                "content": [], "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 0}}})
            ev("content_block_start", {"type": "content_block_start", "index": 0,
                                       "content_block": {"type": "text", "text": ""}})
            for p in parts:
                ev("content_block_delta", {"type": "content_block_delta", "index": 0,
                                           "delta": {"type": "text_delta", "text": p}})
            ev("content_block_stop", {"type": "content_block_stop", "index": 0})
            ev("message_delta", {"type": "message_delta",
                                 "delta": {"stop_reason": self.server.stop, "stop_sequence": None},
                                 "usage": {"output_tokens": 9}})
            ev("message_stop", {"type": "message_stop"})


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.mode, srv.stop = "ok", "end_turn"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()


def test_compatible_streams_and_sends_image(server, monkeypatch):
    monkeypatch.setenv("UPDRAFT_OLLAMA_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    p = providers.make("ollama:some-vision-model")
    assert p.recipient is None                      # local: nothing leaves the PC
    out = "".join(p.stream("SYS", "REQUEST: x", "QUJD"))
    assert out == 'click 10 20\nkey ctrl+s\ndone "ok"'
    msgs = SEEN["body"]["messages"]
    assert msgs[0] == {"role": "system", "content": "SYS"}
    assert msgs[1]["content"][0]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"
    assert SEEN["body"]["stream"] is True and SEEN["path"] == "/v1/chat/completions"


def test_anthropic_streams_through_the_sdk(server, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-real-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    p = providers.make("anthropic:claude-opus-5-5", {"effort": "low"})
    assert p.recipient == "Anthropic" and p.tier == "high"
    out = "".join(p.stream("SYS", "REQUEST: x", "QUJD"))
    assert out == 'click 10 20\nkey ctrl+s\ndone "ok"'
    b = SEEN["body"]
    assert b["model"] == "claude-opus-5-5" and b["stream"] is True
    assert b["messages"][0]["content"][0]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": "QUJD"}
    assert b["output_config"] == {"effort": "low"} and b["fallbacks"] == "default"
    assert "thinking" not in b and "temperature" not in b
    assert "server-side-fallback-2026-07-01" in SEEN["headers"].get("anthropic-beta", "")


def test_anthropic_refusal_and_auth_errors_are_plain_and_scrubbed(server, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-real-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    server.stop = "refusal"
    with pytest.raises(providers.ProviderError, match="declined"):
        "".join(providers.make("anthropic:claude-opus-5-5").stream("S", "t", None))
    server.mode = "fail"
    with pytest.raises(providers.ProviderError) as e:
        "".join(providers.make("anthropic:claude-opus-5-5").stream("S", "t", None))
    assert "SECRET" not in str(e.value) and "sk-ant" not in str(e.value)


def test_remote_plain_http_is_refused():
    with pytest.raises(providers.ProviderError, match="https"):
        providers.make("compatible:m", {"base_url": "http://example.com/v1"})
    assert providers.make("compatible:m", {"base_url": "https://example.com/v1"}).recipient == "https://example.com/v1"


def test_demo_and_unknown():
    assert providers.make("demo").recipient is None
    with pytest.raises(providers.ProviderError):
        providers.make("nonsense:x")
