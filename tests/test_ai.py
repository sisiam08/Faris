"""AI layer tests: OpenAI-compatible provider, Gemini provider, Router."""
import asyncio
import json
import unittest

import httpx

from faris.ai.base import Message, ProviderError, StreamEvent
from faris.ai.gemini import GeminiProvider
from faris.ai.openai_compat import OpenAICompatProvider
from faris.ai.router import Router
from faris.security.egress import EgressPolicy


def run(coro):
    return asyncio.run(coro)


class FakeProvider:
    def __init__(self, name, script):
        self.name = name
        self.kind = "cloud"
        self.model = "m-" + name
        self._script = list(script)
        self.calls = 0

    async def chat(self, messages, *, tools=None, temperature=0.7, timeout_s=None):
        self.calls += 1
        step = self._script.pop(0)
        if isinstance(step, Exception):
            raise step
        from faris.ai.base import ModelReply
        return ModelReply(text=step, provider=self.name, model=self.model)

    async def stream(self, messages, *, tools=None, temperature=0.7, timeout_s=None):
        step = self._script.pop(0)
        if isinstance(step, Exception):
            raise step
        for ch in step:
            yield StreamEvent(type="delta", text=ch)
        from faris.ai.base import ModelReply
        yield StreamEvent(type="done", text=step, reply=ModelReply(text=step, provider=self.name))


def _err(kind, name="p"):
    return ProviderError(f"{name}: {kind}", kind=kind, provider=name)


class OpenAITests(unittest.TestCase):
    def test_chat_request_shape_and_tool_calls(self):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["auth"] = request.headers.get("authorization")
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "choices": [{"message": {"content": "hello",
                                         "tool_calls": [{"id": "1", "function": {
                                             "name": "open_url",
                                             "arguments": "{\"url\":\"x\"}"}}]}}],
                "usage": {"total_tokens": 5}})

        p = OpenAICompatProvider("local", "http://127.0.0.1:11434/v1", "llama3",
                                 transport=httpx.MockTransport(handler))
        r = run(p.chat([Message("system", "s"), Message("user", "hi")]))
        self.assertEqual(seen["url"], "http://127.0.0.1:11434/v1/chat/completions")
        self.assertIsNone(seen["auth"])
        self.assertEqual(seen["body"]["model"], "llama3")
        self.assertEqual(r.text, "hello")
        self.assertEqual(r.tool_calls[0]["name"], "open_url")

    def test_auth_error_is_fatal_kind(self):
        def handler(request):
            return httpx.Response(401, text="bad key")
        p = OpenAICompatProvider("cloud", "https://api.example.com/v1", "m",
                                 api_key="sk-x",
                                 transport=httpx.MockTransport(handler))
        with self.assertRaises(ProviderError) as cm:
            run(p.chat([Message("user", "hi")]))
        self.assertEqual(cm.exception.kind, "auth")

    def test_stream_collects_deltas(self):
        body = (b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
                b'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
                b'data: [DONE]\n\n')

        def handler(request):
            return httpx.Response(200, content=body,
                                  headers={"content-type": "text/event-stream"})
        p = OpenAICompatProvider("local", "http://127.0.0.1:11434/v1", "m",
                                 transport=httpx.MockTransport(handler))

        async def collect():
            return [e async for e in p.stream([Message("user", "hi")])]
        events = run(collect())
        self.assertEqual("".join(e.text for e in events if e.type == "delta"), "Hello")
        self.assertEqual(events[-1].type, "done")

    def test_egress_guard_blocks_unallowed_host(self):
        p = OpenAICompatProvider("cloud", "https://api.example.com/v1", "m",
                                 api_key="k")
        policy = EgressPolicy()
        p.policy = policy
        with self.assertRaises(ProviderError) as cm:
            run(p.chat([Message("user", "hi")]))
        self.assertEqual(cm.exception.kind, "config")


class GeminiTests(unittest.TestCase):
    def test_request_shape_and_key_header(self):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["key"] = request.headers.get("x-goog-api-key")
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={
                "candidates": [{"content": {"parts": [{"text": "hi there"}]}}],
                "usageMetadata": {"totalTokenCount": 7}})
        p = GeminiProvider("gemini", "gemini-2.5-flash", "AIza-test",
                           transport=httpx.MockTransport(handler))
        r = run(p.chat([Message("system", "be nice"), Message("user", "hello")]))
        self.assertEqual(seen["key"], "AIza-test")
        self.assertNotIn("key=", seen["url"])
        self.assertTrue(seen["url"].endswith("/models/gemini-2.5-flash:generateContent"))
        self.assertEqual(seen["body"]["systemInstruction"]["parts"][0]["text"], "be nice")
        self.assertEqual(seen["body"]["contents"][0]["role"], "user")
        self.assertEqual(r.text, "hi there")

    def test_invalid_key_400_is_auth(self):
        def handler(request):
            return httpx.Response(400, json={"error": {"message": "API key not valid"}})
        p = GeminiProvider("gemini", "m", "bad")
        p._transport = httpx.MockTransport(handler)
        with self.assertRaises(ProviderError) as cm:
            run(p.chat([Message("user", "hi")]))
        self.assertEqual(cm.exception.kind, "auth")

    def test_missing_key_fails_locally(self):
        p = GeminiProvider("gemini", "m", "")
        with self.assertRaises(ProviderError) as cm:
            run(p.chat([Message("user", "hi")]))
        self.assertEqual(cm.exception.kind, "config")

    def test_stream_sse(self):
        body = (b'data: {"candidates":[{"content":{"parts":[{"text":"A"}]}}]}\n\n'
                b'data: {"candidates":[{"content":{"parts":[{"text":"B"}]}}]}\n\n')
        p = GeminiProvider("gemini", "m", "k",
                           transport=httpx.MockTransport(
                               lambda r: httpx.Response(200, content=body)))

        async def collect():
            return [e async for e in p.stream([Message("user", "hi")])]
        events = run(collect())
        self.assertEqual("".join(e.text for e in events if e.type == "delta"), "AB")


class RouterTests(unittest.TestCase):
    def test_no_providers_is_local_config_error(self):
        r = Router([])
        with self.assertRaises(ProviderError) as cm:
            run(r.chat([Message("user", "hi")]))
        self.assertEqual(cm.exception.kind, "config")

    def test_fallback_and_retry(self):
        a = FakeProvider("a", [_err("network", "a"), _err("network", "a")])
        b = FakeProvider("b", ["from b"])
        r = Router([a, b], retries=1, retry_delay_s=0)
        reply = run(r.chat([Message("user", "hi")]))
        self.assertEqual(reply.text, "from b")
        self.assertEqual(a.calls, 2)

    def test_auth_error_does_not_fall_back(self):
        a = FakeProvider("a", [_err("auth", "a")])
        b = FakeProvider("b", ["never"])
        r = Router([a, b], retries=1, retry_delay_s=0)
        with self.assertRaises(ProviderError) as cm:
            run(r.chat([Message("user", "hi")]))
        self.assertEqual(cm.exception.kind, "auth")
        self.assertEqual(b.calls, 0)

    def test_stream_falls_back_only_before_first_delta(self):
        a = FakeProvider("a", [_err("network", "a")])
        b = FakeProvider("b", ["ok"])
        r = Router([a, b], retries=0)

        async def collect():
            return [e async for e in r.stream([Message("user", "hi")])]
        events = run(collect())
        self.assertEqual(events[-1].text, "ok")


if __name__ == "__main__":
    unittest.main()
