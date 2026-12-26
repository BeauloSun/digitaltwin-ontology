"""Opt-in links for the local demo. The experiment loader itself stays edge-free."""

import argparse
import csv
import json
import os
import re
from pathlib import Path

import psycopg

from experiment.loader.demo_bank import bank_edges
from experiment.loader.demo_cement import cement_edges
from manju_backend.ports import ConnectionTypeStructure, connection_type_spec_for_structure
from manju_database.postgresql.definition_model import _canonical_spec_json, _content_hash

BUILDERS = {"cement": cement_edges, "bank": bank_edges}
MEMBERSHIP = "Member of"


def build_edges(root: Path, dataset: str) -> list[tuple[str, str, str]]:
    """Read only the public generated records and reject cross-scenario links."""
    directory = root / "entities"
    model = json.loads((directory / "model.json").read_text(encoding="utf-8"))
    if model["dataset"] != dataset:
        raise ValueError("Wrong scenario directory")
    projects = {p["resource_id"] for p in model["projects"]}
    topics = {t["resource_id"]: [] for t in model["topics"]}
    props = {}
    with (directory / "entities.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            entity = row["resource_id"]
            topics[row["owning_topic_resource_id"]].append(entity)
            props[entity] = row
    for topic in model["topics"]:
        topics[topic["resource_id"]].sort()
        path = directory / f"topic.{topic['namespace']}.csv"
        with path.open(encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                props[row["resource_id"]].update(row)

    edges = sorted(set(BUILDERS[dataset](topics, props, root / "source")))
    for a, relation, b in edges:
        if a not in props or a == b or b not in (projects if relation == MEMBERSHIP else props):
            raise ValueError(f"Invalid {dataset} endpoints: {a}, {relation}, {b}")
    if {a for a, r, _ in edges if r == MEMBERSHIP} != set(props):
        raise ValueError(f"Some {dataset} entities would have no project")
    return edges


def register_type(db: psycopg.Connection, relation: str) -> str:
    type_id = "ct-demo-" + re.sub("[^a-z0-9]+", "-", relation.lower())
    structure = (
        ConnectionTypeStructure.DIRECTED_ENTITY_TO_PROJECT
        if relation == MEMBERSHIP
        else ConnectionTypeStructure.DIRECTED_ENTITY_TO_ENTITY
    )
    spec = _canonical_spec_json(connection_type_spec_for_structure(structure))
    digest = _content_hash(spec)
    created = db.execute(
        """INSERT INTO manju.resources
           (resource_id, resource_type, name, description, status, source_version)
           VALUES (%s, 'connection_type', %s, 'Simulated demo relationship', 'active', 1)
           ON CONFLICT DO NOTHING RETURNING resource_id""",
        (type_id, relation),
    ).fetchone()
    if created:
        db.execute(
            """INSERT INTO manju.definition_versions (resource_id, version, spec, content_hash)
               VALUES (%s, 1, %s::jsonb, %s)""",
            (type_id, spec, digest),
        )
    elif not db.execute(
        """SELECT 1 FROM manju.resources r JOIN manju.definition_versions d USING (resource_id)
           WHERE r.resource_id=%s AND r.name=%s AND r.resource_type='connection_type'
           AND r.status='active' AND r.source_version=d.version AND d.content_hash=%s""",
        (type_id, relation, digest),
    ).fetchone():
        raise ValueError(f"Existing connection type conflicts with {type_id}")
    return type_id


def seed(db: psycopg.Connection, root: Path, dataset: str) -> int:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    row = db.execute(
        "SELECT manifest FROM experiment.dataset_manifest WHERE dataset=%s", (dataset,)
    ).fetchone()
    if not row or row[0] != manifest:
        raise ValueError(f"Load the matching {dataset} experiment before adding demo links")

    edges = build_edges(root, dataset)
    types = {name: register_type(db, name) for name in sorted({r for _, r, _ in edges})}
    # The bulk loader bypasses the modeling API. Queue resource identities too,
    # so the normal worker can project a freshly loaded workspace without AI calls.
    ids = {a for a, _, _ in edges} | {b for _, _, b in edges} | set(types.values())
    model = json.loads((root / "entities/model.json").read_text(encoding="utf-8"))
    for topic in model["topics"]:
        ids.update((topic["resource_id"], topic["template_resource_id"]))
    db.execute(
        """INSERT INTO manju.resource_projection_outbox
           (resource_id, source_version, event_type, payload)
           SELECT resource_id, source_version, 'upsert',
                  jsonb_build_object('resource_type', resource_type, 'name', name,
                                     'description', description, 'status', status,
                                     'reason', 'demo_connections')
           FROM manju.resources WHERE resource_id=ANY(%s)
           ON CONFLICT (resource_id, source_version, event_type) DO NOTHING""",
        (sorted(ids),),
    )
    # Match the authority + outbox transaction used by PostgresqlConnectionCommands.
    # Never reactivate a key the user has explicitly removed or touch existing edges.
    db.execute("CREATE TEMP TABLE demo_links (src text, kind text, dst text) ON COMMIT DROP")
    with db.cursor() as cursor, cursor.copy("COPY demo_links FROM STDIN") as copy:
        for a, relation, b in edges:
            copy.write_row((a, types[relation], b))
    changed = db.execute(
        """WITH added AS (
               INSERT INTO manju.connections
                   (source_resource_id, connection_type_resource_id, target_resource_id,
                    state, authority_revision)
               SELECT src, kind, dst, 'active', 1 FROM demo_links
               ON CONFLICT DO NOTHING
               RETURNING source_resource_id, connection_type_resource_id, target_resource_id,
                         authority_revision
           )
           INSERT INTO manju.connection_projection_outbox
               (source_resource_id, connection_type_resource_id, target_resource_id,
                authority_revision)
           SELECT * FROM added"""
    ).rowcount
    db.execute("DROP TABLE pg_temp.demo_links")
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=(*BUILDERS, "both"))
    parser.add_argument("--dsn", default=os.environ.get("MANJU_POSTGRES_DSN"))
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "out")
    args = parser.parse_args()
    if not args.dsn:
        parser.error("Pass --dsn or set MANJU_POSTGRES_DSN")
    datasets = list(BUILDERS) if args.dataset == "both" else [args.dataset]
    with psycopg.connect(args.dsn) as db:
        changes = {ds: seed(db, args.out / ds, ds) for ds in datasets}
    for ds, count in changes.items():
        print(f"{ds}: added {count:,} demo links")


if __name__ == "__main__":
    main()
