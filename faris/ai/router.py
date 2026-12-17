"""Provider router: the user's configured providers in order, with explicit
fallback and retry. No provider is enabled or contacted unless the user
configured it; an empty configuration fails locally without any network I/O.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from faris.ai.base import (FATAL_KINDS, RETRYABLE_KINDS, Message, ModelReply,
                           Provider, ProviderError, StreamEvent, ToolSpec)
from faris.security.egress import EgressPolicy


class Router:
    def __init__(self, providers: list[Provider], *,
                 policy: EgressPolicy | None = None, retries: int = 1,
                 retry_delay_s: float = 0.3):
        self.providers = list(providers)
        self.policy = policy
        self.retries = max(0, int(retries))
        self.retry_delay_s = retry_delay_s

    # ── construction from user settings ─────────────────────────────────────
    @classmethod
    def from_settings(cls, settings, *, policy: EgressPolicy | None = None,
                      transport=None, retries: int = 1) -> "Router":
        from faris.config import ProviderSettings  # noqa: F401
        from faris.ai.gemini import GeminiProvider
        from faris.ai.openai_compat import OpenAICompatProvider

        policy = policy or EgressPolicy()
        providers: list[Provider] = []
        for pr in settings.configured_providers():
            if pr.kind == "gemini":
                providers.append(GeminiProvider(
                    name=pr.id, model=pr.model, api_key=pr.api_key(),
                    timeout_s=pr.timeout_s, transport=transport, policy=policy))
            elif pr.kind == "openai":
                providers.append(OpenAICompatProvider(
                    name=pr.id, base_url=pr.base_url, model=pr.model,
                    api_key=pr.api_key(), timeout_s=pr.timeout_s,
                    transport=transport, policy=policy))
        return cls(providers, policy=policy, retries=retries)

    @property
    def configured(self) -> bool:
        return bool(self.providers)

    def describe(self) -> list[dict]:
        return [{"name": p.name, "kind": p.kind,
                 "model": getattr(p, "model", "")} for p in self.providers]

    # ── calls ────────────────────────────────────────────────────────────────
    async def chat(self, messages: list[Message], *,
                   tools: list[ToolSpec] | None = None,
                   temperature: float = 0.7,
                   timeout_s: float | None = None) -> ModelReply:
        if not self.providers:
            raise ProviderError(
                "No AI provider is configured. Add one in Settings; nothing was sent.",
                kind="config")
        errors: list[ProviderError] = []
        for provider in self.providers:
            attempts = 1 + self.retries
            for attempt in range(attempts):
                try:
                    return await provider.chat(messages, tools=tools,
                                               temperature=temperature,
                                               timeout_s=timeout_s)
                except ProviderError as e:
                    errors.append(e)
                    if e.kind in FATAL_KINDS:
                        raise
                    if e.kind in RETRYABLE_KINDS and attempt + 1 < attempts:
                        if self.retry_delay_s:
                            await asyncio.sleep(self.retry_delay_s)
                        continue
                    break
        last = errors[-1]
        raise ProviderError(
            f"All configured providers failed; last: {last}", kind=last.kind,
            provider=last.provider, status=last.status)

    async def stream(self, messages: list[Message], *,
                     tools: list[ToolSpec] | None = None,
                     temperature: float = 0.7,
                     timeout_s: float | None = None) -> AsyncIterator[StreamEvent]:
        """Stream from the first provider that produces output. Fallback to
        the next provider only if one fails before emitting any delta."""
        if not self.providers:
            raise ProviderError(
                "No AI provider is configured. Add one in Settings; nothing was sent.",
                kind="config")
        errors: list[ProviderError] = []
        for provider in self.providers:
            emitted = False
            try:
                async for evt in provider.stream(messages, tools=tools,
                                                 temperature=temperature,
                                                 timeout_s=timeout_s):
                    if evt.type == "delta" and evt.text:
                        emitted = True
                    yield evt
                return
            except ProviderError as e:
                errors.append(e)
                if emitted or e.kind in FATAL_KINDS:
                    raise
                continue
        last = errors[-1]
        raise ProviderError(
            f"All configured providers failed; last: {last}", kind=last.kind,
            provider=last.provider, status=last.status)
