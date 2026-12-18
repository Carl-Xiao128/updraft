"""Voice in and out. Speech is turned into text on this PC (faster-whisper):
your voice never leaves the machine. Replies can be spoken with the voice
built into Windows."""
from __future__ import annotations

import threading
import wave

import numpy as np

RATE = 16000


def _add_gpu_libraries() -> None:
    """Let the speech engine find the NVIDIA libraries pip installed, if any."""
    import importlib.util
    import os
    spec = importlib.util.find_spec("nvidia")
    for root in (spec.submodule_search_locations if spec else []):
        for name in os.listdir(root):
            d = os.path.join(root, name, "bin")
            if os.path.isdir(d):
                os.add_dll_directory(d)
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")


class Recorder:
    """The microphone, open only between start() and stop()."""

    def __init__(self) -> None:
        self._chunks: list[np.ndarray] = []
        self.level = 0.0               # loudest sample of the latest chunk
        self._recent = np.zeros(1024, dtype="float32")
        self._stream = None
        self._lock = threading.Lock()

    def start(self) -> None:
        import sounddevice as sd
        with self._lock:
            if self._stream is not None:
                return
            self._chunks = []
            self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                          callback=self._on_audio)
            self._stream.start()

    def _on_audio(self, indata, frames, t, status) -> None:
        mono = indata[:, 0].copy()
        self._chunks.append(mono)
        self.level = float(np.abs(indata).max())
        self._recent = np.concatenate([self._recent, mono])[-1024:]

    def spectrum(self, bars: int = 40) -> np.ndarray:
        """The last 64 ms of sound as `bars` loudness values 0..1, low voice tones to high."""
        x = self._recent * np.hanning(len(self._recent))
        mag = np.abs(np.fft.rfft(x))                       # 513 bins, 15.6 Hz each at 16 kHz
        edges = np.geomspace(5, 320, bars + 1).astype(int)  # about 80 Hz to 5 kHz
        out = np.array([mag[a:max(b, a + 1)].mean() for a, b in zip(edges[:-1], edges[1:])])
        out = np.log1p(out * 12) / 4.4 * np.linspace(0.8, 1.9, bars)   # lift the quieter high tones
        return np.clip(out, 0, 1)

    def stop(self) -> np.ndarray:
        with self._lock:
            s, self._stream = self._stream, None
        if s is not None:
            s.stop()
            s.close()
        if not self._chunks:
            return np.zeros(0, dtype="float32")
        return np.concatenate(self._chunks)


def read_wav(path: str) -> np.ndarray:
    """A WAV file as 16 kHz mono float32."""
    with wave.open(path, "rb") as w:
        rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError("only 16-bit WAV files are supported")
    a = np.frombuffer(raw, dtype="<i2").astype("float32") / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if rate != RATE:
        n = int(len(a) * RATE / rate)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("float32")
    return a


def to_simplified(text: str) -> str:
    """Chinese text in Simplified characters; other text unchanged. The speech model often writes Traditional."""
    if not any("\u3400" <= c <= "\u9fff" for c in text):
        return text
    try:
        import zhconv
        return zhconv.convert(text, "zh-cn")
    except Exception:
        return text


class Transcriber:
    """Speech to text on this PC. Loads once; uses the GPU when it can."""

    def __init__(self, model: str = "small", language: str = "") -> None:
        self.model_name, self.language = model, language or None
        self.simplified = True       # Chinese comes out in Simplified characters
        self.device = ""
        self._model = None
        self._lock = threading.Lock()

    def load(self) -> str:
        """Load the model (first time: a one-off download). Returns the device used."""
        with self._lock:
            if self._model is not None:
                return self.device
            try:
                _add_gpu_libraries()
            except Exception:
                pass
            from faster_whisper import WhisperModel
            last = None
            for device, compute in (("cuda", "float16"), ("cpu", "int8")):
                try:
                    m = WhisperModel(self.model_name, device=device, compute_type=compute)
                    # a missing GPU library only shows up when it is first used
                    list(m.transcribe(np.zeros(RATE // 2, dtype="float32"), language="en")[0])
                    self._model, self.device = m, device
                    return device
                except Exception as e:   # no CUDA libraries: fall back to the CPU
                    last = e
            raise RuntimeError(f"could not load the speech model: {last}")

    def transcribe(self, audio: np.ndarray) -> str:
        if len(audio) < RATE * 0.3:
            return ""
        if float(np.abs(audio).max()) < 0.004:
            return ""          # silence: do not let the model imagine words
        self.load()
        segments, _info = self._model.transcribe(
            audio, language=self.language, beam_size=1, vad_filter=True,
            condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.8).strip()
        return to_simplified(text) if self.simplified else text


class Speaker:
    """Spoken replies with the system voice. Off unless turned on."""

    def __init__(self) -> None:
        self._voice = None
        self._lock = threading.Lock()

    def say(self, text: str) -> None:
        threading.Thread(target=self._say, args=(text,), daemon=True).start()

    def _say(self, text: str) -> None:
        from .platform import system
        if hasattr(system, "say"):                 # macOS: the system's own speech program
            try:
                self.stop()
                self._voice = system.say(text)
            except Exception:
                pass
            return
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            with self._lock:
                self._voice = comtypes.client.CreateObject("SAPI.SpVoice")
                self._voice.Speak(text, 1 | 2)      # async, purge what was queued
                self._voice.WaitUntilDone(60000)
        except Exception:
            pass

    def busy(self) -> bool:
        """Whether it is speaking now (known only for the system speech program)."""
        v = self._voice
        return bool(v is not None and hasattr(v, "poll") and v.poll() is None)

    def stop(self) -> None:
        v = self._voice
        if v is not None:
            try:
                if hasattr(v, "terminate"):
                    v.terminate()
                    return
                v.Speak("", 1 | 2)
            except Exception:
                pass
