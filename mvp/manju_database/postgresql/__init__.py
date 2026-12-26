"""PostgreSQL adapters; psycopg and SQL stay inside this package."""

from .connection_catalog import PostgresqlConnectionCatalog
from .connection_commands import PostgresqlConnectionCommands
from .connection_projection_feed import PostgresqlConnectionProjectionChangeFeed
from .definition_model import PostgresqlDefinitionCatalog, PostgresqlDefinitionCommands
from .domain_model import PostgresqlDomainCatalog, PostgresqlDomainCommands
from .resource_change_feed import PostgresqlResourceChangeFeed
from .resource_exact_lookup import PostgresqlResourceExactLookup
from .resource_registry import PostgresqlResourceRegistry
from .runtime import PostgresqlHealth, PostgresqlRuntime, PostgresqlTransaction
from .schema import (
    CORE_SCHEMA,
    SCHEMA_VERSION,
    TOPIC_DATA_SCHEMA,
    PostgresqlSchemaError,
    PostgresqlSchemaInspection,
    PostgresqlSchemaManager,
)
from .semantic_card_head import PostgresqlSemanticCardHeadCatalog
from .semantic_card_store import PostgresqlSemanticCardStore
from .structured_entity_query import PostgresqlStructuredEntityQuery
from .view_bindings import PostgresqlViewBindings

__all__ = [
    "CORE_SCHEMA",
    "SCHEMA_VERSION",
    "TOPIC_DATA_SCHEMA",
    "PostgresqlConnectionCatalog",
    "PostgresqlConnectionCommands",
    "PostgresqlConnectionProjectionChangeFeed",
    "PostgresqlDefinitionCatalog",
    "PostgresqlDefinitionCommands",
    "PostgresqlDomainCatalog",
    "PostgresqlDomainCommands",
    "PostgresqlHealth",
    "PostgresqlResourceChangeFeed",
    "PostgresqlResourceExactLookup",
    "PostgresqlResourceRegistry",
    "PostgresqlRuntime",
    "PostgresqlSemanticCardHeadCatalog",
    "PostgresqlSemanticCardStore",
    "PostgresqlSchemaError",
    "PostgresqlSchemaInspection",
    "PostgresqlSchemaManager",
    "PostgresqlStructuredEntityQuery",
    "PostgresqlTransaction",
    "PostgresqlViewBindings",
]
