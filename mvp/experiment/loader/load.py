"""Bulk loader: generated dataset -> PostgreSQL (decision D-16).

Loads in three parts:

1. ``source_*`` schemas — the raw client systems, created from the generated CSV headers and
   filled with COPY. Read-only to both teams (D-Q1).
2. The Manju entity layer — projects, topics, TopicTemplates, entities and property values.
   Written straight into ``manju`` / ``topic_data`` rather than through the HTTP API, because
   the API path costs one round trip and one LLM call per resource (D-16, F-Q3).
3. ``experiment`` schema — the proposal and verdict tables the review harness needs (F-Q1).

Business connections are deliberately **not** loaded: the starting state has none (F-Q2).
Semantic cards and embeddings are **not** generated here either — each approach runs the
semantic pipeline itself if its method needs it, and pays for it (F-Q3).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

SOURCE_TEXT_COLUMNS = True  # every source column lands as text: raw systems are dirty by design

_KIND_TO_SQL = {
    "text": "text",
    "integer": "bigint",
    "decimal": "numeric",
    "boolean": "boolean",
    "date": "date",
    "datetime": "timestamptz",
}


# --- schema for the review harness (F-Q1) -----------------------------------------------------

EXPERIMENT_DDL = (
    "CREATE SCHEMA IF NOT EXISTS experiment",
    """
    CREATE TABLE IF NOT EXISTS experiment.connection_proposal (
        proposal_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        approach text NOT NULL CHECK (approach IN ('algo-catalog', 'llm-native')),
        dataset text NOT NULL,
        run_label text NOT NULL DEFAULT '',
        source_resource_id text NOT NULL,
        target_resource_id text NOT NULL,
        relation text NOT NULL,
        confidence numeric,
        rationale text NOT NULL DEFAULT '',
        evidence jsonb NOT NULL DEFAULT '[]'::jsonb,
        payload jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        UNIQUE (approach, dataset, run_label, source_resource_id, target_resource_id, relation)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS connection_proposal_lookup
        ON experiment.connection_proposal (dataset, approach, relation)
    """,
    """
    CREATE TABLE IF NOT EXISTS experiment.review_verdict (
        verdict_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        reviewer text NOT NULL,
        dataset text NOT NULL,
        mode text NOT NULL CHECK (mode IN ('holistic', 'sampled_edge', 'probe_question')),
        approach text CHECK (approach IN ('algo-catalog', 'llm-native')),
        target_ref text NOT NULL DEFAULT '',
        score numeric,
        winner text CHECK (winner IN ('algo-catalog', 'llm-native', 'tie', 'neither')),
        reason text NOT NULL DEFAULT '',
        created_at timestamptz NOT NULL DEFAULT statement_timestamp()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS experiment.run_cost (
        run_cost_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        approach text NOT NULL CHECK (approach IN ('algo-catalog', 'llm-native')),
        dataset text NOT NULL,
        run_label text NOT NULL DEFAULT '',
        model text NOT NULL DEFAULT '',
        input_tokens bigint NOT NULL DEFAULT 0,
        output_tokens bigint NOT NULL DEFAULT 0,
        currency text NOT NULL DEFAULT 'USD',
        cost_amount numeric NOT NULL DEFAULT 0,
        wall_clock_seconds numeric,
        declared_done_at timestamptz,
        notes text NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS experiment.dataset_manifest (
        dataset text PRIMARY KEY,
        tier text NOT NULL,
        spec_version text NOT NULL,
        seed numeric NOT NULL,
        as_of date NOT NULL,
        loaded_at timestamptz NOT NULL DEFAULT statement_timestamp(),
        manifest jsonb NOT NULL
    )
    """,
)


def physical_table(topic_resource_id: str) -> str:
    """`topic_<32 hex>` — the only shape manju_database accepts (domain_model._PHYSICAL_TABLE).

    Derived from the topic id so it is stable across reloads and reproducible by hand.
    """

    return "topic_" + hashlib.sha256(topic_resource_id.encode("utf-8")).hexdigest()[:32]


def physical_column(index: int) -> str:
    """`p_NNNN` — the only shape manju_database accepts (domain_model._PHYSICAL_COLUMN)."""

    return f"p_{index:04d}"


def _label_for(key: str) -> str:
    """Human label for a property key: `valuation_amount` -> `Valuation amount`."""

    text = key.replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else key


class Loader:
    def __init__(self, connection: psycopg.Connection, root: Path, dataset: str) -> None:
        self.connection = connection
        self.root = root
        self.dataset = dataset
        self.manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))

    # -- part 1: raw source systems ------------------------------------------------------------

    def source_schema(self, schema: str) -> str:
        """Namespace each source schema by dataset.

        Both scenarios model an HR system, so both emit a ``source_hr`` schema with overlapping
        table names. Loading them into one database without namespacing means the second load
        silently drops the first one's tables.
        """

        return schema.replace("source_", f"source_{self.dataset}_", 1)

    def load_sources(self) -> dict[str, int]:
        loaded: dict[str, int] = {}
        files = sorted((self.root / "source").glob("*.csv"))
        for path in files:
            raw_schema, table = path.stem.split(".", 1)
            schema = self.source_schema(raw_schema)
            with path.open("r", encoding="utf-8", newline="") as handle:
                columns = next(csv.reader(handle))
            self._create_source_table(schema, table, columns)
            loaded[f"{schema}.{table}"] = self._copy_csv(schema, table, columns, path)
        return loaded

    def _create_source_table(self, schema: str, table: str, columns: list[str]) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
            cursor.execute(
                sql.SQL("DROP TABLE IF EXISTS {}.{}").format(
                    sql.Identifier(schema), sql.Identifier(table)
                )
            )
            definitions = sql.SQL(", ").join(
                sql.SQL("{} text").format(sql.Identifier(column)) for column in columns
            )
            cursor.execute(
                sql.SQL("CREATE TABLE {}.{} ({})").format(
                    sql.Identifier(schema), sql.Identifier(table), definitions
                )
            )

    def _copy_csv(self, schema: str, table: str, columns: list[str], path: Path) -> int:
        statement = sql.SQL("COPY {}.{} ({}) FROM STDIN WITH (FORMAT csv, HEADER true)").format(
            sql.Identifier(schema),
            sql.Identifier(table),
            sql.SQL(", ").join(sql.Identifier(column) for column in columns),
        )
        with self.connection.cursor() as cursor:
            with cursor.copy(statement) as copy, path.open("rb") as handle:
                while chunk := handle.read(1 << 20):
                    copy.write(chunk)
            # rowcount is only populated once the COPY context has closed
            return max(cursor.rowcount, 0)

    # -- part 2: the Manju entity layer --------------------------------------------------------

    def load_entity_layer(self) -> dict[str, int]:
        model = json.loads((self.root / "entities" / "model.json").read_text(encoding="utf-8"))
        counts = {
            "projects": self._load_projects(model["projects"]),
            "topic_templates": self._load_templates(model["topics"]),
            "topics": self._load_topics(model["topics"]),
            "entities": self._load_entities(),
            "property_rows": self._load_properties(model["topics"]),
        }
        return counts

    def _insert_resource(
        self,
        cursor: psycopg.Cursor,
        resource_id: str,
        resource_type: str,
        name: str,
        description: str,
    ) -> None:
        cursor.execute(
            """
            INSERT INTO manju.resources
                (resource_id, resource_type, name, description, status, source_version)
            VALUES (%s, %s, %s, %s, 'active', 1)
            ON CONFLICT (resource_id) DO UPDATE
                SET name = EXCLUDED.name, description = EXCLUDED.description
            """,
            (resource_id, resource_type, name, description),
        )

    def _load_projects(self, projects: list[dict[str, Any]]) -> int:
        with self.connection.cursor() as cursor:
            for project in projects:
                self._insert_resource(
                    cursor,
                    project["resource_id"],
                    "project",
                    project["name"],
                    project["description"],
                )
            for project in projects:
                cursor.execute(
                    """
                    INSERT INTO manju.projects (resource_id, parent_project_resource_id)
                    VALUES (%s, %s)
                    ON CONFLICT (resource_id) DO UPDATE
                        SET parent_project_resource_id = EXCLUDED.parent_project_resource_id
                    """,
                    (project["resource_id"], project["parent_project_resource_id"]),
                )
        return len(projects)

    def _load_templates(self, topics: list[dict[str, Any]]) -> int:
        """Register one TopicTemplate definition version per topic.

        The spec shape and its content hash mirror what the modeling API would have written, so
        the product's own readers accept these rows.
        """

        with self.connection.cursor() as cursor:
            for topic in topics:
                template_id = topic["template_resource_id"]
                # Shape and key order must match manju_database.postgresql.definition_model
                # ._canonical_spec_json exactly, or the product's own reader rejects the row.
                spec = {
                    "storage_kind": "sql",
                    "properties": [
                        {
                            "key": prop["name"],
                            "label": _label_for(prop["name"]),
                            "kind": prop["kind"],
                            "required": prop["required"],
                        }
                        for prop in topic["properties"]
                    ],
                }
                spec_json = json.dumps(
                    spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                )
                content_hash = hashlib.sha256(spec_json.encode("utf-8")).hexdigest()
                self._insert_resource(
                    cursor,
                    template_id,
                    "topic_template",
                    f"{topic['name']} Template",
                    f"Template for {topic['name']}",
                )
                cursor.execute(
                    """
                    INSERT INTO manju.definition_versions
                        (resource_id, version, spec, content_hash)
                    VALUES (%s, 1, %s::jsonb, %s)
                    ON CONFLICT (resource_id, version) DO UPDATE
                        SET spec = EXCLUDED.spec, content_hash = EXCLUDED.content_hash
                    """,
                    (template_id, spec_json, content_hash),
                )
        return len(topics)

    def _load_topics(self, topics: list[dict[str, Any]]) -> int:
        with self.connection.cursor() as cursor:
            for topic in topics:
                self._insert_resource(
                    cursor, topic["resource_id"], "topic", topic["name"], topic["description"]
                )
            for topic in topics:
                cursor.execute(
                    """
                    INSERT INTO manju.topics (resource_id, parent_topic_resource_id,
                        topic_template_resource_id, topic_template_version)
                    VALUES (%s, %s, %s, 1)
                    ON CONFLICT (resource_id) DO UPDATE
                        SET parent_topic_resource_id = EXCLUDED.parent_topic_resource_id
                    """,
                    (
                        topic["resource_id"],
                        topic["parent_topic_resource_id"],
                        topic["template_resource_id"],
                    ),
                )
                # physical storage binding: one table per topic in topic_data
                # domain_model._decode_physical_columns expects a LIST of
                # {property_key, column_name} objects, not a mapping.
                configuration = json.dumps(
                    {
                        "property_columns": [
                            {
                                "property_key": prop["name"],
                                "column_name": physical_column(index),
                            }
                            for index, prop in enumerate(topic["properties"], start=1)
                        ]
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                )
                cursor.execute(
                    """
                    INSERT INTO manju.topic_storage_bindings
                        (topic_resource_id, storage_kind, connection_role, namespace,
                         configuration)
                    VALUES (%s, 'sql', 'property_store', %s, %s::jsonb)
                    ON CONFLICT (topic_resource_id) DO UPDATE
                        SET namespace = EXCLUDED.namespace,
                            configuration = EXCLUDED.configuration
                    """,
                    (
                        topic["resource_id"],
                        physical_table(topic["resource_id"]),
                        configuration,
                    ),
                )
                self._create_topic_table(cursor, topic)
        return len(topics)

    def _create_topic_table(self, cursor: psycopg.Cursor, topic: dict[str, Any]) -> None:
        cursor.execute("CREATE SCHEMA IF NOT EXISTS topic_data")
        definitions = [
            sql.SQL(
                "resource_id text PRIMARY KEY REFERENCES manju.resources(resource_id) "
                "ON DELETE CASCADE"
            )
        ]
        for index, prop in enumerate(topic["properties"], start=1):
            definitions.append(
                sql.SQL("{} {}").format(
                    sql.Identifier(physical_column(index)),
                    sql.SQL(_KIND_TO_SQL[prop["kind"]]),
                )
            )
        table = physical_table(topic["resource_id"])
        cursor.execute(sql.SQL("DROP TABLE IF EXISTS topic_data.{}").format(sql.Identifier(table)))
        cursor.execute(
            sql.SQL("CREATE TABLE topic_data.{} ({})").format(
                sql.Identifier(table), sql.SQL(", ").join(definitions)
            )
        )

    def _load_entities(self) -> int:
        path = self.root / "entities" / "entities.csv"
        rows = 0
        with self.connection.cursor() as cursor:
            cursor.execute(
                "CREATE TEMP TABLE _entity_stage (resource_id text, owning_topic_resource_id text,"
                " name text, description text) ON COMMIT DROP"
            )
            statement = (
                "COPY _entity_stage (resource_id, owning_topic_resource_id, name, description) "
                "FROM STDIN WITH (FORMAT csv, HEADER true)"
            )
            with cursor.copy(statement) as copy, path.open("rb") as handle:
                while chunk := handle.read(1 << 20):
                    copy.write(chunk)
            cursor.execute(
                """
                INSERT INTO manju.resources
                    (resource_id, resource_type, name, description, status, source_version)
                SELECT resource_id, 'entity', name, description, 'active', 1 FROM _entity_stage
                ON CONFLICT (resource_id) DO NOTHING
                """
            )
            cursor.execute(
                """
                INSERT INTO manju.entities (resource_id, owning_topic_resource_id)
                SELECT resource_id, owning_topic_resource_id FROM _entity_stage
                ON CONFLICT (resource_id) DO NOTHING
                """
            )
            rows = cursor.rowcount
        return max(rows, 0)

    def _load_properties(self, topics: list[dict[str, Any]]) -> int:
        total = 0
        for topic in topics:
            path = self.root / "entities" / f"topic.{topic['namespace']}.csv"
            if not path.exists():
                continue
            with path.open("r", encoding="utf-8", newline="") as handle:
                headers = next(csv.reader(handle))
            # the CSV carries readable property names; the physical table uses p_NNNN in
            # template order, so translate the header row rather than trusting position
            order = {prop["name"]: index for index, prop in enumerate(topic["properties"], 1)}
            columns = [
                "resource_id" if header == "resource_id" else physical_column(order[header])
                for header in headers
            ]
            statement = sql.SQL(
                "COPY topic_data.{} ({}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')"
            ).format(
                sql.Identifier(physical_table(topic["resource_id"])),
                sql.SQL(", ").join(sql.Identifier(column) for column in columns),
            )
            with self.connection.cursor() as cursor:
                with cursor.copy(statement) as copy, path.open("rb") as handle:
                    while chunk := handle.read(1 << 20):
                        copy.write(chunk)
                total += max(cursor.rowcount, 0)
        return total

    # -- part 3: harness + manifest -------------------------------------------------------------

    def create_experiment_schema(self) -> None:
        with self.connection.cursor() as cursor:
            for statement in EXPERIMENT_DDL:
                cursor.execute(statement)

    def record_manifest(self) -> None:
        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO experiment.dataset_manifest
                    (dataset, tier, spec_version, seed, as_of, manifest)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (dataset) DO UPDATE
                    SET tier = EXCLUDED.tier, spec_version = EXCLUDED.spec_version,
                        seed = EXCLUDED.seed, as_of = EXCLUDED.as_of,
                        manifest = EXCLUDED.manifest, loaded_at = statement_timestamp()
                """,
                (
                    self.manifest["dataset"],
                    self.manifest["tier"],
                    self.manifest["spec_version"],
                    self.manifest["seed"],
                    self.manifest["as_of"],
                    json.dumps(self.manifest),
                ),
            )

    def _topic_ids(self) -> list[str]:
        model = json.loads((self.root / "entities" / "model.json").read_text(encoding="utf-8"))
        return [topic["resource_id"] for topic in model["topics"]]

    def verify(self) -> dict[str, int]:
        """Confirm the hand-off state: entities present, zero business connections (F-Q2)."""

        with self.connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT count(*) FROM manju.entities
                WHERE owning_topic_resource_id = ANY(%s)
                """,
                (self._topic_ids(),),
            )
            entities = cursor.fetchone()[0]
            cursor.execute("SELECT count(*) FROM manju.connections")
            connections = cursor.fetchone()[0]
            cursor.execute(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema LIKE %s",
                (f"source_{self.dataset}_%",),
            )
            source_tables = cursor.fetchone()[0]
        return {
            "entities": entities,
            "connections": connections,
            "source_tables": source_tables,
        }


def main() -> int:
    parser = argparse.ArgumentParser(prog="experiment.loader")
    parser.add_argument("dataset", choices=("cement", "bank"))
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument(
        "--dsn",
        default=os.environ.get("MANJU_POSTGRES_DSN"),
        help="PostgreSQL DSN; defaults to $MANJU_POSTGRES_DSN",
    )
    parser.add_argument("--skip-sources", action="store_true")
    args = parser.parse_args()

    if not args.dsn:
        print("error: no DSN. Pass --dsn or set MANJU_POSTGRES_DSN.", file=sys.stderr)
        return 2

    root = args.root or Path(__file__).resolve().parents[1] / "out" / args.dataset
    if not (root / "manifest.json").exists():
        print(f"error: no generated dataset at {root}", file=sys.stderr)
        return 2

    started = datetime.now(UTC)
    with psycopg.connect(args.dsn, autocommit=False) as connection:
        loader = Loader(connection, root, args.dataset)
        loader.create_experiment_schema()
        if not args.skip_sources:
            sources = loader.load_sources()
            print(f"source tables loaded : {len(sources)}")
            print(f"source rows loaded   : {sum(sources.values()):,}")
        counts = loader.load_entity_layer()
        for key, value in counts.items():
            print(f"{key:<21}: {value:,}")
        loader.record_manifest()
        connection.commit()
        state = loader.verify()

    print("--- hand-off state ---")
    for key, value in state.items():
        print(f"{key:<21}: {value:,}")
    if state["connections"] != 0:
        print("WARNING: business connections present; expected zero (F-Q2)", file=sys.stderr)
    print(f"elapsed              : {(datetime.now(UTC) - started).total_seconds():.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
