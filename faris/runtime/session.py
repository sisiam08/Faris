"""A text conversation session backed by the SQLite store."""
from __future__ import annotations

import logging
from typing import Callable

from faris.ai.base import Message, ProviderError
from faris.ai.prompts import DEFAULT_SYSTEM_PROMPT
from faris.ai.router import Router
from faris.security.audit import AuditLog
from faris.store import FarisStore, new_id, now_iso

log = logging.getLogger("faris.session")


class ConversationSession:
    def __init__(self, router: Router, store: FarisStore, *,
                 system_prompt: str = DEFAULT_SYSTEM_PROMPT,
                 conversation_id: str | None = None,
                 history_limit: int = 40,
                 audit: AuditLog | None = None,
                 title: str = ""):
        self.router = router
        self.store = store
        self.system_prompt = system_prompt
        self.history_limit = max(1, int(history_limit))
        self.audit = audit or AuditLog(store)
        self.conversation_id = conversation_id or self._create(title)
        self._messages: list[Message] = []
        self._load_history()

    def _create(self, title: str) -> str:
        cid = new_id("c")
        now = now_iso()
        with self.store._lock:
            self.store.conn.execute(
                "INSERT INTO conversations(id, title, created_at, updated_at) VALUES (?,?,?,?)",
                (cid, title or "Conversation", now, now))
            self.store.conn.commit()
        return cid

    def _load_history(self) -> None:
        rows = self.store.conn.execute(
            "SELECT role, content FROM messages WHERE conversation_id=? ORDER BY id",
            (self.conversation_id,)).fetchall()
        self._messages = [Message(r["role"], r["content"]) for r in rows
                          if r["role"] in ("user", "assistant")]

    def _persist(self, role: str, content: str, provider: str = "", model: str = "") -> None:
        with self.store._lock:
            self.store.conn.execute(
                "INSERT INTO messages(conversation_id, role, content, provider, model, created_at)"
                " VALUES (?,?,?,?,?,?)",
                (self.conversation_id, role, content, provider, model, now_iso()))
            self.store.conn.execute(
                "UPDATE conversations SET updated_at=? WHERE id=?",
                (now_iso(), self.conversation_id))
            self.store.conn.commit()

    def history(self) -> list[Message]:
        return list(self._messages)

    async def send(self, text: str, *, on_delta: Callable[[str], None] | None = None) -> str:
        text = (text or "").strip()
        if not text:
            return ""
        self._messages.append(Message("user", text))
        self._persist("user", text)
        window = self._messages[-self.history_limit:]
        messages = [Message("system", self.system_prompt), *window]
        try:
            if on_delta is not None:
                parts: list[str] = []
                async for evt in self.router.stream(messages):
                    if evt.type == "delta" and evt.text:
                        parts.append(evt.text)
                        try:
                            on_delta(evt.text)
                        except Exception:  # noqa: BLE001
                            pass
                reply_text = "".join(parts)
                provider = self.router.providers[0].name if self.router.providers else ""
                model = getattr(self.router.providers[0], "model", "") if self.router.providers else ""
            else:
                reply = await self.router.chat(messages)
                reply_text = reply.text
                provider, model = reply.provider, reply.model
        except ProviderError as e:
            # drop the optimistic user message from memory; keep it persisted
            self._messages.pop()
            self.audit.record("chat.error", f"{e.kind}: {str(e)[:200]}",
                              meta={"provider": e.provider, "kind": e.kind})
            raise
        self._messages.append(Message("assistant", reply_text))
        self._persist("assistant", reply_text, provider, model)
        self.audit.record("chat.turn", text[:120],
                          meta={"provider": provider, "chars": len(reply_text)})
        return reply_text
