"""Phase 1/2 store tests — stdlib only.

    python -m unittest tests.test_store -v
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from faris.store import SCHEMA_VERSION, FarisStore, connect


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.db = Path(self.dir.name) / "t.db"

    def tearDown(self):
        self.dir.cleanup()

    def test_migrates_fresh_db(self):
        conn = connect(self.db)
        v = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        self.assertEqual(v, SCHEMA_VERSION)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for t in ("personal_tasks", "notes", "vocab_words", "vocab_reviews",
                  "memory_entities", "memory_relationships", "audit_events", "kv",
                  "conversations", "messages"):
            self.assertIn(t, tables)
        conn.close()

    def test_reopen_is_idempotent(self):
        connect(self.db).close()
        conn = connect(self.db)
        v = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
        self.assertEqual(v, SCHEMA_VERSION)
        conn.close()

    def test_fk_blocks_orphan_review_and_cascades(self):
        store = FarisStore(self.db)
        conn = store.conn
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO vocab_reviews(word_id, grade, due_at, reviewed_at)"
                " VALUES ('missing', 3, '2026-01-01', '2026-01-01')")
            conn.commit()
        conn.execute(
            "INSERT INTO vocab_words(id, word, created_at) VALUES ('w1','serene','2026-01-01')")
        conn.execute(
            "INSERT INTO vocab_reviews(word_id, grade, due_at, reviewed_at)"
            " VALUES ('w1', 4, '2026-01-02', '2026-01-01')")
        conn.commit()
        conn.execute("DELETE FROM vocab_words WHERE id='w1'")
        conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM vocab_reviews").fetchone()[0]
        self.assertEqual(n, 0)
        store.close()

    def test_audit_and_kv(self):
        store = FarisStore(self.db)
        rid = store.audit("task.completed", "Email landlord", actor="user",
                          meta={"id": "t1"})
        self.assertGreater(rid, 0)
        rows = store.audit_recent(5)
        self.assertEqual(rows[0]["kind"], "task.completed")
        self.assertEqual(rows[0]["actor"], "user")
        store.kv_set("wake_word", "Faris")
        store.kv_set("cfg", {"a": 1})
        self.assertEqual(store.kv_get("wake_word"), "Faris")
        self.assertEqual(store.kv_get("cfg"), '{"a": 1}')
        self.assertIsNone(store.kv_get("nope"))
        store.close()

    def test_backup_roundtrip(self):
        store = FarisStore(self.db)
        store.audit("note.created", "first note")
        dest = Path(self.dir.name) / "backup.db"
        store.backup(dest)
        store.close()
        again = FarisStore(dest)
        kinds = [r["kind"] for r in again.audit_recent(5)]
        self.assertIn("note.created", kinds)
        again.close()

    def test_messages_cascade_with_conversation(self):
        store = FarisStore(self.db)
        c = store.conn
        c.execute("INSERT INTO conversations(id, created_at, updated_at)"
                  " VALUES ('c1','2026-01-01','2026-01-01')")
        c.execute("INSERT INTO messages(conversation_id, role, content, created_at)"
                  " VALUES ('c1','user','hi','2026-01-01')")
        c.commit()
        c.execute("DELETE FROM conversations WHERE id='c1'")
        c.commit()
        self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
        store.close()


if __name__ == "__main__":
    unittest.main()
