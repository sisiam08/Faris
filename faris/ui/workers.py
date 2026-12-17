"""Background worker that runs one conversation turn on a worker thread so
the Qt main thread never blocks on network or SQLite. All results return to
the UI as signals (queued across threads by Qt)."""
from __future__ import annotations

import asyncio
import logging
import threading

from PySide6.QtCore import QObject, Signal

from faris.ai.base import ProviderError
from faris.ai.prompts import DEFAULT_SYSTEM_PROMPT

log = logging.getLogger("faris.ui.workers")


class ChatTurnWorker(QObject):
    delta = Signal(str)
    finished = Signal(str, str)      # reply text, provider name
    failed = Signal(str, str)        # error kind, safe message
    done = Signal()                  # always emitted last

    def __init__(self, router, store_path, conversation_id: str, text: str, *,
                 system_prompt: str = DEFAULT_SYSTEM_PROMPT,
                 history_limit: int = 40, parent: QObject | None = None):
        super().__init__(parent)
        self._router = router
        self._store_path = store_path
        self._conversation_id = conversation_id
        self._text = text
        self._system_prompt = system_prompt
        self._history_limit = history_limit
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._provider_name = ""
        if getattr(router, "providers", None):
            self._provider_name = getattr(router.providers[0], "name", "")

    # ── lifecycle ────────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="faris-chat",
                                        daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()

    def wait(self, timeout: float | None = None) -> bool:
        t = self._thread
        if t is None:
            return True
        t.join(timeout)
        return not t.is_alive()

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    # ── work (worker thread) ─────────────────────────────────────────────────
    def _on_delta(self, chunk: str) -> None:
        if self._cancel.is_set():
            return
        self.delta.emit(chunk)

    def _run(self) -> None:
        store = None
        try:
            from faris.runtime.session import ConversationSession
            from faris.store import FarisStore

            store = FarisStore(self._store_path)
            session = ConversationSession(
                self._router, store, system_prompt=self._system_prompt,
                conversation_id=self._conversation_id,
                history_limit=self._history_limit)
            reply = asyncio.run(session.send(self._text, on_delta=self._on_delta))
            if not self._cancel.is_set():
                self.finished.emit(reply or "", self._provider_name)
        except ProviderError as e:
            if not self._cancel.is_set():
                self.failed.emit(e.kind or "error", str(e))
        except Exception as e:  # noqa: BLE001 - must never kill the worker thread
            log.exception("chat worker failed")
            if not self._cancel.is_set():
                msg = str(e).replace("\n", " ")[:300]
                self.failed.emit("internal", f"{type(e).__name__}: {msg}")
        finally:
            if store is not None:
                try:
                    store.close()
                except Exception:  # noqa: BLE001
                    pass
            self.done.emit()
