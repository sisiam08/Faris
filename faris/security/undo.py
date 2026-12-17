"""A small undo stack for reversible actions."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable


@dataclass
class UndoEntry:
    description: str
    inverse: Callable[[], str]


class UndoStack:
    def __init__(self, max_entries: int = 50):
        self._items: list[UndoEntry] = []
        self._max = max(1, int(max_entries))
        self._lock = threading.RLock()

    def push(self, description: str, inverse: Callable[[], str]) -> None:
        with self._lock:
            self._items.append(UndoEntry(str(description), inverse))
            if len(self._items) > self._max:
                self._items.pop(0)

    def can_undo(self) -> bool:
        with self._lock:
            return bool(self._items)

    def undo_last(self) -> str | None:
        with self._lock:
            if not self._items:
                return None
            entry = self._items.pop()
        try:
            return str(entry.inverse() or f"Undid: {entry.description}")
        except Exception as e:  # noqa: BLE001
            return f"Could not undo '{entry.description}': {e}"

    def list(self) -> list[str]:
        with self._lock:
            return [e.description for e in self._items]
