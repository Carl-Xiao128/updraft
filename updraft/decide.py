"""Quick yes/no judgments from a small, fast model (OpenAI's or Google's decisions endpoint).

Live mode uses it for two things the big model should not spend a turn on: "has
this happened on screen?" and "was that sentence meant for the assistant?".
It answers with a probability, never with text, so nothing it reads from the
screen can come back as an instruction.
"""
from __future__ import annotations

import time

MODEL = "gpt-6-luna"
URL = "https://api.openai.com/v1/decisions"
GEMINI_MODEL = "gemini-decision-2"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/decisions"

FOR_ME = ("Is this transcript a request, question or instruction addressed to the computer assistant "
          "(as opposed to background talk, a phone call, a video playing, or the speaker talking to someone else)?")


class Decider:
    recipient = "OpenAI"

    def __init__(self, key: str, url: str = URL, model: str = MODEL) -> None:
        self.key, self.url, self.model = key, url, model
        self.last_ms = 0.0
        self._client = None

    def ask(self, question: str, text: str = "", image_b64: str | None = None, timeout: float = 15.0) -> float | None:
        """The probability, 0 to 1, that the answer to `question` is yes; None when no usable answer came."""
        import httpx
        parts: list[dict] = [{"type": "input_text", "text": text or "(nothing)"}]
        if image_b64:
            parts.append({"type": "input_image", "image_url": "data:image/jpeg;base64," + image_b64})
        body = {"model": self.model, "input": [{"role": "user", "content": parts}],
                "questions": [{"name": "q", "type": "predicate", "instructions": question}]}
        t0 = time.monotonic()
        try:
            if self._client is None:
                self._client = _client(timeout)                   # one warm connection for every question
            r = self._client.post(self.url, json=body, headers={"Authorization": f"Bearer {self.key}"})
            r.raise_for_status()
            return probability(r.json())
        except Exception:
            return None
        finally:
            self.last_ms = (time.monotonic() - t0) * 1000


class GeminiDecider:
    """The same question put to Google's decision model. Its yes/no answer type is called "noul"."""
    recipient = "Google"

    def __init__(self, key: str, url: str = GEMINI_URL, model: str = GEMINI_MODEL) -> None:
        self.key, self.url, self.model = key, url, model
        self.last_ms = 0.0
        self._client = None

    def ask(self, question: str, text: str = "", image_b64: str | None = None, timeout: float = 15.0) -> float | None:
        blocks: list[dict] = [{"type": "text", "text": (text or "(nothing)") + "\n"}]
        if image_b64:
            blocks.append({"type": "image", "data": image_b64, "mime_type": "image/jpeg"})
        body = {"model": self.model, "input": blocks, "questions": {"q": {"type": "noul", "instructions": question}}}
        t0 = time.monotonic()
        try:
            if self._client is None:
                self._client = _client(timeout)
            r = self._client.post(self.url, json=body, headers={"x-goog-api-key": self.key})
            r.raise_for_status()
            return gemini_probability(r.json())
        except Exception:
            return None
        finally:
            self.last_ms = (time.monotonic() - t0) * 1000


def _client(timeout: float):
    import httpx
    from .live import system_trust
    return httpx.Client(timeout=timeout, verify=system_trust())


def gemini_probability(reply: dict) -> float | None:
    """The probability in a Gemini decisions reply; None when it is blocked, malformed or out of range."""
    try:
        feedback = reply.get("prompt_feedback") or reply.get("promptFeedback") or {}
        if feedback.get("block_reason") or feedback.get("blockReason"):
            return None
        answer = reply["answers"]["q"]
        if answer.get("type") != "noul":
            return None
        p = float(answer["noul"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    return p if 0.0 <= p <= 1.0 else None


def decider_for(cfg: dict, get_key):
    """The checker to use: `decide_provider` (openai | gemini), or with "auto" the same company Live
    talks to when its key is there, so one conversation goes to one place. None: no key for any."""
    want = str(cfg.get("decide_provider") or "auto").lower()
    order = [want] if want in ("openai", "gemini") else (
        ["gemini", "openai"] if str(cfg.get("live_provider") or "openai").lower() == "gemini" else ["openai", "gemini"])
    for name in order:
        key = get_key(name)
        if key:
            model = str(cfg.get("decide_model") or "")
            if name == "gemini":
                return GeminiDecider(key, model=model or GEMINI_MODEL)
            return Decider(key, model=model or MODEL)
    return None


def probability(reply: dict) -> float | None:
    """The one probability in a decisions reply; None for anything malformed or out of range."""
    try:
        (answer,) = reply["answers"]
        p = float(answer["probability"])
    except (KeyError, TypeError, ValueError):
        return None
    return p if 0.0 <= p <= 1.0 else None


def verdict(p: float | None) -> str:
    return "unknown" if p is None else "yes" if p >= 0.7 else "no" if p <= 0.3 else "unsure"
