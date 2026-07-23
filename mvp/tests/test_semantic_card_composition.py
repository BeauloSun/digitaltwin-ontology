from __future__ import annotations

from pathlib import Path

import pytest

from manju_backend.semantic_card_composition import load_semantic_card_settings
from manju_backend.semantic_card_worker import SummaryLengthPolicy
from manju_database.config import DatabaseConfigError

_CONFIG = Path(__file__).parents[1] / "manju_database" / "config.local.toml"


def test_semantic_card_settings_bind_summary_postgres_and_neo4j() -> None:
    settings = load_semantic_card_settings(environ=_environment())

    assert settings.postgresql.connection_name == "platform_postgres"
    assert settings.neo4j.connection_name == "graph_primary"
    assert settings.summary.model == "summary-v1"
    assert settings.summary_target_length == 100
    assert settings.summary_length_policy is SummaryLengthPolicy.AUTO
    assert settings.generator_lease_seconds == 30
    assert settings.vector_dimensions == 3


def test_semantic_card_settings_require_external_provider() -> None:
    environment = _environment()
    environment.pop("MANJU_SUMMARY_ENDPOINT")
    environment.pop("MANJU_SUMMARY_MODEL")

    with pytest.raises(DatabaseConfigError, match="SUMMARY_ENDPOINT"):
        load_semantic_card_settings(environ=environment)


def test_generation_lease_must_cover_provider_retry_budget() -> None:
    environment = _environment()
    environment.update(
        {
            "MANJU_SUMMARY_TIMEOUT_SECONDS": "10",
            "MANJU_SUMMARY_MAX_ATTEMPTS": "3",
            "MANJU_SUMMARY_RETRY_MAX_SECONDS": "8",
            "MANJU_SEMANTIC_CARD_GENERATOR_LEASE_SECONDS": "20",
        }
    )

    with pytest.raises(DatabaseConfigError, match="must be at least 46"):
        load_semantic_card_settings(environ=environment)


def test_provider_retry_budget_over_maximum_lease_is_rejected_during_load() -> None:
    environment = _environment()
    environment.update(
        {
            "MANJU_SUMMARY_TIMEOUT_SECONDS": "300",
            "MANJU_SUMMARY_MAX_ATTEMPTS": "10",
            "MANJU_SUMMARY_RETRY_MAX_SECONDS": "300",
        }
    )

    with pytest.raises(DatabaseConfigError, match="budget exceeds.*3600"):
        load_semantic_card_settings(environ=environment)


def test_summary_length_policy_is_explicitly_bounded() -> None:
    environment = _environment()
    environment["MANJU_SEMANTIC_CARD_SUMMARY_LENGTH_POLICY"] = "tokens"

    with pytest.raises(DatabaseConfigError, match="auto, characters, words"):
        load_semantic_card_settings(environ=environment)


def _environment() -> dict[str, str]:
    return {
        "MANJU_DATABASE_CONFIG": str(_CONFIG),
        "MANJU_POSTGRES_DSN": "postgresql://manju:secret@127.0.0.1:5432/manju",
        "MANJU_NEO4J_URI": "bolt://127.0.0.1:7687",
        "MANJU_NEO4J_DATABASE": "neo4j",
        "MANJU_NEO4J_USERNAME": "neo4j",
        "MANJU_NEO4J_PASSWORD": "secret",
        "MANJU_SUMMARY_ENDPOINT": "http://127.0.0.1:9999/v1/chat/completions",
        "MANJU_SUMMARY_MODEL": "summary-v1",
        "MANJU_SUMMARY_TIMEOUT_SECONDS": "1",
        "MANJU_SUMMARY_MAX_ATTEMPTS": "1",
        "MANJU_SEMANTIC_CARD_GENERATOR_LEASE_SECONDS": "30",
    }
