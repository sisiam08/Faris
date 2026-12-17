"""Provider protocol and shared data types for FARIS's AI layer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import AsyncIterator, Protocol, runtime_checkable

RETRYABLE_KINDS = frozenset({"quota", "unavailable", "network", "timeout"})
FATAL_KINDS = frozenset({"auth", "bad_request", "cancelled", "config"})


@dataclass
class Message:
    role: str                      # system | user | assistant | tool
    content: str = ""
    name: str | None = None
    tool_calls: list[dict] = field(default_factory=list)
    tool_call_id: str | None = None


@dataclass
class ToolSpec:
    name: str
    description: str = ""
    parameters: dict = field(default_factory=dict)


@dataclass
class ModelReply:
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    usage: dict = field(default_factory=dict)


@dataclass
class StreamEvent:
    type: str                      # "delta" | "done"
    text: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    reply: ModelReply | None = None


class ProviderError(Exception):
    def __init__(self, message: str, *, kind: str = "network",
                 provider: str = "", status: int | None = None):
        super().__init__(message)
        self.kind = kind
        self.provider = provider
        self.status = status


@runtime_checkable
class Provider(Protocol):
    name: str
    kind: str                      # "local" | "cloud"

    async def chat(self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
                   temperature: float = 0.7, timeout_s: float | None = None) -> ModelReply:
        ...

    def stream(self, messages: list[Message], *, tools: list[ToolSpec] | None = None,
               temperature: float = 0.7, timeout_s: float | None = None) -> AsyncIterator[StreamEvent]:
        ...
