"""Speech-to-text. Local by default (faster-whisper); nothing leaves the
machine. Optional cloud STT is a separate provider the user must configure.
"""
from __future__ import annotations

import asyncio
import importlib.util
from typing import Protocol, runtime_checkable


class STTUnavailable(RuntimeError):
    pass


@runtime_checkable
class STT(Protocol):
    async def transcribe(self, audio: bytes, sample_rate: int = 16000,
                         language: str | None = None) -> str:
        ...


def faster_whisper_available() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


class FasterWhisperSTT:
    """Local Whisper on the CPU. The model is loaded lazily on first use and
    may be downloaded from HuggingFace by faster-whisper at that point (an
    explicit user action when enabling local STT)."""

    kind = "local"

    def __init__(self, model_size: str = "base", device: str = "cpu",
                 compute_type: str = "int8"):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None

    def _load(self):
        if self._model is None:
            if not faster_whisper_available():
                raise STTUnavailable(
                    "faster-whisper is not installed; install it to use local speech recognition")
            from faster_whisper import WhisperModel
            self._model = WhisperModel(self.model_size, device=self.device,
                                       compute_type=self.compute_type)
        return self._model

    def _transcribe_sync(self, audio: bytes, sample_rate: int,
                         language: str | None) -> str:
        import numpy as np
        model = self._load()
        pcm = np.frombuffer(audio, dtype=np.int16).astype("float32") / 32768.0
        segments, _info = model.transcribe(pcm, language=language, vad_filter=True)
        return " ".join(s.text.strip() for s in segments if s.text.strip())

    async def transcribe(self, audio: bytes, sample_rate: int = 16000,
                         language: str | None = None) -> str:
        if not audio:
            return ""
        return await asyncio.to_thread(self._transcribe_sync, audio, sample_rate, language)
