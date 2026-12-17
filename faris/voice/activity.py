"""Real audio-level signal path shared by microphone capture and TTS playback.

Levels always come from actual PCM samples (RMS mapped to a 0..1 scale). There
is no timer, no random generator and no simulated motion in this module: when
no audio blocks arrive, the level stays at zero. The microphone is only opened
while the user explicitly holds push-to-talk.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger("faris.voice.activity")

MIC = "mic"
TTS = "tts"
SOURCES = (MIC, TTS)

# RMS below -50 dBFS is treated as silence; -6 dBFS maps to full scale.
FLOOR_DB = -50.0
CEIL_DB = -6.0


def rms_of(samples) -> float:
    """Root-mean-square amplitude (0..1) of real PCM samples.

    Accepts signed/unsigned integer PCM (normalised by the dtype range) or
    already-normalised floats.
    """
    try:
        import numpy as np
    except Exception:  # noqa: BLE001
        return 0.0
    arr = np.asarray(samples)
    if arr.size == 0:
        return 0.0
    kind = arr.dtype.kind
    if kind == "i":
        scale = float(np.iinfo(arr.dtype).max) + 1.0
        data = arr.astype(np.float64) / scale
    elif kind == "u":
        scale = float(np.iinfo(arr.dtype).max) / 2.0 + 0.5
        midpoint = float(np.iinfo(arr.dtype).max) / 2.0
        data = (arr.astype(np.float64) - midpoint) / scale
    else:
        data = arr.astype(np.float64)
    if data.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(data))))
    return max(0.0, min(1.0, rms))


def level_from_rms(rms: float) -> float:
    """Map an RMS amplitude to a 0..1 visual level on a dBFS scale."""
    try:
        rms = float(rms)
    except Exception:  # noqa: BLE001
        return 0.0
    if rms <= 0.0:
        return 0.0
    import math
    db = 20.0 * math.log10(max(rms, 1e-9))
    return max(0.0, min(1.0, (db - FLOOR_DB) / (CEIL_DB - FLOOR_DB)))


def level_from_samples(samples) -> float:
    return level_from_rms(rms_of(samples))


class VoiceActivityBus:
    """Thread-safe bridge from audio workers to UI listeners.

    One source ("mic" or "tts") is active at a time. Levels from a source that
    is not active are ignored. Callbacks are invoked on the publishing thread.
    """

    def __init__(self, *, attack: float = 0.65, release: float = 0.25,
                 clock: Callable[[], float] | None = None):
        self._lock = threading.RLock()
        self._level = 0.0
        self._active_source = ""
        self._subs: list[Callable[[str, float], None]] = []
        self._attack = max(0.01, min(1.0, float(attack)))
        self._release = max(0.01, min(1.0, float(release)))
        self._clock = clock or time.monotonic
        self._last_t: float | None = None

    @property
    def level(self) -> float:
        with self._lock:
            return self._level

    @property
    def active_source(self) -> str:
        with self._lock:
            return self._active_source

    def subscribe(self, callback: Callable[[str, float], None]) -> Callable[[], None]:
        with self._lock:
            self._subs.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                try:
                    self._subs.remove(callback)
                except ValueError:
                    pass

        return unsubscribe

    def _emit(self, source: str, level: float) -> None:
        with self._lock:
            subs = list(self._subs)
        for cb in subs:
            try:
                cb(source, level)
            except Exception:  # noqa: BLE001
                log.debug("voice activity subscriber failed", exc_info=True)

    def set_source_active(self, source: str, active: bool) -> None:
        source = str(source)
        with self._lock:
            if active:
                if source not in SOURCES:
                    return
                changed = self._active_source != source or self._level != 0.0
                self._active_source = source
                self._level = 0.0
                self._last_t = self._clock()
            else:
                if self._active_source != source:
                    return
                self._active_source = ""
                self._level = 0.0
                self._last_t = None
                changed = True
        if changed:
            self._emit(source, 0.0)

    def publish_level(self, source: str, level: float, *,
                      now: float | None = None) -> float:
        try:
            target = max(0.0, min(1.0, float(level)))
        except Exception:  # noqa: BLE001
            target = 0.0
        with self._lock:
            if source != self._active_source:
                return self._level
            t = self._clock() if now is None else float(now)
            if self._last_t is None:
                dt = 0.033
            else:
                dt = max(0.0, min(0.5, t - self._last_t))
            self._last_t = t
            steps = max(0.0, dt / 0.033)
            base = self._attack if target > self._level else self._release
            alpha = 1.0 - (1.0 - base) ** steps
            self._level = max(0.0, min(1.0, self._level + (target - self._level) * alpha))
            out = self._level
        self._emit(source, out)
        return out


class MicrophoneSource:
    """Opens the default microphone only on explicit `start()` and publishes
    the RMS level of every real input block to a `VoiceActivityBus`."""

    def __init__(self, bus: VoiceActivityBus | None = None, *,
                 device=None, samplerate: int = 16000, block: int = 1024,
                 channels: int = 1, stream_factory=None):
        self._bus = bus
        self._device = device
        self._samplerate = int(samplerate)
        self._block = int(block)
        self._channels = int(channels)
        self._stream_factory = stream_factory
        self._stream = None
        self._active = False
        self._lock = threading.RLock()
        self.last_level = 0.0

    @staticmethod
    def available() -> bool:
        try:
            import numpy  # noqa: F401
            import sounddevice as sd
            devices = sd.query_devices()
            return any(int(d.get("max_input_channels", 0)) > 0 for d in devices)
        except Exception:  # noqa: BLE001
            return False

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    def _callback(self, indata, frames, time_info, status) -> None:
        try:
            import numpy as np
            arr = np.asarray(indata)
            level = level_from_samples(arr)
            self.last_level = level
            self._publish(level)
        except Exception:  # noqa: BLE001
            log.debug("microphone block failed", exc_info=True)

    def _publish(self, level: float) -> None:
        if self._bus is not None:
            self._bus.publish_level(MIC, level)

    def start(self) -> bool:
        with self._lock:
            if self._active:
                return True
            factory = self._stream_factory
            if factory is None:
                try:
                    import sounddevice as sd
                except Exception as exc:  # noqa: BLE001
                    log.warning("sounddevice unavailable: %s", exc)
                    return False

                def factory(**kwargs):
                    return sd.InputStream(
                        samplerate=kwargs["samplerate"], blocksize=kwargs["block"],
                        channels=kwargs["channels"], dtype="float32",
                        device=kwargs["device"], callback=kwargs["callback"])
            try:
                stream = factory(
                    samplerate=self._samplerate, block=self._block,
                    channels=self._channels, device=self._device,
                    callback=self._callback)
                stream.start()
            except Exception as exc:  # noqa: BLE001
                log.warning("could not open microphone: %s", exc)
                return False
            self._stream = stream
            self._active = True
            self.last_level = 0.0
        if self._bus is not None:
            self._bus.set_source_active(MIC, True)
        return True

    def stop(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
            was_active = self._active
            self._active = False
            self.last_level = 0.0
        if stream is not None:
            try:
                stream.stop()
            except Exception:  # noqa: BLE001
                pass
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        if was_active and self._bus is not None:
            self._bus.set_source_active(MIC, False)
