"""Optional local wake-word detection (openWakeWord). Off unless the user
enables it; the model is loaded lazily and detection is local."""
from __future__ import annotations

import importlib.util


class WakeWordUnavailable(RuntimeError):
    pass


def available() -> bool:
    return importlib.util.find_spec("openwakeword") is not None


class WakeWordDetector:
    def __init__(self, models: list[str] | None = None, threshold: float = 0.5):
        self.models = models or ["alexa"]
        self.threshold = float(threshold)
        self._model = None

    def _load(self):
        if self._model is None:
            if not available():
                raise WakeWordUnavailable(
                    "openWakeWord is not installed; wake-word detection is off")
            from openwakeword.model import Model
            self._model = Model(wakeword_models=self.models, inference_framework="onnx")
        return self._model

    def detect(self, frame_int16) -> bool:
        """`frame_int16` is a 16 kHz mono numpy int16 array (1280 samples)."""
        model = self._load()
        scores = model.predict(frame_int16)
        return any(float(v) >= self.threshold for v in scores.values())
