"""HTTP error → ProviderError kind classification (shared by providers)."""
from __future__ import annotations

from faris.ai.base import ProviderError


def classify_status(status: int, body: str = "") -> str:
    body_l = (body or "").lower()
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "quota"
    if status == 400 and ("api_key_invalid" in body_l or "api key not valid" in body_l):
        return "auth"
    if status == 408 or status >= 500:
        return "unavailable"
    return "bad_request"


def raise_for_status(provider: str, status: int, body: str) -> None:
    kind = classify_status(status, body)
    snippet = (body or "").strip().replace("\n", " ")[:240]
    raise ProviderError(f"{provider}: HTTP {status} ({kind}) {snippet}".strip(),
                        kind=kind, provider=provider, status=status)


def redact(text: str, secrets: list[str]) -> str:
    """Remove any secret values from text before it is logged or stored."""
    out = text or ""
    for s in secrets:
        if s and len(s) >= 6:
            out = out.replace(s, "[REDACTED]")
    return out
