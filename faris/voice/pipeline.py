"""Voice pipeline: audio → STT → router → TTS. Keeps no hidden state; the
caller owns conversation history (see faris.runtime.session)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Awaitable, Callable

from faris.ai.base import Message
from faris.ai.prompts import DEFAULT_SYSTEM_PROMPT

log = logging.getLogger("faris.voice")


@dataclass
class TurnResult:
    transcript: str = ""
    reply: str = ""
    provider: str = ""


class VoicePipeline:
    def __init__(self, stt, router, tts=None, *,
                 system_prompt: str = DEFAULT_SYSTEM_PROMPT,
                 history: list[Message] | None = None,
                 on_event: Callable[[str, dict], None] | None = None):
        self.stt = stt
        self.router = router
        self.tts = tts
        self.system_prompt = system_prompt
        self.history = history if history is not None else []
        self.on_event = on_event

    def _emit(self, name: str, data: dict) -> None:
        if self.on_event:
            try:
                self.on_event(name, data)
            except Exception:  # noqa: BLE001
                pass

    async def handle_audio(self, audio: bytes, sample_rate: int = 16000,
                           language: str | None = None) -> TurnResult:
        transcript = (await self.stt.transcribe(audio, sample_rate, language) or "").strip()
        if not transcript:
            return TurnResult()
        return await self.handle_text(transcript)

    async def handle_text(self, text: str) -> TurnResult:
        text = (text or "").strip()
        if not text:
            return TurnResult()
        self._emit("user", {"text": text})
        messages = [Message("system", self.system_prompt), *self.history,
                    Message("user", text)]
        reply = await self.router.chat(messages)
        self.history.append(Message("user", text))
        self.history.append(Message("assistant", reply.text))
        self._emit("assistant", {"text": reply.text, "provider": reply.provider})
        if self.tts is not None and reply.text:
            await self.tts.speak(reply.text)
        return TurnResult(transcript=text, reply=reply.text, provider=reply.provider)
