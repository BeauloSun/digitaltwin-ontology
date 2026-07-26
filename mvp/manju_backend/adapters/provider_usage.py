"""Shared cost-basis extraction for the OpenAI-compatible outbound adapters.

Token accounting is advisory: a provider that omits ``usage``, or reports it in
a shape this parser does not recognize, must still produce a Summary or an
Embedding. Every helper here therefore degrades to zero counts rather than
raising into the capability call.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any

import httpx

_LOCAL_PROVIDER = "local"


@dataclass(frozen=True, slots=True)
class UsageCounts:
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0


def provider_name_for(endpoint: str | httpx.URL) -> str:
    """Name the billing counterparty from its endpoint host.

    Loopback endpoints are self-hosted and free, and the dashboard prices them
    at zero, so they must not be confused with a paid vendor that happens to
    speak the same wire protocol.
    """

    try:
        host = (httpx.URL(endpoint).host or "").removesuffix(".").lower()
    except (TypeError, ValueError):
        return "unknown"
    if not host:
        return "unknown"
    if host == "localhost":
        return _LOCAL_PROVIDER
    try:
        if ipaddress.ip_address(host).is_loopback:
            return _LOCAL_PROVIDER
    except ValueError:
        pass
    if host.endswith("aliyuncs.com"):
        return "dashscope"
    return host


def usage_counts(payload: Any) -> UsageCounts:
    """Read the OpenAI-compatible ``usage`` block, tolerating any deviation."""

    if not isinstance(payload, dict):
        return UsageCounts()
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return UsageCounts()
    input_tokens = _count(usage.get("prompt_tokens"))
    output_tokens = _count(usage.get("completion_tokens"))
    if input_tokens == 0 and output_tokens == 0:
        # Some embedding deployments report only the aggregate.
        input_tokens = _count(usage.get("total_tokens"))
    details = usage.get("prompt_tokens_details")
    cached = _count(details.get("cached_tokens")) if isinstance(details, dict) else 0
    return UsageCounts(
        input_tokens=input_tokens,
        cached_input_tokens=min(cached, input_tokens),
        output_tokens=output_tokens,
    )


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return 0
    return value


__all__ = ["UsageCounts", "provider_name_for", "usage_counts"]
