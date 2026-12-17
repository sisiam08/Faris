"""Push-to-talk global hotkey.

Windows: polls GetAsyncKeyState for a small chord (default Ctrl+F9) from one
lightweight thread; works while another app has focus. Other platforms report
supported() == False and the UI binds an in-window shortcut instead. The
thread never raises into the caller.
"""
from __future__ import annotations

import sys
import threading
import time
from typing import Callable

DEFAULT_CHORD = ("ctrl", "f9")

_VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "space": 0x20,
    "f8": 0x77, "f9": 0x78, "f10": 0x79, "capslock": 0x14, "insert": 0x2D,
}


def supported() -> bool:
    return sys.platform == "win32"


def _down(vk: int) -> bool:
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


class PushToTalk:
    def __init__(self, chord: tuple[str, ...] = DEFAULT_CHORD,
                 on_press: Callable[[], None] | None = None,
                 on_release: Callable[[], None] | None = None,
                 poll_hz: int = 30):
        self.chord = tuple(c.lower() for c in chord)
        self.on_press = on_press
        self.on_release = on_release
        self._interval = 1.0 / max(1, int(poll_hz))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._held = False

    def _pressed(self) -> bool:
        keys = [_VK.get(k) for k in self.chord]
        if any(k is None for k in keys):
            return False
        return all(_down(k) for k in keys)

    def _loop(self) -> None:
        try:
            while not self._stop.is_set():
                now = self._pressed()
                if now and not self._held:
                    self._held = True
                    self._fire(self.on_press)
                elif not now and self._held:
                    self._held = False
                    self._fire(self.on_release)
                time.sleep(self._interval)
        except Exception:
            pass

    @staticmethod
    def _fire(cb) -> None:
        if cb is None:
            return
        try:
            cb()
        except Exception:
            pass

    def start(self) -> bool:
        if not supported() or self._thread is not None:
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="faris-ptt")
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        t, self._thread = self._thread, None
        if t is not None:
            t.join(timeout=1.0)
