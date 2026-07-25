"""Environment-only configuration for the provider-neutral Summary capability."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass

from manju_backend.adapters import (
    OpenAICompatibleSummaryProvider,
    OpenAISummarySettings,
    usage_meter_from_environment,
)
from manju_database.config import DatabaseConfigError

_ENDPOINT = "MANJU_SUMMARY_ENDPOINT"
_API_KEY = "MANJU_SUMMARY_API_KEY"
_MODEL = "MANJU_SUMMARY_MODEL"
_TIMEOUT = "MANJU_SUMMARY_TIMEOUT_SECONDS"
_MAX_ATTEMPTS = "MANJU_SUMMARY_MAX_ATTEMPTS"
_RETRY_BASE = "MANJU_SUMMARY_RETRY_BASE_SECONDS"
_RETRY_MAX = "MANJU_SUMMARY_RETRY_MAX_SECONDS"
_MAX_OUTPUT_TOKENS = "MANJU_SUMMARY_MAX_OUTPUT_TOKENS"
_MAX_INPUT_CHARACTERS = "MANJU_SUMMARY_MAX_INPUT_CHARACTERS"
_PROVIDER_VARIABLES = (
    _ENDPOINT,
    _API_KEY,
    _MODEL,
    _TIMEOUT,
    _MAX_ATTEMPTS,
    _RETRY_BASE,
    _RETRY_MAX,
    _MAX_OUTPUT_TOKENS,
    _MAX_INPUT_CHARACTERS,
)


@dataclass(frozen=True, slots=True)
class SummaryRuntimeSettings:
    provider: OpenAISummarySettings | None


def load_summary_runtime_settings(
    *,
    environ: Mapping[str, str] | None = None,
    required: bool = False,
) -> SummaryRuntimeSettings:
    environment = os.environ if environ is None else environ
    configured = any(name in environment for name in _PROVIDER_VARIABLES)
    if not configured:
        if required:
            raise DatabaseConfigError(f"{_ENDPOINT} and {_MODEL} are required")
        return SummaryRuntimeSettings(provider=None)

    endpoint = _required_string(environment, _ENDPOINT)
    model = _required_string(environment, _MODEL)
    try:
        provider = OpenAISummarySettings(
            endpoint=endpoint,
            model=model,
            api_key=_optional_string(environment, _API_KEY),
            timeout_seconds=_number(environment, _TIMEOUT, 60.0, 0.05, 600.0),
            max_attempts=_integer(environment, _MAX_ATTEMPTS, 3, 1, 10),
            retry_base_seconds=_number(environment, _RETRY_BASE, 0.5, 0.01, 60.0),
            retry_max_seconds=_number(environment, _RETRY_MAX, 8.0, 0.01, 300.0),
            max_output_tokens=_integer(
                environment,
                _MAX_OUTPUT_TOKENS,
                256,
                1,
                4_096,
            ),
            max_input_characters=_integer(
                environment,
                _MAX_INPUT_CHARACTERS,
                100_000,
                1,
                2_000_000,
            ),
        )
    except ValueError as error:
        raise DatabaseConfigError(f"invalid Summary provider configuration: {error}") from error
    return SummaryRuntimeSettings(provider=provider)


def metered_summary_provider(
    settings: OpenAISummarySettings,
) -> OpenAICompatibleSummaryProvider:
    """Build the configured provider with the AI usage ledger attached, if any."""

    return OpenAICompatibleSummaryProvider(
        settings,
        usage_meter=usage_meter_from_environment(),
    )


def _required_string(environment: Mapping[str, str], name: str) -> str:
    value = _optional_string(environment, name)
    if value is None:
        raise DatabaseConfigError(f"environment variable {name!r} is required")
    return value


def _optional_string(environment: Mapping[str, str], name: str) -> str | None:
    value = environment.get(name)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} must not be blank")
    return value.strip()


def _integer(
    environment: Mapping[str, str],
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError) as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be an integer") from error
    if not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value


def _number(
    environment: Mapping[str, str],
    name: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError) as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be a number") from error
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value


__all__ = [
    "SummaryRuntimeSettings",
    "load_summary_runtime_settings",
    "metered_summary_provider",
]
