"""Security primitives: secret protection, egress policy, audit."""
import os
import tempfile
import unittest
from pathlib import Path


class SecretTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self._old = os.environ.get("FARIS_DATA_DIR")
        os.environ["FARIS_DATA_DIR"] = self.dir.name

    def tearDown(self):
        if self._old is None:
            os.environ.pop("FARIS_DATA_DIR", None)
        else:
            os.environ["FARIS_DATA_DIR"] = self._old
        self.dir.cleanup()

    def test_roundtrip_and_name_binding(self):
        from faris.security import secrets
        stored = secrets.protect("sk-secret-123456", "provider:openai")
        self.assertNotIn("sk-secret", stored)
        self.assertTrue(secrets.is_protected(stored))
        self.assertEqual(secrets.reveal(stored, "provider:openai"), "sk-secret-123456")
        self.assertEqual(secrets.reveal(stored, "provider:other"), "")

    def test_empty_and_plain(self):
        from faris.security import secrets
        self.assertEqual(secrets.protect("", "x"), "")
        self.assertEqual(secrets.reveal("", "x"), "")
        self.assertEqual(secrets.reveal("plain-text", "x"), "plain-text")


class EgressTests(unittest.TestCase):
    def test_blocks_unlisted_host_and_allows_configured(self):
        from faris.security.egress import EgressBlocked, EgressPolicy
        p = EgressPolicy()
        with self.assertRaises(EgressBlocked):
            p.assert_allowed("https://evil.example/steal", "provider_api")
        with self.assertRaises(EgressBlocked):
            p.assert_allowed("https://generativelanguage.googleapis.com/x", "public_data")
        p.allow_provider("http://127.0.0.1:11434/v1")
        p.assert_allowed("http://127.0.0.1:11434/v1/chat/completions", "provider_api")
        p.assert_allowed("https://api.open-meteo.com/v1/forecast", "public_data")
        hosts = [h["host"] for h in p.history()]
        self.assertEqual(hosts, ["127.0.0.1", "api.open-meteo.com"])


if __name__ == "__main__":
    unittest.main()
