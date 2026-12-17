"""OpenAI-compatible chat client (Ollama, LM Studio, llama.cpp, vLLM, and
hosted compatible APIs). httpx only; streaming via SSE; no SDK lock-in.
"""
from __future__ import annotations

import json
from typing import AsyncIterator, Iterable

import httpx

from faris.ai.base import Message, ModelReply, ProviderError, StreamEvent, ToolSpec
from faris.ai.errors import raise_for_status
from faris.security.egress import EgressPolicy


def _is_loopback_url(url: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")


def _normalise(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    return url


def _to_openai_messages(messages: Iterable[Message]) -> list[dict]:
    out = []
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id or "",
                        "content": m.content})
        elif m.role == "assistant" and m.tool_calls:
            out.append({"role": "assistant", "content": m.content or None,
                        "tool_calls": [
                            {"id": tc.get("id", ""), "type": "function",
                             "function": {"name": tc.get("name", ""),
                                          "arguments": tc.get("arguments", "{}")}}
                            for tc in m.tool_calls]})
        else:
            out.append({"role": m.role, "content": m.content})
    return out


def _to_openai_tools(tools: list[ToolSpec] | None) -> list[dict] | None:
    if not tools:
        return None
    return [{"type": "function",
             "function": {"name": t.name, "description": t.description,
                          "parameters": t.parameters or {"type": "object",
                                                          "properties": {}}}}
            for t in tools]


def _normalise_tool_calls(raw) -> list[dict]:
    out = []
    for tc in raw or []:
        fn = tc.get("function") or {}
        out.append({"id": tc.get("id", ""), "name": fn.get("name", ""),
                    "arguments": fn.get("arguments", "")})
    return out


class OpenAICompatProvider:
    def __init__(self, name: str, base_url: str, model: str, *,
                 api_key: str = "", timeout_s: float = 60.0,
                 transport: httpx.AsyncBaseTransport | None = None,
                 policy: EgressPolicy | None = None):
        self.name = name
        self.base_url = _normalise(base_url)
        self.model = model
        self.api_key = api_key or ""
        self.timeout_s = float(timeout_s)
        self.kind = "local" if _is_loopback_url(self.base_url) else "cloud"
        self._transport = transport
        self.policy = policy
        if policy is not None and self.base_url:
            policy.allow_provider(self.base_url)

    def _endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return h

    def _client(self, timeout_s: float | None) -> httpx.AsyncClient:
        t = float(timeout_s or self.timeout_s)
        return httpx.AsyncClient(
            timeout=httpx.Timeout(t, connect=min(10.0, t)),
            transport=self._transport,
            trust_env=not _is_loopback_url(self.base_url),
        )

    def _guard(self) -> str:
        url = self._endpoint()
        if not self.base_url:
            raise ProviderError(f"{self.name}: base_url is not configured",
                                kind="config", provider=self.name)
        if self.policy is not None:
            try:
                self.policy.assert_allowed(url, "provider_api")
            except Exception as e:
                raise ProviderError(str(e), kind="config", provider=self.name) from None
        return url

    async def chat(self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
                   temperature: float = 0.7, timeout_s: float | None = None) -> ModelReply:
        url = self._guard()
        payload: dict = {"model": self.model, "messages": _to_openai_messages(messages),
                         "temperature": temperature, "stream": False}
        tool_defs = _to_openai_tools(tools)
        if tool_defs:
            payload["tools"] = tool_defs
        try:
            async with self._client(timeout_s) as client:
                r = await client.post(url, headers=self._headers(), json=payload)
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
            msg = data["choices"][0]["message"]
            return ModelReply(text=msg.get("content") or "",
                              tool_calls=_normalise_tool_calls(msg.get("tool_calls")),
                              provider=self.name, model=self.model,
                              usage=data.get("usage") or {})
        except ProviderError:
            raise
        except Exception as e:
            raise ProviderError(f"{self.name}: unexpected response shape ({e})",
                                kind="bad_request", provider=self.name) from e

    async def stream(self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
                     temperature: float = 0.7,
                     timeout_s: float | None = None) -> AsyncIterator[StreamEvent]:
        url = self._guard()
        payload: dict = {"model": self.model, "messages": _to_openai_messages(messages),
                         "temperature": temperature, "stream": True}
        tool_defs = _to_openai_tools(tools)
        if tool_defs:
            payload["tools"] = tool_defs
        text_parts: list[str] = []
        tool_calls: dict[int, dict] = {}
        try:
            async with self._client(timeout_s) as client:
                async with client.stream("POST", url, headers=self._headers(),
                                         json=payload) as r:
                    if r.status_code >= 400:
                        body = (await r.aread()).decode("utf-8", "replace")
                        raise_for_status(self.name, r.status_code, body)
                    async for line in r.aiter_lines():
                        line = line.strip()
                        if not line or not line.startswith("data:"):
                            continue
                        chunk = line[5:].strip()
                        if chunk == "[DONE]":
                            break
                        try:
                            evt = json.loads(chunk)
                        except json.JSONDecodeError:
                            continue
                        choices = evt.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        piece = delta.get("content")
                        if piece:
                            text_parts.append(piece)
                            yield StreamEvent(type="delta", text=piece)
                        for tc in delta.get("tool_calls") or []:
                            idx = int(tc.get("index", 0))
                            slot = tool_calls.setdefault(
                                idx, {"id": "", "name": "", "arguments": ""})
                            if tc.get("id"):
                                slot["id"] = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot["name"] += fn["name"]
                            if fn.get("arguments"):
                                slot["arguments"] += fn["arguments"]
        except ProviderError:
            raise
        except httpx.TimeoutException as e:
            raise ProviderError(f"{self.name}: timed out", kind="timeout",
                                provider=self.name) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: {type(e).__name__}", kind="network",
                                provider=self.name) from e
        reply = ModelReply(text="".join(text_parts),
                           tool_calls=[tool_calls[k] for k in sorted(tool_calls)],
                           provider=self.name, model=self.model)
        yield StreamEvent(type="done", text=reply.text,
                          tool_calls=reply.tool_calls, reply=reply)
