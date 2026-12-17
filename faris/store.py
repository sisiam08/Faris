"""FARIS's local SQLite store.

Stdlib sqlite3 only. WAL journaling, foreign keys on, versioned migrations
applied transactionally, online backup API. One file under the FARIS data
directory (`faris.db`).

Tables (schema v2):
    kv                    small settings
    audit_events          append-only action trail
    conversations/messages  chat history
    personal_tasks        user to-dos (not background jobs)
    notes                 quick notes
    vocab_words/reviews   vocabulary + spaced-repetition state
    memory_entities/relationships  knowledge graph
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 2

_MIGRATIONS: list[tuple[int, str]] = [
    (1, """
CREATE TABLE kv (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL
);

CREATE TABLE audit_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ts         TEXT NOT NULL,
    kind       TEXT NOT NULL,
    actor      TEXT NOT NULL DEFAULT 'faris',
    detail     TEXT NOT NULL DEFAULT '',
    meta       TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_audit_ts   ON audit_events(ts);
CREATE INDEX idx_audit_kind ON audit_events(kind);

CREATE TABLE personal_tasks (
    id           TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    notes        TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'open',
    priority     INTEGER NOT NULL DEFAULT 2,
    category     TEXT NOT NULL DEFAULT '',
    due_at       TEXT,
    recurrence   TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX idx_tasks_status_due ON personal_tasks(status, due_at);

CREATE TABLE notes (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL DEFAULT '',
    body       TEXT NOT NULL DEFAULT '',
    tags       TEXT NOT NULL DEFAULT '[]',
    pinned     INTEGER NOT NULL DEFAULT 0,
    archived   INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_notes_archived ON notes(archived, pinned);

CREATE TABLE vocab_words (
    id            TEXT PRIMARY KEY,
    word          TEXT NOT NULL UNIQUE,
    bangla        TEXT NOT NULL DEFAULT '',
    definition    TEXT NOT NULL DEFAULT '',
    examples      TEXT NOT NULL DEFAULT '[]',
    pronunciation TEXT NOT NULL DEFAULT '',
    pos           TEXT NOT NULL DEFAULT '',
    difficulty    INTEGER NOT NULL DEFAULT 0,
    learned       INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE vocab_reviews (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id       TEXT NOT NULL REFERENCES vocab_words(id) ON DELETE CASCADE,
    grade         INTEGER NOT NULL,
    ease          REAL NOT NULL DEFAULT 2.5,
    interval_days REAL NOT NULL DEFAULT 0,
    due_at        TEXT NOT NULL,
    reviewed_at   TEXT NOT NULL
);
CREATE INDEX idx_vocab_due ON vocab_reviews(word_id, due_at);

CREATE TABLE memory_entities (
    id         TEXT PRIMARY KEY,
    kind       TEXT NOT NULL DEFAULT 'fact',
    label      TEXT NOT NULL,
    value      TEXT NOT NULL DEFAULT '',
    category   TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 1.0,
    source     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_mem_kind ON memory_entities(kind);
CREATE INDEX idx_mem_category ON memory_entities(category);
CREATE INDEX idx_mem_label ON memory_entities(label);

CREATE TABLE memory_relationships (
    id         TEXT PRIMARY KEY,
    src_id     TEXT NOT NULL REFERENCES memory_entities(id) ON DELETE CASCADE,
    dst_id     TEXT NOT NULL REFERENCES memory_entities(id) ON DELETE CASCADE,
    relation   TEXT NOT NULL,
    weight     REAL NOT NULL DEFAULT 1.0,
    source     TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX idx_rel_src ON memory_relationships(src_id);
CREATE INDEX idx_rel_dst ON memory_relationships(dst_id);
"""),
    (2, """
CREATE TABLE conversations (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL DEFAULT '',
    provider        TEXT NOT NULL DEFAULT '',
    model           TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL
);
CREATE INDEX idx_messages_conv ON messages(conversation_id, id);
"""),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:13]


def default_path() -> Path:
    from faris import paths
    return paths.db_path()


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    """Open (creating if needed) the store and apply pending migrations."""
    p = Path(path) if path is not None else default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> int:
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER PRIMARY KEY)")
    row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    current = row[0] if row and row[0] is not None else 0
    for version, script in _MIGRATIONS:
        if version > current:
            with conn:
                conn.executescript(script)
                conn.execute(
                    "INSERT OR IGNORE INTO schema_version(version) VALUES (?)",
                    (version,),
                )
            current = version
    conn.commit()
    return current


class FarisStore:
    """Thread-safe wrapper: connection lifecycle, audit, kv, backup."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path is not None else default_path()
        self.conn = connect(self.path)
        self._lock = threading.RLock()

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def __enter__(self) -> "FarisStore":
        return self

    def __exit__(self, *exc) -> bool:
        self.close()
        return False

    # ── audit ────────────────────────────────────────────────────────────────
    def audit(self, kind: str, detail: str = "", *, actor: str = "faris",
              meta: dict | None = None) -> int:
        with self._lock:
            cur = self.conn.execute(
                "INSERT INTO audit_events(ts, kind, actor, detail, meta) VALUES (?,?,?,?,?)",
                (now_iso(), str(kind)[:80], str(actor)[:40], str(detail)[:2000],
                 json.dumps(meta or {}, ensure_ascii=False)),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def audit_recent(self, limit: int = 100) -> list[sqlite3.Row]:
        with self._lock:
            return self.conn.execute(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
                (max(1, min(int(limit), 1000)),),
            ).fetchall()

    # ── kv ───────────────────────────────────────────────────────────────────
    def kv_get(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def kv_set(self, key: str, value) -> None:
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        with self._lock:
            self.conn.execute(
                "INSERT INTO kv(key, value) VALUES (?,?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (str(key), text),
            )
            self.conn.commit()

    # ── backup ───────────────────────────────────────────────────────────────
    def backup(self, dest: str | Path) -> Path:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self.conn.backup(target)
            finally:
                target.close()
        return dest
