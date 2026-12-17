"""Gemini REST client (httpx). The user's own API key is sent in the
`x-goog-api-key` header, never in the URL, and the endpoint is gated by the
egress policy.
"""
from __future__ import annotations

import json
from typing import AsyncIterator

import httpx

from faris.ai.base import Message, ModelReply, ProviderError, StreamEvent, ToolSpec
from faris.ai.errors import raise_for_status
from faris.security.egress import EgressPolicy

DEFAULT_BASE = "https://generativelanguage.googleapis.com/v1beta"


def _parts_to_text(content) -> str:
    if isinstance(content, str):
        return content
    return str(content or "")


class GeminiProvider:
    def __init__(self, name: str = "gemini", model: str = "gemini-2.5-flash",
                 api_key: str = "", *, base_url: str = DEFAULT_BASE,
                 timeout_s: float = 60.0,
                 transport: httpx.AsyncBaseTransport | None = None,
                 policy: EgressPolicy | None = None):
        self.name = name
        self.kind = "cloud"
        self.model = model
        self.api_key = api_key or ""
        self.base_url = (base_url or DEFAULT_BASE).rstrip("/")
        self.timeout_s = float(timeout_s)
        self._transport = transport
        self.policy = policy
        if policy is not None:
            policy.allow_provider(self.base_url)

    def _endpoint(self, stream: bool) -> str:
        suffix = f"/models/{self.model}:" + (
            "streamGenerateContent?alt=sse" if stream else "generateContent")
        return self.base_url + suffix

    def _headers(self) -> dict:
        return {"Content-Type": "application/json", "x-goog-api-key": self.api_key}

    def _client(self, timeout_s: float | None) -> httpx.AsyncClient:
        t = float(timeout_s or self.timeout_s)
        return httpx.AsyncClient(timeout=httpx.Timeout(t, connect=min(10.0, t)),
                                 transport=self._transport)

    def _body(self, messages: list[Message], temperature: float,
              tools: list[ToolSpec] | None) -> dict:
        system_texts: list[str] = []
        contents: list[dict] = []
        for m in messages:
            if m.role == "system":
                system_texts.append(m.content)
            elif m.role == "assistant":
                contents.append({"role": "model", "parts": [{"text": m.content}]})
            elif m.role == "tool":
                contents.append({"role": "user",
                                 "parts": [{"text": f"[tool result] {m.content}"}]})
            else:
                contents.append({"role": "user", "parts": [{"text": m.content}]})
        body: dict = {"contents": contents,
                      "generationConfig": {"temperature": temperature}}
        if system_texts:
            body["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_texts)}]}
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t.name, "description": t.description,
                 "parameters": t.parameters or {"type": "object", "properties": {}}}
                for t in tools]}]
        return body

    def _guard(self, stream: bool) -> str:
        url = self._endpoint(stream)
        if not self.api_key:
            raise ProviderError(f"{self.name}: API key is not configured",
                                kind="config", provider=self.name)
        if self.policy is not None:
            try:
                self.policy.assert_allowed(url, "provider_api")
            except Exception as e:
                raise ProviderError(str(e), kind="config", provider=self.name) from None
        return url

    @staticmethod
    def _extract_text(data: dict) -> str:
        try:
            cand = (data.get("candidates") or [])[0]
            parts = (cand.get("content") or {}).get("parts") or []
            return "".join(_parts_to_text(p.get("text", "")) for p in parts)
        except Exception:
            return ""

    async def chat(self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
                   temperature: float = 0.7, timeout_s: float | None = None) -> ModelReply:
        url = self._guard(False)
        try:
            async with self._client(timeout_s) as client:
                r = await client.post(url, headers=self._headers(),
                                      json=self._body(messages, temperature, tools))
        except httpx.TimeoutException as e:
            raise ProviderError(f"{self.name}: timed out", kind="timeout",
                                provider=self.name) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {type(e).__name__}", kind="network",
                                provider=self.name) from e
        if r.status_code >= 400:
            raise_for_status(self.name, r.status_code, r.text)
        try:
            data = r.json()
        except Exception as e:
            raise ProviderError(f"{self.name}: invalid JSON ({e})",
                                kind="bad_request", provider=self.name) from e
        return ModelReply(text=self._extract_text(data), provider=self.name,
                          model=self.model, usage=data.get("usageMetadata") or {})

    async def stream(self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
                     temperature: float = 0.7,
                     timeout_s: float | None = None) -> AsyncIterator[StreamEvent]:
        url = self._guard(True)
        parts: list[str] = []
        try:
            async with self._client(timeout_s) as client:
                async with client.stream("POST", url, headers=self._headers(),
                                         json=self._body(messages, temperature, tools)) as r:
                    if r.status_code >= 400:
                        body = (await r.aread()).decode("utf-8", "replace")
                        raise_for_status(self.name, r.status_code, body)
                    async for line in r.aiter_lines():
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if not chunk or chunk == "[DONE]":
                            continue
                        try:
                            data = json.loads(chunk)
                        except json.JSONDecodeError:
                            continue
                        piece = self._extract_text(data)
                        if piece:
                            parts.append(piece)
                            yield StreamEvent(type="delta", text=piece)
        except ProviderError:
            raise
        except httpx.TimeoutException as e:
            raise ProviderError(f"{self.name}: timed out", kind="timeout",
                                provider=self.name) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {type(e).__name__}", kind="network",
                                provider=self.name) from e
        reply = ModelReply(text="".join(parts), provider=self.name, model=self.model)
        yield StreamEvent(type="done", text=reply.text, reply=reply)
