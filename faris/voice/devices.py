"""Audio device enumeration (sounddevice, lazy import)."""
from __future__ import annotations


def list_input_devices() -> list[dict]:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        try:
            default = sd.default.device[0]
        except Exception:
            default = None
        out = []
        for i, d in enumerate(devices):
            if d.get("max_input_channels", 0) > 0:
                out.append({"index": i, "name": d.get("name", f"device {i}"),
                            "channels": d.get("max_input_channels", 0),
                            "default": i == default})
        return out
    except Exception:
        return []


def list_output_devices() -> list[dict]:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        try:
            default = sd.default.device[1]
        except Exception:
            default = None
        out = []
        for i, d in enumerate(devices):
            if d.get("max_output_channels", 0) > 0:
                out.append({"index": i, "name": d.get("name", f"device {i}"),
                            "channels": d.get("max_output_channels", 0),
                            "default": i == default})
        return out
    except Exception:
        return []
