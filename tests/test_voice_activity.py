"""Phase 3.2 voice-activity tests: real PCM samples -> RMS -> activity bus ->
TTS WAV envelope. Production code contains no random or simulated level
generator; these tests feed deterministic real sample data through the same
functions the microphone callback and TTS player use."""
import asyncio
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from faris.voice import activity, tts


def _sine_pcm(seconds: float, rate: int = 16000, freq: float = 440.0,
              amp: float = 0.5) -> bytes:
    n = int(seconds * rate)
    out = bytearray()
    for i in range(n):
        v = amp * math.sin(2.0 * math.pi * freq * i / rate)
        out += struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767))
    return bytes(out)


def _write_wav(path: Path, pcm: bytes, rate: int = 16000, channels: int = 1) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm)


class _FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, dt: float) -> None:
        self.now += dt


class LevelConversionTests(unittest.TestCase):
    def test_rms_level_from_real_pcm_samples(self):
        import numpy as np
        zero = np.zeros(512, dtype=np.float32)
        quiet = np.frombuffer(_sine_pcm(0.05, amp=0.02), dtype="<i2")
        loud = np.frombuffer(_sine_pcm(0.05, amp=0.8), dtype="<i2")
        lv_zero = activity.level_from_rms(activity.rms_of(zero))
        lv_quiet = activity.level_from_rms(activity.rms_of(quiet))
        lv_loud = activity.level_from_rms(activity.rms_of(loud))
        self.assertEqual(lv_zero, 0.0)
        self.assertGreater(lv_loud, lv_quiet)
        self.assertGreater(lv_quiet, 0.0)
        self.assertLessEqual(lv_loud, 1.0)
        self.assertGreater(lv_loud, 0.7)

    def test_level_from_rms_is_clamped_and_handles_silence(self):
        self.assertEqual(activity.level_from_rms(0.0), 0.0)
        self.assertEqual(activity.level_from_rms(-1.0), 0.0)
        self.assertEqual(activity.level_from_rms(10.0), 1.0)
        self.assertEqual(activity.level_from_rms(1e-7), 0.0)
        self.assertGreater(activity.level_from_rms(0.5), 0.9)

    def test_rms_of_empty_input_is_zero(self):
        import numpy as np
        self.assertEqual(activity.rms_of(np.zeros(0, dtype=np.float32)), 0.0)
        self.assertEqual(activity.rms_of([]), 0.0)


class ActivityBusTests(unittest.TestCase):
    def test_levels_only_flow_from_the_active_source(self):
        clock = _FakeClock()
        bus = activity.VoiceActivityBus(clock=clock)
        seen = []
        unsubscribe = bus.subscribe(lambda src, lvl: seen.append((src, round(lvl, 3))))
        bus.publish_level(activity.MIC, 0.9)
        self.assertEqual(bus.level, 0.0)
        self.assertEqual(seen, [])
        bus.set_source_active(activity.MIC, True)
        self.assertEqual(bus.active_source, activity.MIC)
        self.assertEqual(seen[-1], (activity.MIC, 0.0))
        clock.advance(0.033)
        bus.publish_level(activity.MIC, 0.8)
        self.assertGreater(bus.level, 0.2)
        self.assertLess(bus.level, 0.8)
        clock.advance(0.033)
        bus.publish_level(activity.MIC, 0.8)
        self.assertGreater(bus.level, 0.5)
        # a level from a different source is ignored while mic is active
        clock.advance(0.033)
        before = bus.level
        bus.publish_level(activity.TTS, 1.0)
        self.assertAlmostEqual(bus.level, before, places=4)
        # deactivating emits zero and stops accepting levels
        bus.set_source_active(activity.MIC, False)
        self.assertEqual(bus.level, 0.0)
        self.assertEqual(bus.active_source, "")
        self.assertEqual(seen[-1], (activity.MIC, 0.0))
        count = len(seen)
        clock.advance(0.033)
        bus.publish_level(activity.MIC, 1.0)
        self.assertEqual(len(seen), count)
        unsubscribe()
        bus.set_source_active(activity.MIC, True)
        self.assertEqual(len(seen), count)

    def test_bus_has_no_background_timer_or_fake_motion(self):
        import threading
        clock = _FakeClock()
        bus = activity.VoiceActivityBus(clock=clock)
        bus.set_source_active(activity.TTS, True)
        clock.advance(5.0)
        self.assertEqual(bus.level, 0.0)
        threads = [t for t in threading.enumerate() if "faris" in t.name.lower()]
        self.assertEqual(threads, [])

    def test_subscriber_errors_do_not_break_publishing(self):
        bus = activity.VoiceActivityBus(clock=_FakeClock())
        got = []

        def bad(_src, _lvl):
            raise RuntimeError("boom")

        bus.subscribe(bad)
        bus.subscribe(lambda s, l: got.append((s, l)))
        bus.set_source_active(activity.MIC, True)
        self.assertEqual(got[-1][0], activity.MIC)


class _FakeStream:
    def __init__(self):
        self.callback = None
        self.started = False
        self.stopped = False
        self.closed = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def close(self):
        self.closed = True


class MicrophoneSourceTests(unittest.TestCase):
    def test_capture_callback_publishes_real_block_levels(self):
        import numpy as np
        clock = _FakeClock()
        bus = activity.VoiceActivityBus(clock=clock)
        seen = []
        bus.subscribe(lambda s, l: seen.append((s, l)))
        holder = {}

        def factory(**kwargs):
            stream = _FakeStream()
            stream.callback = kwargs["callback"]
            holder["stream"] = stream
            holder["kwargs"] = kwargs
            return stream

        src = activity.MicrophoneSource(bus=bus, stream_factory=factory)
        self.assertFalse(src.is_active)
        self.assertTrue(src.start())
        self.assertTrue(src.is_active)
        self.assertEqual(bus.active_source, activity.MIC)
        stream = holder["stream"]
        self.assertTrue(stream.started)
        self.assertEqual(holder["kwargs"]["channels"], 1)
        # feed actual sine blocks through the same callback sounddevice calls
        loud = np.frombuffer(_sine_pcm(0.3, amp=0.8), dtype="<i2").astype(np.float32) / 32768.0
        frames = len(loud) // 1024 * 1024
        for i in range(0, frames, 1024):
            clock.advance(0.033)
            stream.callback(loud[i:i + 1024].reshape(-1, 1), 1024, None, None)
        self.assertGreater(bus.level, 0.3)
        self.assertGreater(src.last_level, 0.5)
        # silence must bring the level down, not hold a fake value
        quiet = np.zeros((1024, 1), dtype=np.float32)
        for _ in range(30):
            clock.advance(0.033)
            stream.callback(quiet, 1024, None, None)
        self.assertLess(bus.level, 0.1)
        src.stop()
        self.assertFalse(src.is_active)
        self.assertTrue(stream.stopped)
        self.assertTrue(stream.closed)
        self.assertEqual(bus.active_source, "")
        self.assertEqual(bus.level, 0.0)
        self.assertEqual(seen[-1], (activity.MIC, 0.0))
        # stopping twice is safe
        src.stop()

    def test_failed_device_open_reports_failure_and_never_claims_listening(self):
        bus = activity.VoiceActivityBus(clock=_FakeClock())
        events = []
        bus.subscribe(lambda s, l: events.append((s, l)))

        def factory(**_kwargs):
            raise OSError("no microphone")

        src = activity.MicrophoneSource(bus=bus, stream_factory=factory)
        self.assertFalse(src.start())
        self.assertFalse(src.is_active)
        self.assertEqual(bus.active_source, "")
        self.assertEqual(events, [])
        src.stop()

    def test_start_while_active_is_idempotent_and_available_is_honest(self):
        bus = activity.VoiceActivityBus(clock=_FakeClock())
        calls = []

        def factory(**kwargs):
            calls.append(1)
            stream = _FakeStream()
            stream.callback = kwargs["callback"]
            return stream

        src = activity.MicrophoneSource(bus=bus, stream_factory=factory)
        self.assertTrue(src.start())
        self.assertTrue(src.start())
        self.assertEqual(len(calls), 1)
        src.stop()
        avail = activity.MicrophoneSource.available()
        self.assertIsInstance(avail, bool)


class TtsEnvelopeTests(unittest.TestCase):
    def test_wav_envelope_follows_real_samples(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tone.wav"
            pcm = (_sine_pcm(0.2, amp=0.0) + _sine_pcm(0.4, amp=0.4)
                   + _sine_pcm(0.2, amp=0.0))
            _write_wav(path, pcm)
            levels = tts.wav_envelope(path, frame_ms=40)
        self.assertGreaterEqual(len(levels), 18)
        self.assertTrue(all(0.0 <= lv <= 1.0 for lv in levels))
        self.assertLess(max(levels[:3]), 0.05)
        mid = levels[7:13]
        self.assertGreater(min(mid), 0.3)
        self.assertLess(max(levels[-3:]), 0.05)

    def test_wav_envelope_handles_stereo_and_missing_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "stereo.wav"
            mono = _sine_pcm(0.1, amp=0.5)
            inter = bytearray()
            for i in range(0, len(mono), 2):
                inter += mono[i:i + 2] * 2
            _write_wav(path, bytes(inter), channels=2)
            levels = tts.wav_envelope(path, frame_ms=40)
            self.assertTrue(levels)
            self.assertGreater(max(levels), 0.4)
        self.assertEqual(tts.wav_envelope(Path(d) / "missing.wav"), [])

    def test_play_levels_is_clock_paced_and_ends_at_zero(self):
        clock = _FakeClock()
        events = []

        def sleep(dt):
            clock.advance(dt)

        tts.play_levels([0.9, 0.0, 0.5], 0.04, lambda lv: events.append(lv),
                        clock=clock, sleep=sleep)
        self.assertEqual(events, [0.9, 0.0, 0.5, 0.0])
        self.assertGreaterEqual(clock.now, 0.079)

    def test_sapi_speaks_from_synthesized_wav_and_reports_real_levels(self):
        clock = _FakeClock()
        events = []

        class FakeTTS(tts.WindowsSapiTTS):
            def __init__(self):
                super().__init__(voice="", rate=0, player=lambda p: None,
                                 clock=clock, sleep=lambda dt: clock.advance(dt))
                self.synth_text = ""

            def _synth_to_wav(self, text, path):
                self.synth_text = text
                _write_wav(Path(path), _sine_pcm(0.3, amp=0.5))

        obj = FakeTTS()
        made = []
        obj._speak_sync("hello world",
                        on_start=lambda: made.append("start"),
                        on_level=lambda lv: (made.append("level"), events.append(lv)))
        self.assertEqual(obj.synth_text, "hello world")
        self.assertEqual(made[0], "start")
        self.assertGreater(len(events), 4)
        self.assertGreater(max(events), 0.5)
        self.assertEqual(events[-1], 0.0)
        self.assertIn("level", made[:3])

        # on_start is ordered before any level
        order = []
        obj._speak_sync("again", on_start=lambda: order.append("s"),
                        on_level=lambda lv: order.append("l"))
        self.assertEqual(order[0], "s")

    def test_sapi_without_level_callback_uses_direct_path(self):
        class FakeTTS(tts.WindowsSapiTTS):
            def __init__(self):
                super().__init__()
                self.direct = 0
                self.synth = 0

            def _speak_direct(self, text):
                self.direct += 1
                self.direct_text = text

            def _synth_to_wav(self, text, path):
                self.synth += 1

        obj = FakeTTS()
        obj._speak_sync("no levels please")
        self.assertEqual(obj.direct, 1)
        self.assertEqual(obj.synth, 0)
        self.assertEqual(obj.direct_text, "no levels please")

    def test_async_speak_forwards_level_callbacks(self):
        clock = _FakeClock()
        events = []

        class FakeTTS(tts.WindowsSapiTTS):
            def __init__(self):
                super().__init__(player=lambda p: None, clock=clock,
                                 sleep=lambda dt: clock.advance(dt))

            def _synth_to_wav(self, text, path):
                _write_wav(Path(path), _sine_pcm(0.15, amp=0.4))

        obj = FakeTTS()
        asyncio.run(obj.speak("async text", on_level=events.append,
                              on_start=lambda: events.append("started")))
        self.assertEqual(events[0], "started")
        self.assertEqual(events[-1], 0.0)
        self.assertGreater(max(v for v in events[1:-1] if isinstance(v, float)), 0.3)

    def test_sapi_reports_failure_when_script_fails(self):
        proc = struct = None  # noqa: F841
        from unittest import mock
        with mock.patch.object(tts.subprocess, "run") as run:
            run.return_value = type("P", (), {"returncode": 1, "stderr": b"boom"})()
            obj = tts.WindowsSapiTTS()
            with self.assertRaises(tts.TTSUnavailable):
                obj._speak_direct("hello")


if __name__ == "__main__":
    unittest.main()
