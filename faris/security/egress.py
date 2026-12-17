"""Explicit outbound connection policy.

Every destination FARIS may contact must be categorised and allowed. Provider
endpoints are allowed only when the user configured them; public-data and
model-download hosts are a fixed documented list; everything else is refused
before a request is made. The policy also keeps a log of every allowed
request for runtime verification.

    policy = EgressPolicy()
    policy.allow_provider("http://127.0.0.1:11434/v1")   # user config
    policy.assert_allowed(url, "provider_api")
"""
from __future__ import annotations

import threading
from urllib.parse import urlparse

CATEGORIES = ("provider_api", "public_data", "model_download", "user_integration")


class EgressBlocked(RuntimeError):
    """A request to a destination not permitted by policy."""


# Fixed, documented non-provider destinations. Keep in sync with
# docs/EXTERNAL_CONNECTION_AUDIT.md and docs/DATA_FLOW_AND_PRIVACY.md.
DEFAULT_HOSTS: dict[str, frozenset[str]] = {
    "provider_api": frozenset({
        "generativelanguage.googleapis.com",   # Gemini (user's own key)
    }),
    "public_data": frozenset({
        "api.open-meteo.com",                  # weather
        "geocoding-api.open-meteo.com",        # place lookup
        "nominatim.openstreetmap.org",         # place lookup
        "html.duckduckgo.com",                 # web search
        "www.bing.com",
        "lite.duckduckgo.com",
    }),
    "model_download": frozenset({
        "huggingface.co",                      # whisper/piper/openwakeword models
        "github.com",
        "objects.githubusercontent.com",
    }),
    "user_integration": frozenset(),           # e.g. api.telegram.org when user opts in
}


def _host(url: str) -> str:
    try:
        p = urlparse(url)
        return (p.hostname or "").lower().rstrip(".")
    except Exception:
        return ""


def _is_loopback(host: str) -> bool:
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")


class EgressPolicy:
    def __init__(self, hosts: dict[str, frozenset[str]] | None = None):
        base = {k: set(v) for k, v in DEFAULT_HOSTS.items()}
        if hosts:
            for k, v in hosts.items():
                base.setdefault(k, set()).update(v)
        self._hosts: dict[str, set[str]] = base
        self._lock = threading.RLock()
        self._log: list[dict] = []

    # configuration
    def allow_provider(self, base_url: str) -> None:
        """Allow the host of a user-configured provider endpoint."""
        self.allow_host(_host(base_url), "provider_api")

    def allow_host(self, host: str, category: str) -> None:
        if category not in CATEGORIES:
            raise ValueError(f"unknown category: {category}")
        host = (host or "").lower().rstrip(".")
        if not host:
            return
        with self._lock:
            self._hosts[category].add(host)

    def allows(self, url: str, category: str) -> bool:
        if category not in CATEGORIES:
            return False
        host = _host(url)
        if not host:
            return False
        with self._lock:
            return host in self._hosts[category]

    def assert_allowed(self, url: str, category: str) -> None:
        if not self.allows(url, category):
            raise EgressBlocked(
                f"destination not permitted by policy: {_host(url) or url!r} ({category})")
        with self._lock:
            self._log.append({"host": _host(url), "category": category,
                              "url": url})

    # verification
    def history(self) -> list[dict]:
        with self._lock:
            return list(self._log)

    def clear_history(self) -> None:
        with self._lock:
            self._log.clear()

    def allowed_hosts(self) -> dict[str, list[str]]:
        with self._lock:
            return {k: sorted(v) for k, v in self._hosts.items()}
