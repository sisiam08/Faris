"""FARIS settings: non-secret configuration in settings.json; secrets live in
OS-protected form via faris.security.secrets. No provider is enabled by
default and no endpoint is contacted unless the user configured it.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from faris import paths
from faris.security import secrets as _secrets

PROVIDER_KINDS = ("openai", "gemini")


def _secret_name(provider_id: str) -> str:
    return f"provider:{provider_id}"


@dataclass
class ProviderSettings:
    id: str
    kind: str = "openai"              # "openai" (compatible) | "gemini"
    base_url: str = ""
    model: str = ""
    enabled: bool = False
    timeout_s: float = 60.0
    api_key_protected: str = ""        # DPAPI/AEAD blob; never the raw key
    local: bool = False                # true for 127.0.0.1 endpoints (no key needed)

    def set_api_key(self, key: str) -> None:
        raw = (key or "").strip()
        self.api_key_protected = _secrets.protect(raw, _secret_name(self.id)) if raw else ""

    def api_key(self) -> str:
        return _secrets.reveal(self.api_key_protected, _secret_name(self.id))

    def has_key(self) -> bool:
        return bool(self.api_key() if self.api_key_protected else False)


@dataclass
class Settings:
    providers: list[ProviderSettings] = field(default_factory=list)
    active_provider: str = ""
    fallback_order: list[str] = field(default_factory=list)
    system_prompt_extra: str = ""
    history_limit: int = 40
    reduce_motion: bool = False        # user preference: calm/static visuals
    telemetry_bytes: int = 0           # always 0; kept to document absence

    path: Path | None = None

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Settings":
        p = Path(path) if path is not None else paths.settings_file()
        data: dict = {}
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            data = {}
        provs = []
        for raw in data.get("providers") or []:
            if not isinstance(raw, dict) or not raw.get("id"):
                continue
            try:
                provs.append(ProviderSettings(
                    id=str(raw["id"]),
                    kind=str(raw.get("kind", "openai")),
                    base_url=str(raw.get("base_url", "")),
                    model=str(raw.get("model", "")),
                    enabled=bool(raw.get("enabled", False)),
                    timeout_s=float(raw.get("timeout_s", 60.0)),
                    api_key_protected=str(raw.get("api_key_protected", "")),
                    local=bool(raw.get("local", False)),
                ))
            except Exception:
                continue
        s = cls(
            providers=provs,
            active_provider=str(data.get("active_provider", "")),
            fallback_order=[str(x) for x in (data.get("fallback_order") or [])],
            system_prompt_extra=str(data.get("system_prompt_extra", "")),
            history_limit=int(data.get("history_limit", 40)),
            reduce_motion=bool(data.get("reduce_motion", False)),
            path=p,
        )
        return s

    def save(self) -> None:
        p = self.path or paths.settings_file()
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "providers": [asdict(pr) for pr in self.providers],
            "active_provider": self.active_provider,
            "fallback_order": list(self.fallback_order),
            "system_prompt_extra": self.system_prompt_extra,
            "history_limit": self.history_limit,
            "reduce_motion": bool(self.reduce_motion),
            "telemetry_bytes": 0,
        }
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, p)

    def provider(self, provider_id: str) -> ProviderSettings | None:
        for pr in self.providers:
            if pr.id == provider_id:
                return pr
        return None

    def upsert_provider(self, provider: ProviderSettings) -> None:
        for i, pr in enumerate(self.providers):
            if pr.id == provider.id:
                self.providers[i] = provider
                return
        self.providers.append(provider)

    def configured_providers(self) -> list[ProviderSettings]:
        """Enabled providers that have everything needed to run, in order:
        active first, then explicit fallback order."""
        usable = []
        for pr in self.providers:
            if not pr.enabled or not pr.model:
                continue
            if pr.kind == "gemini" and not pr.api_key():
                continue
            if pr.kind == "openai" and not pr.local and not pr.api_key():
                continue
            usable.append(pr)
        by_id = {pr.id: pr for pr in usable}
        ordered: list[ProviderSettings] = []
        for pid in [self.active_provider, *self.fallback_order]:
            pr = by_id.get(pid)
            if pr is not None and pr not in ordered:
                ordered.append(pr)
        for pr in usable:
            if pr not in ordered:
                ordered.append(pr)
        return ordered
