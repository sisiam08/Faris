"""Config, runtime session, event bus, voice pipeline tests."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from faris.ai.base import ModelReply, ProviderError
from faris.store import FarisStore


def run(coro):
    return asyncio.run(coro)


class FakeRouter:
    def __init__(self, reply="hello back", fail=None):
        self.reply = reply
        self.fail = fail
        self.calls = []

    @property
    def providers(self):
        from types import SimpleNamespace
        return [SimpleNamespace(name="fake", model="fake-1")]

    async def chat(self, messages, **kw):
        self.calls.append(list(messages))
        if self.fail:
            raise self.fail
        return ModelReply(text=self.reply, provider="fake", model="fake-1")

    async def stream(self, messages, **kw):
        from faris.ai.base import StreamEvent
        self.calls.append(list(messages))
        for ch in self.reply:
            yield StreamEvent(type="delta", text=ch)
        yield StreamEvent(type="done", text=self.reply,
                          reply=ModelReply(text=self.reply, provider="fake"))


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self._old = os.environ.get("FARIS_DATA_DIR")
        os.environ["FARIS_DATA_DIR"] = self.dir.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("FARIS_DATA_DIR", None)
        else:
            os.environ["FARIS_DATA_DIR"] = self._old
        self.dir.cleanup()

    def test_no_default_providers_and_encrypted_key(self):
        from faris.config import ProviderSettings, Settings
        s = Settings.load()
        self.assertEqual(s.providers, [])
        self.assertEqual(s.configured_providers(), [])
        p = ProviderSettings(id="p1", kind="gemini", model="m", enabled=True)
        p.set_api_key("AIza-secret")
        s.upsert_provider(p)
        s.save()
        raw = Path(self.dir.name, "settings.json").read_text(encoding="utf-8")
        self.assertNotIn("AIza-secret", raw)
        s2 = Settings.load()
        self.assertEqual(s2.provider("p1").api_key(), "AIza-secret")
        self.assertEqual([x.id for x in s2.configured_providers()], ["p1"])

    def test_provider_without_key_not_configured(self):
        from faris.config import ProviderSettings, Settings
        s = Settings()
        s.upsert_provider(ProviderSettings(id="g", kind="gemini", model="m", enabled=True))
        self.assertEqual(s.configured_providers(), [])
        s.upsert_provider(ProviderSettings(id="l", kind="openai", model="m",
                                           base_url="http://127.0.0.1:11434/v1",
                                           enabled=True, local=True))
        self.assertEqual([x.id for x in s.configured_providers()], ["l"])


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = FarisStore(Path(self.dir.name) / "t.db")

    def tearDown(self):
        self.store.close()
        self.dir.cleanup()

    def test_send_persists_and_reloads(self):
        from faris.runtime.session import ConversationSession
        sess = ConversationSession(FakeRouter(), self.store)
        out = sess.send("hi")
        self.assertEqual(run(out) if asyncio.iscoroutine(out) else out, "hello back")
        self.assertEqual(len(sess.history()), 2)
        again = ConversationSession(FakeRouter(), self.store,
                                    conversation_id=sess.conversation_id)
        self.assertEqual([m.role for m in again.history()], ["user", "assistant"])
        kinds = [r["kind"] for r in self.store.audit_recent(10)]
        self.assertIn("chat.turn", kinds)

    def test_stream_calls_on_delta(self):
        from faris.runtime.session import ConversationSession
        sess = ConversationSession(FakeRouter(), self.store)
        chunks = []
        text = run(sess.send("hi", on_delta=chunks.append))
        self.assertEqual(text, "hello back")
        self.assertEqual("".join(chunks), "hello back")

    def test_failed_turn_restores_memory_and_audits(self):
        from faris.runtime.session import ConversationSession
        r = FakeRouter(fail=ProviderError("boom", kind="network", provider="fake"))
        sess = ConversationSession(r, self.store)
        with self.assertRaises(ProviderError):
            run(sess.send("hi"))
        self.assertEqual(sess.history(), [])
        kinds = [x["kind"] for x in self.store.audit_recent(10)]
        self.assertIn("chat.error", kinds)


class EventBusTests(unittest.TestCase):
    def test_subscribe_publish_unsubscribe(self):
        from faris.runtime.events import EventBus
        bus = EventBus()
        got = []
        unsub = bus.subscribe("chat", got.append)
        bus.publish("chat", {"x": 1})
        bus.publish("other", {"x": 2})
        unsub()
        bus.publish("chat", {"x": 3})
        self.assertEqual(got, [{"x": 1}])


class VoiceTests(unittest.TestCase):
    def test_pipeline_audio_to_reply_with_tts(self):
        from faris.voice.pipeline import VoicePipeline
        from faris.voice.tts import NullTTS

        class FakeSTT:
            async def transcribe(self, audio, sample_rate=16000, language=None):
                return "what time is it"

        tts = NullTTS()
        events = []
        pipe = VoicePipeline(FakeSTT(), FakeRouter("noon"), tts,
                             on_event=lambda n, d: events.append(n))
        res = run(pipe.handle_audio(b"\x00\x01"))
        self.assertEqual(res.transcript, "what time is it")
        self.assertEqual(res.reply, "noon")
        self.assertEqual(tts.spoken, ["noon"])
        self.assertEqual(events, ["user", "assistant"])
        self.assertEqual(len(pipe.history), 2)

    def test_empty_audio_is_noop(self):
        from faris.voice.pipeline import VoicePipeline

        class EmptySTT:
            async def transcribe(self, audio, sample_rate=16000, language=None):
                return "  "
        r = FakeRouter()
        res = run(VoicePipeline(EmptySTT(), r).handle_audio(b""))
        self.assertEqual(res.reply, "")
        self.assertEqual(r.calls, [])

    def test_ptt_unknown_key_never_presses(self):
        from faris.voice.ptt import PushToTalk, supported
        ptt = PushToTalk(chord=("ctrl", "not-a-key"))
        self.assertFalse(ptt._pressed())
        started = ptt.start()
        self.assertEqual(started, supported())
        ptt.stop()
        self.assertIsNone(ptt._thread)


if __name__ == "__main__":
    unittest.main()
