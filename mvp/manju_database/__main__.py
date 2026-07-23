"""Small database lifecycle CLI used by local development and deployment probes."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path

from neo4j.exceptions import DriverError, Neo4jError
from psycopg import Error as PsycopgError
from pymongo.errors import PyMongoError

from manju_backend.ports.object_store import ObjectStoreUnavailable
from manju_database.config import (
    DatabaseConfigError,
    load_mongodb_settings,
    load_neo4j_settings,
    load_postgresql_settings,
    load_s3_settings,
)
from manju_database.mongodb import MongoRuntime
from manju_database.neo4j.runtime import Neo4jRuntime
from manju_database.neo4j.schema import Neo4jSchemaInspection, Neo4jSchemaManager
from manju_database.postgresql.runtime import PostgresqlRuntime
from manju_database.postgresql.schema import (
    PostgresqlSchemaInspection,
    PostgresqlSchemaManager,
)
from manju_database.s3 import S3Runtime


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    arguments = parser.parse_args(argv)
    if (
        arguments.database == "neo4j"
        and arguments.command in {"migrate", "rebuild-vector-index"}
        and arguments.vector_dimensions is None
    ):
        parser.error(f"{arguments.command} requires --vector-dimensions")
    if arguments.database == "postgresql" and arguments.command == "rebuild-vector-index":
        parser.error("rebuild-vector-index is available only for neo4j")
    if arguments.database in {"mongodb", "s3"} and arguments.command != "check":
        parser.error(f"{arguments.database} currently supports only the check command")

    role = arguments.role
    if role is None:
        role = {
            "neo4j": "connection_graph",
            "postgresql": "resource_registry",
            "mongodb": "document_store",
            "s3": "object_store",
        }[arguments.database]

    try:
        if arguments.database == "neo4j":
            return asyncio.run(
                _run_neo4j(
                    arguments.config,
                    role=role,
                    command=arguments.command,
                    vector_dimensions=arguments.vector_dimensions,
                    index_timeout_seconds=arguments.index_timeout_seconds,
                )
            )
        if arguments.database == "postgresql":
            return asyncio.run(
                _run_postgresql(
                    arguments.config,
                    role=role,
                    command=arguments.command,
                )
            )
        if arguments.database == "mongodb":
            return asyncio.run(_run_mongodb(arguments.config, role=role))
        return asyncio.run(_run_s3(arguments.config, role=role))
    except PyMongoError as error:
        # Driver messages may contain a full URI. Keep credentials out of probes.
        parser.exit(1, f"{arguments.database} check failed: {type(error).__name__}\n")
    except (
        DatabaseConfigError,
        DriverError,
        Neo4jError,
        PsycopgError,
        ObjectStoreUnavailable,
        OSError,
        RuntimeError,
        ValueError,
    ) as error:
        parser.exit(1, f"{arguments.database} check failed: {error}\n")


async def _run_neo4j(
    config_path: Path,
    *,
    role: str,
    command: str,
    vector_dimensions: int | None,
    index_timeout_seconds: int,
) -> int:
    settings = load_neo4j_settings(config_path, role=role)
    inspection: Neo4jSchemaInspection | None = None
    async with Neo4jRuntime(settings) as runtime:
        health = await runtime.health()
        if command == "migrate":
            if vector_dimensions is None:  # guarded by argparse; keeps this callable safe
                raise ValueError("migrate requires vector_dimensions")
            schema = Neo4jSchemaManager(runtime, vector_dimensions=vector_dimensions)
            await schema.migrate()
            inspection = await schema.await_indexes_online(timeout_seconds=index_timeout_seconds)
        elif command == "rebuild-vector-index":
            if vector_dimensions is None:
                raise ValueError("rebuild-vector-index requires vector_dimensions")
            schema = Neo4jSchemaManager(runtime, vector_dimensions=vector_dimensions)
            await schema.rebuild_resource_vector_index()
            inspection = await schema.await_indexes_online(timeout_seconds=index_timeout_seconds)

    print(
        "Neo4j ready: "
        f"database={health.database} "
        f"server={health.server_agent} "
        f"address={health.address}"
    )
    if inspection is not None:
        print(
            "Neo4j schema ready: "
            f"version={inspection.schema_version} "
            f"constraints={len(inspection.constraints)} "
            f"indexes={len(inspection.indexes)}"
        )
    return 0


async def _run_postgresql(
    config_path: Path,
    *,
    role: str,
    command: str,
) -> int:
    settings = load_postgresql_settings(config_path, role=role)
    inspection: PostgresqlSchemaInspection | None = None
    async with PostgresqlRuntime(settings) as runtime:
        health = await runtime.health()
        if command == "migrate":
            schema = PostgresqlSchemaManager(runtime)
            await schema.migrate()
            inspection = await schema.verify()

    print(
        "PostgreSQL ready: "
        f"database={health.database} "
        f"server={health.server_version} "
        f"address={health.address}"
    )
    if inspection is not None:
        print(
            "PostgreSQL schema ready: "
            f"version={inspection.schema_version} "
            f"tables={len(inspection.tables)} "
            f"indexes={len(inspection.indexes)}"
        )
    return 0


async def _run_mongodb(config_path: Path, *, role: str) -> int:
    settings = load_mongodb_settings(config_path, role=role)
    async with MongoRuntime(settings) as runtime:
        health = await runtime.health()

    print(f"MongoDB ready: database={health.database}")
    return 0


async def _run_s3(config_path: Path, *, role: str) -> int:
    settings = load_s3_settings(config_path, role=role)
    async with S3Runtime(settings) as runtime:
        health = await runtime.health()

    print(
        f"S3-compatible object storage ready: endpoint={health.endpoint_url} bucket={health.bucket}"
    )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m manju_database")
    parser.add_argument(
        "command",
        choices=("check", "migrate", "rebuild-vector-index"),
        default="check",
        nargs="?",
        help=(
            "check connectivity, migrate schema, or explicitly rebuild Neo4j's "
            "Resource vector index"
        ),
    )
    parser.add_argument(
        "--database",
        choices=("neo4j", "postgresql", "mongodb", "s3"),
        default="neo4j",
        help="database adapter to check or migrate (default: neo4j)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="TOML database configuration path",
    )
    parser.add_argument(
        "--role",
        default=None,
        help="configured capability role (defaults by selected database)",
    )
    parser.add_argument(
        "--vector-dimensions",
        type=int,
        help="embedding dimensions used when creating the Resource vector index",
    )
    parser.add_argument(
        "--index-timeout-seconds",
        type=int,
        default=300,
        help="maximum time to wait for Neo4j indexes during migration",
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(main())
