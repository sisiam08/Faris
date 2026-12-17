"""Text-to-speech. Local-first: the OS voice on Windows (SAPI via
System.Speech, run without a window) or Piper when installed. Cloud TTS is
an explicit user opt-in and is not part of this module.

When a caller passes `on_level`, the text is synthesised to a temporary WAV,
its real sample envelope is measured and playback is clocked frame by frame so
the UI can react to the actual audio (see faris.voice.activity).
"""
from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import subprocess
import sys
import time
from typing import Callable, Protocol, runtime_checkable

log = logging.getLogger("faris.voice.tts")

TTS_FRAME_MS = 40


class TTSUnavailable(RuntimeError):
    pass


@runtime_checkable
class TTS(Protocol):
    async def speak(self, text: str) -> None:
        ...


class NullTTS:
    """No-op voice (used for tests and text-only sessions)."""

    def __init__(self):
        self.spoken: list[str] = []

    async def speak(self, text: str) -> None:
        if text:
            self.spoken.append(text)


def sapi_available() -> bool:
    return sys.platform == "win32"


# ── real sample envelope helpers ────────────────────────────────────────────
def _wav_samples(path) -> tuple:
    """Return (int16 numpy array [frames, channels] or 1-D mono, sample_rate)."""
    import wave
    import numpy as np
    with wave.open(str(path), "rb") as wf:
        channels = wf.getnchannels()
        width = wf.getsampwidth()
        rate = wf.getframerate()
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)
    if not raw or rate <= 0:
        return np.zeros(0, dtype="<i2"), max(rate, 16000)
    if width == 2:
        data = np.frombuffer(raw, dtype="<i2")
    elif width == 1:
        data = (np.frombuffer(raw, dtype=np.uint8).astype(np.int16) - 128) * 256
    elif width == 4:
        data = (np.frombuffer(raw, dtype="<i4") >> 16).astype(np.int16)
    else:
        raise TTSUnavailable(f"unsupported WAV sample width: {width}")
    if channels > 1:
        usable = (len(data) // channels) * channels
        data = data[:usable].reshape(-1, channels).mean(axis=1).astype(np.int16)
    return data, int(rate)


def _pcm_envelope(samples, sample_rate: int, frame_ms: int = TTS_FRAME_MS) -> list[float]:
    """Per-frame 0..1 level computed from real PCM samples (never synthesised)."""
    from faris.voice.activity import level_from_rms, rms_of
    try:
        import numpy as np
    except Exception:  # noqa: BLE001
        return []
    arr = np.asarray(samples)
    if arr.size == 0 or sample_rate <= 0:
        return []
    frame_len = max(1, int(sample_rate * frame_ms / 1000.0))
    out: list[float] = []
    for start in range(0, arr.size, frame_len):
        frame = arr[start:start + frame_len]
        if frame.size == 0:
            break
        out.append(level_from_rms(rms_of(frame)))
    return out


def wav_envelope(path, frame_ms: int = TTS_FRAME_MS) -> list[float]:
    """Measure the real sample envelope of a WAV file. [] if unreadable."""
    try:
        data, rate = _wav_samples(path)
    except Exception:  # noqa: BLE001
        return []
    try:
        return _pcm_envelope(data, rate, frame_ms)
    except Exception:  # noqa: BLE001
        return []


def play_levels(levels: list[float], frame_s: float, on_level: Callable[[float], None], *,
                clock: Callable[[], float] | None = None,
                sleep: Callable[[float], None] | None = None) -> None:
    """Emit an already-measured envelope paced against the playback clock."""
    clock = clock or time.monotonic
    sleep = sleep or time.sleep
    start = clock()
    for i, lv in enumerate(levels):
        target = start + i * frame_s
        delay = target - clock()
        if delay > 0:
            sleep(delay)
        try:
            on_level(float(lv))
        except Exception:  # noqa: BLE001
            log.debug("TTS level callback failed", exc_info=True)
    try:
        on_level(0.0)
    except Exception:  # noqa: BLE001
        pass


class WindowsSapiTTS:
    """Speak through the built-in Windows voice. Text is passed in an
    environment variable, never interpolated into a command line."""

    kind = "local"

    def __init__(self, voice: str = "", rate: int = 0, *,
                 player: Callable[[str], None] | None = None,
                 clock: Callable[[], float] | None = None,
                 sleep: Callable[[float], None] | None = None):
        self.voice = voice
        self.rate = rate
        self._player = player
        self._clock = clock
        self._sleep = sleep

    def _run_powershell(self, script: str, extra_env: dict) -> None:
        env = dict(os.environ)
        env.update(extra_env)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            env=env, capture_output=True, timeout=120, creationflags=flags)
        if proc.returncode != 0:
            err = (proc.stderr or b"").decode("utf-8", "replace").strip()[:200]
            raise TTSUnavailable(f"Windows speech failed: {err}")

    def _speak_direct(self, text: str) -> None:
        if not sapi_available():
            raise TTSUnavailable("Windows SAPI is only available on Windows")
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$s.Rate = {int(self.rate)};"
            "if ($env:FARIS_TTS_VOICE) { try { $s.SelectVoice($env:FARIS_TTS_VOICE) } catch {} };"
            "$s.Speak($env:FARIS_TTS_TEXT)"
        )
        self._run_powershell(script, {
            "FARIS_TTS_TEXT": text,
            "FARIS_TTS_VOICE": self.voice,
        })

    def _synth_to_wav(self, text: str, path: str) -> None:
        if not sapi_available():
            raise TTSUnavailable("Windows SAPI is only available on Windows")
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$s.Rate = {int(self.rate)};"
            "if ($env:FARIS_TTS_VOICE) { try { $s.SelectVoice($env:FARIS_TTS_VOICE) } catch {} };"
            "$s.SetOutputToWaveFile($env:FARIS_TTS_WAV);"
            "$s.Speak($env:FARIS_TTS_TEXT);"
            "$s.Dispose()"
        )
        self._run_powershell(script, {
            "FARIS_TTS_TEXT": text,
            "FARIS_TTS_VOICE": self.voice,
            "FARIS_TTS_WAV": str(path),
        })

    def _play_wav(self, path: str, levels: list[float], frame_s: float,
                  on_level: Callable[[float], None]) -> None:
        clock = self._clock
        sleep = self._sleep
        if self._player is not None:
            self._player(str(path))
            play_levels(levels, frame_s, on_level, clock=clock, sleep=sleep)
            return
        import sounddevice as sd
        data, rate = _wav_samples(path)
        import numpy as np
        audio = data.astype("float32") / 32768.0
        sd.play(audio, rate)
        try:
            play_levels(levels, frame_s, on_level, clock=clock, sleep=sleep)
        finally:
            try:
                sd.wait()
            except Exception:  # noqa: BLE001
                pass

    def _speak_sync(self, text: str, on_level: Callable[[float], None] | None = None,
                    on_start: Callable[[], None] | None = None) -> None:
        if not sapi_available():
            raise TTSUnavailable("Windows SAPI is only available on Windows")
        if on_level is None:
            self._speak_direct(text)
            return
        import tempfile
        fd, path = tempfile.mkstemp(prefix="faris-tts-", suffix=".wav")
        os.close(fd)
        try:
            self._synth_to_wav(text, path)
            levels = wav_envelope(path, TTS_FRAME_MS)
            if on_start is not None:
                try:
                    on_start()
                except Exception:  # noqa: BLE001
                    log.debug("TTS start callback failed", exc_info=True)
            self._play_wav(path, levels, TTS_FRAME_MS / 1000.0, on_level)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    async def speak(self, text: str, on_level: Callable[[float], None] | None = None,
                    on_start: Callable[[], None] | None = None) -> None:
        if text:
            await asyncio.to_thread(self._speak_sync, text, on_level, on_start)


def piper_available() -> bool:
    return importlib.util.find_spec("piper") is not None


class PiperTTS:
    """Optional neural voice. Requires `piper-tts` and a downloaded voice
    model (the user enables this explicitly)."""

    kind = "local"

    def __init__(self, model_path: str = ""):
        self.model_path = model_path
        self._voice = None

    def _load(self):
        if not piper_available():
            raise TTSUnavailable("piper-tts is not installed")
        if not self.model_path or not os.path.exists(self.model_path):
            raise TTSUnavailable("no Piper voice model configured")
        from piper import PiperVoice
        self._voice = PiperVoice.load(self.model_path)
        return self._voice

    def _speak_sync(self, text: str, on_level: Callable[[float], None] | None = None,
                    on_start: Callable[[], None] | None = None) -> None:
        voice = self._load()
        import numpy as np
        import sounddevice as sd
        chunks = list(voice.synthesize(text))
        pcm = b"".join(getattr(c, "audio_int16_bytes", b"") for c in chunks)
        if not pcm:
            return
        rate = getattr(chunks[0], "sample_rate", 22050) if chunks else 22050
        samples = np.frombuffer(pcm, dtype=np.int16)
        audio = samples.astype("float32") / 32768.0
        if on_level is None:
            sd.play(audio, rate)
            sd.wait()
            return
        from faris.voice.activity import level_from_rms, rms_of
        frame_len = max(1, int(rate * TTS_FRAME_MS / 1000.0))
        levels = [level_from_rms(rms_of(samples[i:i + frame_len]))
                  for i in range(0, len(samples), frame_len)]
        if on_start is not None:
            try:
                on_start()
            except Exception:  # noqa: BLE001
                log.debug("TTS start callback failed", exc_info=True)
        sd.play(audio, rate)
        try:
            play_levels(levels, TTS_FRAME_MS / 1000.0, on_level)
        finally:
            try:
                sd.wait()
            except Exception:  # noqa: BLE001
                pass

    async def speak(self, text: str, on_level: Callable[[float], None] | None = None,
                    on_start: Callable[[], None] | None = None) -> None:
        if text:
            await asyncio.to_thread(self._speak_sync, text, on_level, on_start)
