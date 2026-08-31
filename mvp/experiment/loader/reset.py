"""Drop stale experiment data so a load starts from a known state.

Removes the previous demo/experiment contents of ``manju`` and ``topic_data`` plus every
``source_*`` schema, without touching the schema version rows the product's own migration owns.

Neo4j is cleared too. It holds the *projection* of the graph, and the domain-graph API reads it,
so leaving it behind means the UI keeps serving connections from a dataset that no longer exists
in PostgreSQL — especially here, where the cement scenario deliberately reuses the demo's entity
ids and the stale edges reattach to the new entities.
"""

from __future__ import annotations

import argparse
import os
import sys

import psycopg
from neo4j import GraphDatabase
from psycopg import sql

#: Emptied in dependency order. `resources` cascades to the per-type tables, but the outbox and
#: card tables reference resources without ON DELETE CASCADE, so they are cleared first.
CORE_TABLES = (
    "semantic_card_projection_outbox",
    "semantic_card_heads",
    "semantic_card_versions",
    "semantic_card_generation_jobs",
    "connection_projection_outbox",
    "resource_projection_outbox",
    "connections",
    "view_bindings",
    "topic_storage_bindings",
    "entities",
    "topics",
    "projects",
    "definition_versions",
    "resources",
)


def reset(connection: psycopg.Connection, drop_sources: bool = True) -> dict[str, int]:
    removed: dict[str, int] = {}
    with connection.cursor() as cursor:
        # 1. per-topic property tables live in topic_data and are recreated by the loader
        cursor.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'topic_data'"
        )
        topic_tables = [row[0] for row in cursor.fetchall()]
        for name in topic_tables:
            cursor.execute(
                sql.SQL("DROP TABLE IF EXISTS topic_data.{} CASCADE").format(sql.Identifier(name))
            )
        removed["topic_data_tables_dropped"] = len(topic_tables)

        # 2. core rows
        for table in CORE_TABLES:
            cursor.execute(sql.SQL("DELETE FROM manju.{}").format(sql.Identifier(table)))
            removed[f"manju.{table}"] = max(cursor.rowcount, 0)

        # 3. raw source schemas
        if drop_sources:
            cursor.execute(
                "SELECT schema_name FROM information_schema.schemata "
                "WHERE schema_name LIKE 'source\\_%'"
            )
            schemas = [row[0] for row in cursor.fetchall()]
            for name in schemas:
                cursor.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name))
                )
            removed["source_schemas_dropped"] = len(schemas)
    return removed


def reset_neo4j(uri: str, username: str, password: str, database: str) -> int:
    """Detach-delete every projected Resource node, in batches so memory stays bounded."""

    deleted = 0
    with GraphDatabase.driver(uri, auth=(username, password)) as driver:
        with driver.session(database=database) as session:
            while True:
                result = session.run(
                    "MATCH (n:Resource) WITH n LIMIT 10000 DETACH DELETE n RETURN count(n) AS n"
                )
                batch = result.single()["n"]
                deleted += batch
                if batch == 0:
                    break
    return deleted


def main() -> int:
    parser = argparse.ArgumentParser(prog="experiment.loader.reset")
    parser.add_argument("--dsn", default=os.environ.get("MANJU_POSTGRES_DSN"))
    parser.add_argument(
        "--keep-sources", action="store_true", help="leave the source_* schemas in place"
    )
    parser.add_argument(
        "--skip-neo4j",
        action="store_true",
        help="leave the Neo4j projection in place (it will then serve stale connections)",
    )
    args = parser.parse_args()
    if not args.dsn:
        print("error: no DSN. Pass --dsn or set MANJU_POSTGRES_DSN.", file=sys.stderr)
        return 2

    with psycopg.connect(args.dsn, autocommit=False) as connection:
        removed = reset(connection, drop_sources=not args.keep_sources)
        connection.commit()

    if not args.skip_neo4j:
        uri = os.environ.get("MANJU_NEO4J_URI", "bolt://127.0.0.1:7687")
        username = os.environ.get("MANJU_NEO4J_USERNAME", "neo4j")
        password = os.environ.get("MANJU_NEO4J_PASSWORD", "manju-dev-password")
        database = os.environ.get("MANJU_NEO4J_DATABASE", "neo4j")
        try:
            removed["neo4j.Resource nodes"] = reset_neo4j(uri, username, password, database)
        except Exception as error:  # noqa: BLE001 - reported, not fatal
            print(f"warning: could not clear Neo4j ({error})", file=sys.stderr)

    for key, value in removed.items():
        if value:
            print(f"{key:<44}{value:>8,}")
    print("reset complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
