from __future__ import annotations

import pytest

from manju_backend.summary_configuration import load_summary_runtime_settings
from manju_database.config import DatabaseConfigError


def test_summary_configuration_is_optional_until_any_provider_value_is_set() -> None:
    assert load_summary_runtime_settings(environ={}).provider is None

    with pytest.raises(DatabaseConfigError, match="MANJU_SUMMARY_ENDPOINT"):
        load_summary_runtime_settings(environ={}, required=True)
    with pytest.raises(DatabaseConfigError, match="MANJU_SUMMARY_ENDPOINT"):
        load_summary_runtime_settings(environ={"MANJU_SUMMARY_TIMEOUT_SECONDS": "30"})


def test_summary_configuration_loads_defaults_and_optional_api_key() -> None:
    settings = load_summary_runtime_settings(
        environ={
            "MANJU_SUMMARY_ENDPOINT": "https://summary.example/v1/chat/completions",
            "MANJU_SUMMARY_MODEL": "summary-v1",
            "MANJU_SUMMARY_API_KEY": " secret-key ",
        }
    )

    assert settings.provider is not None
    assert settings.provider.endpoint == ("https://summary.example/v1/chat/completions")
    assert settings.provider.model == "summary-v1"
    assert settings.provider.api_key == "secret-key"
    assert settings.provider.timeout_seconds == 60.0
    assert settings.provider.max_attempts == 3
    assert settings.provider.retry_base_seconds == 0.5
    assert settings.provider.retry_max_seconds == 8.0
    assert settings.provider.max_output_tokens == 256
    assert settings.provider.max_input_characters == 100_000
    assert "secret-key" not in repr(settings)


def test_summary_configuration_loads_bounded_overrides() -> None:
    settings = load_summary_runtime_settings(
        environ={
            "MANJU_SUMMARY_ENDPOINT": "http://127.0.0.1:8080/v1/chat/completions",
            "MANJU_SUMMARY_MODEL": "local-summary-v1",
            "MANJU_SUMMARY_TIMEOUT_SECONDS": "12.5",
            "MANJU_SUMMARY_MAX_ATTEMPTS": "2",
            "MANJU_SUMMARY_RETRY_BASE_SECONDS": "0.25",
            "MANJU_SUMMARY_RETRY_MAX_SECONDS": "4",
            "MANJU_SUMMARY_MAX_OUTPUT_TOKENS": "512",
            "MANJU_SUMMARY_MAX_INPUT_CHARACTERS": "250000",
        }
    )

    assert settings.provider is not None
    assert settings.provider.timeout_seconds == 12.5
    assert settings.provider.max_attempts == 2
    assert settings.provider.retry_base_seconds == 0.25
    assert settings.provider.retry_max_seconds == 4.0
    assert settings.provider.max_output_tokens == 512
    assert settings.provider.max_input_characters == 250_000


@pytest.mark.parametrize(
    "environ",
    [
        {"MANJU_SUMMARY_ENDPOINT": "https://summary.example/v1/chat/completions"},
        {"MANJU_SUMMARY_MODEL": "summary-v1"},
        {
            "MANJU_SUMMARY_ENDPOINT": "https://summary.example/v1/chat/completions",
            "MANJU_SUMMARY_MODEL": "summary-v1",
            "MANJU_SUMMARY_MAX_ATTEMPTS": "0",
        },
        {
            "MANJU_SUMMARY_ENDPOINT": "https://summary.example/v1/chat/completions",
            "MANJU_SUMMARY_MODEL": "summary-v1",
            "MANJU_SUMMARY_TIMEOUT_SECONDS": "nan",
        },
        {
            "MANJU_SUMMARY_ENDPOINT": "https://summary.example/v1/chat/completions",
            "MANJU_SUMMARY_MODEL": "summary-v1",
            "MANJU_SUMMARY_RETRY_BASE_SECONDS": "10",
            "MANJU_SUMMARY_RETRY_MAX_SECONDS": "2",
        },
        {
            "MANJU_SUMMARY_ENDPOINT": "http://summary.example/v1/chat/completions",
            "MANJU_SUMMARY_MODEL": "summary-v1",
            "MANJU_SUMMARY_API_KEY": "secret-key",
        },
    ],
)
def test_summary_configuration_rejects_partial_or_unsafe_values(
    environ: dict[str, str],
) -> None:
    with pytest.raises(DatabaseConfigError) as raised:
        load_summary_runtime_settings(environ=environ)

    assert "secret-key" not in str(raised.value)
