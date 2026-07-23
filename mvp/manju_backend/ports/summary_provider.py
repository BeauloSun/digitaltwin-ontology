"""Provider-neutral capability for producing one bounded Resource Summary.

The provider receives content and presentation constraints only. Resource
identity, source versions, Semantic Card fields, persistence, and projection
state remain application concerns.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from .types import require_non_empty_string

MAX_SUMMARY_TARGET_LENGTH = 500
MAX_SUMMARY_CHARACTERS = 8_000


class SummaryLengthUnit(StrEnum):
    CHARACTERS = "characters"
    WORDS = "words"


class SummaryProviderFailureReason(StrEnum):
    TIMEOUT = "timeout"
    CONNECTION_ERROR = "connection_error"
    RATE_LIMITED = "rate_limited"
    UPSTREAM_ERROR = "upstream_error"
    INVALID_RESPONSE = "invalid_response"
    REQUEST_REJECTED = "request_rejected"
    AUTHENTICATION_FAILED = "authentication_failed"
    REFUSED = "refused"


_RETRYABLE_FAILURES = frozenset(
    {
        SummaryProviderFailureReason.TIMEOUT,
        SummaryProviderFailureReason.CONNECTION_ERROR,
        SummaryProviderFailureReason.RATE_LIMITED,
        SummaryProviderFailureReason.UPSTREAM_ERROR,
        SummaryProviderFailureReason.INVALID_RESPONSE,
    }
)
_REJECTED_FAILURES = frozenset(SummaryProviderFailureReason) - _RETRYABLE_FAILURES


class SummaryProviderUnavailable(RuntimeError):
    """A retryable provider or response failure with sanitized diagnostics."""

    def __init__(
        self,
        reason: SummaryProviderFailureReason,
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        if (
            not isinstance(reason, SummaryProviderFailureReason)
            or reason not in _RETRYABLE_FAILURES
        ):
            raise ValueError("reason must identify a retryable Summary failure")
        if retry_after_seconds is not None and (
            isinstance(retry_after_seconds, bool)
            or not isinstance(retry_after_seconds, int | float)
            or not math.isfinite(retry_after_seconds)
            or retry_after_seconds < 0
        ):
            raise ValueError("retry_after_seconds must be a non-negative finite number or None")
        self.reason = reason
        self.retry_after_seconds = (
            None if retry_after_seconds is None else float(retry_after_seconds)
        )
        super().__init__(reason.value)


class SummaryProviderRejected(RuntimeError):
    """A sanitized rejection that the adapter must not retry in the same call.

    A durable worker may retain it for a later attempt because credentials,
    provider policy, or endpoint capabilities can be corrected independently
    from the Resource input.
    """

    def __init__(self, reason: SummaryProviderFailureReason) -> None:
        if not isinstance(reason, SummaryProviderFailureReason) or reason not in _REJECTED_FAILURES:
            raise ValueError("reason must identify a rejected Summary request")
        self.reason = reason
        super().__init__(reason.value)


@dataclass(frozen=True, slots=True)
class SummaryRequest:
    source_text: str
    target_length: int
    length_unit: SummaryLengthUnit
    target_language: str | None = None

    def __post_init__(self) -> None:
        require_non_empty_string(self.source_text, "source_text")
        if (
            isinstance(self.target_length, bool)
            or not isinstance(self.target_length, int)
            or not 1 <= self.target_length <= MAX_SUMMARY_TARGET_LENGTH
        ):
            raise ValueError(f"target_length must be between 1 and {MAX_SUMMARY_TARGET_LENGTH}")
        if not isinstance(self.length_unit, SummaryLengthUnit):
            raise ValueError("length_unit must be a SummaryLengthUnit")
        if self.target_language is not None:
            require_non_empty_string(self.target_language, "target_language")
            if len(self.target_language) > 64 or not self.target_language.isprintable():
                raise ValueError("target_language must be at most 64 printable characters")


@dataclass(frozen=True, slots=True)
class SummaryResult:
    summary: str
    model_version: str

    def __post_init__(self) -> None:
        require_non_empty_string(self.summary, "summary")
        require_non_empty_string(self.model_version, "model_version")
        normalized = self.summary.strip()
        if len(normalized) > MAX_SUMMARY_CHARACTERS:
            raise ValueError(f"summary must not exceed {MAX_SUMMARY_CHARACTERS} characters")
        object.__setattr__(self, "summary", normalized)


class SummaryProvider(Protocol):
    """Generate one bounded Summary without exposing the provider transport."""

    async def summarize(self, request: SummaryRequest) -> SummaryResult: ...
