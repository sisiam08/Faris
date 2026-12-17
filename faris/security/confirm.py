"""Confirmation gate for irreversible actions.

The interface issues the token; the model only ever sees a request id and
text. Nothing runs until `approve(token)` is called by the UI (or the user
pressing a button). With no presenter bound (headless run) requests are
refused rather than silently allowed.

    gate = ConfirmationGate(presenter=ui_show_banner)
    token = gate.request("Delete 12 files", "Permanently delete ...", do_it)
    # ... user clicks -> gate.approve(token) -> runs do_it() and returns result
"""
from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Callable, Optional

TIMEOUT_SECONDS = 90.0


class ConfirmationUnavailable(RuntimeError):
    """No presenter is bound; the action must not be performed."""


class ConfirmationError(KeyError):
    """Unknown or expired token."""


@dataclass
class _Pending:
    token: str
    title: str
    detail: str
    action: Callable[[], str]
    created: float


class ConfirmationGate:
    def __init__(self, presenter: Optional[Callable[[str, str, str], None]] = None,
                 timeout_s: float = TIMEOUT_SECONDS,
                 clock: Callable[[], float] = time.monotonic):
        self._presenter = presenter
        self._timeout_s = timeout_s
        self._clock = clock
        self._pending: dict[str, _Pending] = {}
        self._lock = threading.RLock()

    def bind_presenter(self, presenter: Optional[Callable[[str, str, str], None]]) -> None:
        self._presenter = presenter

    def request(self, title: str, detail: str,
                action: Callable[[], str]) -> str:
        """Queue an action behind the gate. Returns the token to show the UI.

        Raises ConfirmationUnavailable when nothing can ask the user.
        """
        if self._presenter is None:
            raise ConfirmationUnavailable(
                "no interface is available to confirm this action; nothing was done")
        token = uuid.uuid4().hex[:12]
        item = _Pending(token, str(title)[:120], str(detail)[:400], action, self._clock())
        with self._lock:
            self._pending[token] = item
        self._presenter(item.title, item.detail, token)
        return token

    def _take(self, token: str) -> _Pending:
        with self._lock:
            item = self._pending.pop(token, None)
        if item is None:
            raise ConfirmationError(token)
        if self._clock() - item.created > self._timeout_s:
            raise ConfirmationError("expired")
        return item

    def approve(self, token: str) -> str:
        """Run the parked action (call off the Qt thread) and return its result."""
        item = self._take(token)
        return str(item.action() or "Done.")

    def deny(self, token: str) -> None:
        self._take(token)

    def pending(self) -> list[dict]:
        with self._lock:
            now = self._clock()
            for tok in [t for t, p in self._pending.items()
                        if now - p.created > self._timeout_s]:
                self._pending.pop(tok, None)
            return [{"token": p.token, "title": p.title, "detail": p.detail}
                    for p in self._pending.values()]
