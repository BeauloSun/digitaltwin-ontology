"""Provider-neutral capability for recording one external AI call's cost basis.

The meter is a side observation, never part of a capability's contract: a
Summary or Embedding call must succeed or fail exactly the same way whether or
not a meter is installed. Adapters therefore report through this Port and
ignore its failures.

The event carries only counts, timings, and the operator-configured model and
provider names. Prompts, source text, completions, embeddings, credentials, and
endpoints are deliberately absent, so a ledger written from these events is
safe to read without Resource authorization.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .types import require_non_empty_string


class UsageOutcome(StrEnum):
    OK = "ok"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class UsageEvent:
    """One completed attempt against an external AI provider.

    ``latency_ms`` measures the whole attempt, including transport, so it is
    comparable with the wall-clock budget a generation lease has to cover.
    ``items`` is the batch cardinality (embedding texts); it stays 1 for the
    single-completion calls so per-request and per-item rates never diverge
    silently.
    """

    use_case: str
    provider: str
    model: str
    outcome: UsageOutcome
    latency_ms: float
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    items: int = 1
    detail: str | None = None

    def __post_init__(self) -> None:
        for value, name in (
            (self.use_case, "use_case"),
            (self.provider, "provider"),
            (self.model, "model"),
        ):
            require_non_empty_string(value, name)
            if len(value) > 256:
                raise ValueError(f"{name} must be at most 256 characters")
        if not isinstance(self.outcome, UsageOutcome):
            raise ValueError("outcome must be a UsageOutcome")
        if (
            isinstance(self.latency_ms, bool)
            or not isinstance(self.latency_ms, int | float)
            or not math.isfinite(self.latency_ms)
            or self.latency_ms < 0
        ):
            raise ValueError("latency_ms must be a non-negative finite number")
        for value, name in (
            (self.input_tokens, "input_tokens"),
            (self.cached_input_tokens, "cached_input_tokens"),
            (self.output_tokens, "output_tokens"),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")
        if self.cached_input_tokens > self.input_tokens:
            raise ValueError("cached_input_tokens must not exceed input_tokens")
        if isinstance(self.items, bool) or not isinstance(self.items, int) or self.items < 1:
            raise ValueError("items must be a positive integer")
        if self.detail is not None:
            require_non_empty_string(self.detail, "detail")
            if len(self.detail) > 128 or not self.detail.isprintable():
                raise ValueError("detail must be at most 128 printable characters")


class UsageMeter(Protocol):
    """Record one provider attempt.

    Implementations must not raise: a metering failure is never a reason to
    fail the Resource work that produced the event.
    """

    def record(self, event: UsageEvent) -> None: ...
