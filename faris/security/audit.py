"""Audit log facade over the SQLite store."""
from __future__ import annotations

from faris.store import FarisStore


class AuditLog:
    def __init__(self, store: FarisStore):
        self.store = store

    def record(self, kind: str, detail: str = "", *, actor: str = "faris",
               meta: dict | None = None) -> int:
        """Append an event. Never pass secrets in `detail` or `meta`."""
        return self.store.audit(kind, detail, actor=actor, meta=meta)

    def recent(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self.store.audit_recent(limit)]
