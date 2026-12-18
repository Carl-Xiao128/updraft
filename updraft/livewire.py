"""The two realtime services Live can talk to, behind one set of calls.

`live.Live` knows nothing about message formats. It asks a wire for the messages
to send (`setup`, `audio`, `image`, `tool_result`, ...) and hands it each message
that arrives; `read` turns that into the same few events for both services:

    ("speech", bool)   ("heard", text)   ("reply", text, final)   ("audio", pcm)
    ("call", id, name, args)   ("done", status, usage)   ("error", code, message)

The differences that matter:

                      OpenAI Realtime               Gemini Live
    microphone        24 kHz                        16 kHz
    replies           text, or voice                voice only; we show its transcript
    pictures          items we can take out again   a video stream (1 a second at most);
                                                    the service trims old context itself
    holding a reply   yes (the "for me?" check)     no: it answers as soon as you pause
    session length    about an hour                 about 10 minutes a socket; a handle
                                                    carries the conversation to the next
"""
from __future__ import annotations

import base64
import re
import time

GEMINI_URL = ("wss://generativelanguage.googleapis.com/ws/"
              "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent")
# Gemini writes Chinese with a space between words ("请 点击 发送"): take those out again.
_CJK = "\u3400-\u9fff\u3000-\u303f\uff00-\uffef"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])")
HANDLE_LASTS = 2 * 60 * 60          # how long Google keeps a session that can be picked up again


class OpenAIWire:
    name = "openai"
    recipient = "OpenAI"
    key_name = "openai"
    default_model = "gpt-realtime-2.1"
    mic_rate = 24_000
    keeps_images = True             # pictures are items: we delete the old ones ourselves
    image_gap = 0.0
    can_hold_reply = True
    waits_for_ready = False
    free_tier_note = False

    def address(self, model: str, key: str) -> tuple[str, dict]:
        return f"wss://api.openai.com/v1/realtime?model={model}", {"Authorization": f"Bearer {key}"}

    def setup(self, prompt: str, tools: list, cfg: dict, speak: bool, respond: bool, close_mic: bool) -> list[dict]:
        from . import live
        return [live.session_update(prompt, speak, respond=respond, voice=str(cfg.get("live_voice_name") or "marin"),
                                    hearing=live.hearing_hint(cfg), close_mic=close_mic, silence_ms=silence_ms(cfg))]

    def is_ready(self, message: dict) -> bool:
        return True

    def read(self, message: dict) -> list[tuple]:
        from . import live
        ev = live.read_event(message)
        return [ev] if ev is not None else []

    def audio(self, pcm: bytes) -> dict:
        return {"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode("ascii")}

    def cancel(self) -> list[dict]:
        return [{"type": "response.cancel"}]

    def respond(self) -> list[dict]:
        return [{"type": "response.create"}]

    def text(self, text: str, respond: bool) -> list[dict]:
        out = [{"type": "conversation.item.create",
                "item": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}}]
        return out + self.respond() if respond else out

    def tool_result(self, call_id: str, name: str, result_json: str, result: dict, respond: bool) -> list[dict]:
        out = [{"type": "conversation.item.create",
                "item": {"type": "function_call_output", "call_id": call_id, "output": result_json}}]
        return out + self.respond() if respond else out

    def image(self, item: str, jpeg_b64: str, text: str | None) -> list[dict]:
        content = [{"type": "input_image", "image_url": "data:image/jpeg;base64," + jpeg_b64}]
        if text is not None:
            content.insert(0, {"type": "input_text", "text": text})
        return [{"type": "conversation.item.create",
                 "item": {"id": item, "type": "message", "role": "user", "content": content}}]

    def forget(self, item: str) -> list[dict]:
        return [{"type": "conversation.item.delete", "item_id": item}]


class GeminiWire:
    name = "gemini"
    recipient = "Google"
    key_name = "gemini"
    default_model = "gemini-4-live"
    mic_rate = 16_000
    keeps_images = False            # frames are a stream; context compression drops the old ones
    image_gap = 1.0                 # the service takes one picture a second at most
    can_hold_reply = False
    waits_for_ready = True
    free_tier_note = True

    def __init__(self) -> None:
        self.handle = ""            # lets the next socket carry this conversation on
        self.handle_at = 0.0
        self._words = ""            # what the person is saying, as it arrives in pieces
        self._speaking = False
        self._usage: dict = {}

    def address(self, model: str, key: str) -> tuple[str, dict]:
        return GEMINI_URL, {"x-goog-api-key": key}

    def setup(self, prompt: str, tools: list, cfg: dict, speak: bool, respond: bool, close_mic: bool) -> list[dict]:
        model = str(cfg.get("live_model") or self.default_model)
        generation: dict = {"responseModalities": ["AUDIO"],       # this family only answers aloud
                            "mediaResolution": str(cfg.get("live_media_resolution") or "MEDIA_RESOLUTION_MEDIUM")}
        voice = str(cfg.get("live_gemini_voice") or "")
        if voice:
            generation["speechConfig"] = {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}
        if cfg.get("stt_language"):
            prompt += f"\n\nThe person speaks {cfg['stt_language']}."
        elif cfg.get("language", "en") == "zh":
            prompt += "\n\nThe person speaks Mandarin Chinese and English, often mixed in one sentence."
        setup: dict = {
            "model": model if model.startswith("models/") else "models/" + model,
            "generationConfig": generation,
            "systemInstruction": {"parts": [{"text": prompt}]},
            "tools": [{"functionDeclarations": [{"name": t["name"], "description": t["description"],
                                                 "parameters": t["parameters"]} for t in tools]}],
            "inputAudioTranscription": {},
            "outputAudioTranscription": {},
            "realtimeInputConfig": {"activityHandling": "START_OF_ACTIVITY_INTERRUPTS",
                                    "automaticActivityDetection": {"silenceDurationMs": silence_ms(cfg), "prefixPaddingMs": 300,
                                                                   "endOfSpeechSensitivity": "END_SENSITIVITY_HIGH"}},
            "contextWindowCompression": {"slidingWindow": {}},     # or sound plus pictures end after two minutes
            "sessionResumption": {},
        }
        if self.handle and time.monotonic() - self.handle_at < HANDLE_LASTS:
            setup["sessionResumption"] = {"handle": self.handle}
        self._words, self._speaking = "", False
        return [{"setup": setup}]

    def is_ready(self, message: dict) -> bool:
        return "setupComplete" in message or "setup_complete" in message

    # ---------------------------------------------------------------- what arrives

    def _said(self) -> list[tuple]:
        """The person's sentence is over: the service has started on its answer."""
        if not self._speaking:
            return []
        words, self._words, self._speaking = _CJK_GAP.sub("", self._words.strip()), "", False
        return [("speech", False), ("heard", words)]

    def read(self, message: dict) -> list[tuple]:
        out: list[tuple] = []
        if "error" in message:
            e = message.get("error") or {}
            return [("error", str(e.get("status") or e.get("code") or "error"), str(e.get("message", ""))[:200])]
        update = message.get("sessionResumptionUpdate")
        if isinstance(update, dict) and update.get("resumable") and update.get("newHandle"):
            self.handle, self.handle_at = str(update["newHandle"]), time.monotonic()
        meta = message.get("usageMetadata")
        if isinstance(meta, dict):
            self._usage = {"input_tokens": int(meta.get("promptTokenCount") or 0),
                           "output_tokens": int(meta.get("responseTokenCount") or 0) + int(meta.get("thoughtsTokenCount") or 0)}
        activity = message.get("voiceActivity")
        if isinstance(activity, dict) and activity.get("type") == "ACTIVITY_START" and not self._speaking:
            self._speaking = True
            out.append(("speech", True))
        content = message.get("serverContent")
        if isinstance(content, dict):
            heard = content.get("inputTranscription")
            if isinstance(heard, dict) and heard.get("text"):
                if not self._speaking:
                    self._speaking = True
                    out.append(("speech", True))
                self._words += str(heard["text"])
                if heard.get("finished"):
                    out += self._said()
            if content.get("interrupted") and not self._speaking:
                self._speaking = True                  # they talked over it; their words follow
                out.append(("speech", True))
            turn = content.get("modelTurn")
            if isinstance(turn, dict):
                for part in turn.get("parts") or []:
                    if not isinstance(part, dict) or part.get("thought"):
                        continue
                    inline = part.get("inlineData")
                    if isinstance(inline, dict) and inline.get("data"):
                        out += self._said()
                        try:
                            out.append(("audio", base64.b64decode(inline["data"])))
                        except ValueError:
                            pass
                    elif part.get("text"):
                        out += self._said()
                        out.append(("reply", str(part["text"]), False))
            spoken = content.get("outputTranscription")
            if isinstance(spoken, dict) and spoken.get("text"):
                out += self._said()
                out.append(("reply", str(spoken["text"]), False))
            if content.get("turnComplete"):
                out += self._said()
                usage, self._usage = self._usage, {}
                out += [("reply", "", True), ("done", "completed", usage)]
        call = message.get("toolCall")
        if isinstance(call, dict):
            out += self._said()
            for fc in call.get("functionCalls") or []:
                args = fc.get("args")
                out.append(("call", str(fc.get("id", "")), str(fc.get("name", "")),
                            args if isinstance(args, dict) else ({} if args is None else None)))
        return out

    # ---------------------------------------------------------------- what we send

    def audio(self, pcm: bytes) -> dict:
        return {"realtimeInput": {"audio": {"mimeType": f"audio/pcm;rate={self.mic_rate}",
                                            "data": base64.b64encode(pcm).decode("ascii")}}}

    def cancel(self) -> list[dict]:
        return []                   # there is no "stop talking" message: we drop what still arrives

    def respond(self) -> list[dict]:
        return []                   # it answers by itself

    def text(self, text: str, respond: bool) -> list[dict]:
        if respond:
            return [{"realtimeInput": {"text": text}}]
        return [{"clientContent": {"turns": [{"role": "user", "parts": [{"text": text}]}], "turnComplete": False}}]

    def tool_result(self, call_id: str, name: str, result_json: str, result: dict, respond: bool) -> list[dict]:
        return [{"toolResponse": {"functionResponses": [{"id": call_id, "name": name, "response": result}]}}]

    def image(self, item: str, jpeg_b64: str, text: str | None) -> list[dict]:
        out = [{"realtimeInput": {"video": {"mimeType": "image/jpeg", "data": jpeg_b64}}}]
        if text:
            # A look nobody asked for: its words (the window, the numbered controls) go in as context that
            # asks for no reply. Without them the model has the picture only and guesses at control numbers.
            out += self.text(text, respond=False)
        return out

    def forget(self, item: str) -> list[dict]:
        return []


WIRES = {"openai": OpenAIWire, "gemini": GeminiWire}


def silence_ms(cfg: dict) -> int:
    """How long the quiet after speech must last before the turn counts as finished. Shorter starts the
    work sooner; too short cuts a slow speaker off mid-sentence."""
    try:
        return max(150, min(2000, int(cfg.get("live_silence_ms") or 300)))
    except (TypeError, ValueError):
        return 300


def wire_for(cfg: dict):
    return WIRES.get(str(cfg.get("live_provider") or "openai").lower(), OpenAIWire)()
