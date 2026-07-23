from __future__ import annotations

from pathlib import Path

import pytest

from manju_database.config import (
    DatabaseConfigError,
    load_neo4j_settings,
    load_postgresql_settings,
)

CONFIG_PATH = Path(__file__).parents[1] / "manju_database" / "config.local.toml"


@pytest.mark.parametrize("role", ["resource_search", "connection_graph"])
def test_loads_neo4j_roles_from_environment(role: str) -> None:
    settings = load_neo4j_settings(
        CONFIG_PATH,
        role=role,
        environ={
            "MANJU_NEO4J_URI": "bolt://graph.example:7687",
            "MANJU_NEO4J_DATABASE": "manju",
            "MANJU_NEO4J_USERNAME": "reader",
            "MANJU_NEO4J_PASSWORD": "secret",
        },
    )

    assert settings.connection_name == "graph_primary"
    assert settings.uri == "bolt://graph.example:7687"
    assert settings.database == "manju"
    assert settings.username == "reader"
    assert settings.password == "secret"


def test_rejects_role_backed_by_another_adapter(tmp_path: Path) -> None:
    config_path = tmp_path / "database.toml"
    config_path.write_text(
        """
version = 1
[roles]
document_chunk_search = "vector_primary"
[connections.vector_primary]
adapter = "qdrant"
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(DatabaseConfigError, match="requires the neo4j adapter"):
        load_neo4j_settings(config_path, role="document_chunk_search", environ={})


def test_missing_secret_fails_before_driver_startup() -> None:
    with pytest.raises(DatabaseConfigError, match="MANJU_NEO4J_PASSWORD"):
        load_neo4j_settings(
            CONFIG_PATH,
            environ={
                "MANJU_NEO4J_URI": "bolt://graph.example:7687",
                "MANJU_NEO4J_DATABASE": "manju",
                "MANJU_NEO4J_USERNAME": "reader",
            },
        )


@pytest.mark.parametrize(
    "role",
    [
        "resource_registry",
        "domain_catalog",
        "definition_store",
        "property_store",
        "structured_entity_query",
        "view_bindings",
        "resource_change_feed",
        "connection_store",
        "connection_change_feed",
    ],
)
def test_loads_postgresql_roles_from_environment(role: str) -> None:
    settings = load_postgresql_settings(
        CONFIG_PATH,
        role=role,
        environ={"MANJU_POSTGRES_DSN": "postgresql://user:secret@db.example/manju"},
    )

    assert settings.connection_name == "platform_postgres"
    assert settings.dsn == "postgresql://user:secret@db.example/manju"
    assert settings.pool_min_size == 1
    assert settings.pool_max_size == 20
    assert "secret" not in repr(settings)


def test_rejects_invalid_postgresql_pool_bounds(tmp_path: Path) -> None:
    config_path = tmp_path / "database.toml"
    config_path.write_text(
        """
version = 1
[roles]
resource_registry = "primary"
[connections.primary]
adapter = "postgresql"
dsn_env = "POSTGRES_DSN"
pool_min_size = 10
pool_max_size = 2
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(DatabaseConfigError, match="pool_max_size"):
        load_postgresql_settings(
            config_path,
            environ={"POSTGRES_DSN": "postgresql://db/manju"},
        )


def test_postgresql_role_rejects_non_postgresql_adapter() -> None:
    with pytest.raises(DatabaseConfigError, match="requires the postgresql adapter"):
        load_postgresql_settings(
            CONFIG_PATH,
            role="connection_graph",
            environ={},
        )
