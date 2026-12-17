"""Thread-safe pub/sub event bus used to move runtime events to the UI."""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Callable


class EventBus:
    def __init__(self):
        self._subs: dict[str, list[Callable[[dict], None]]] = defaultdict(list)
        self._lock = threading.RLock()

    def subscribe(self, topic: str, callback: Callable[[dict], None]) -> Callable[[], None]:
        with self._lock:
            self._subs[topic].append(callback)

        def unsubscribe() -> None:
            with self._lock:
                try:
                    self._subs[topic].remove(callback)
                except ValueError:
                    pass
        return unsubscribe

    def publish(self, topic: str, data: dict | None = None) -> None:
        with self._lock:
            callbacks = list(self._subs.get(topic, ())) + list(self._subs.get("*", ()))
        for cb in callbacks:
            try:
                cb(dict(data or {}))
            except Exception:  # noqa: BLE001 - a listener must not break the runtime
                pass
