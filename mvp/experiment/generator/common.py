"""Shared generator infrastructure: deterministic RNG, output writers, manifest, formats.

Determinism contract (decision D-11 / D-Q2):
  seed = hash(dataset, tier, spec_version) and one independent RNG stream per named purpose,
  so retuning one noise type or one table never reshuffles the others.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

# --- fixed experiment parameters -------------------------------------------------------------

HISTORY_START = date(2024, 8, 1)
HISTORY_END = date(2026, 7, 31)
AS_OF = date(2026, 8, 1)
HISTORY_DAYS = (HISTORY_END - HISTORY_START).days + 1

TIER_MULTIPLIER = {"clean": 0.25, "medium": 1.0, "nasty": 2.5}

#: Record-level defect rates at the ``medium`` tier (decisions file, table 1).
RECORD_DEFECT_RATES = {
    "conflicting_value": 0.020,
    "missing_value": 0.020,
    "dangling_fk": 0.015,
    "stale_record": 0.020,
    "plausible_wrong": 0.010,
    "junk_row": 0.010,
    "text_only_fact": 0.020,
    "format_anomaly": 0.005,
}

#: Entity-identity defect rates (decisions file, table 2). Separate denominator: per entity.
IDENTITY_DEFECT_RATES = {
    "duplicate_variant": {"bank": 0.080, "cement": 0.050},
    "id_scheme_mismatch": {"bank": 0.050, "cement": 0.050},
}

#: At most this share of rows in any single table may carry >=1 record defect.
RECORD_UNION_CAP = 0.10

#: At most this share of latent relationships may have every trace destroyed.
RECALL_FLOOR_CAP = 0.01


def seed_for(dataset: str, tier: str, spec_version: str) -> int:
    digest = hashlib.sha256(f"{dataset}|{tier}|{spec_version}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


class Streams:
    """Named, independent RNG streams derived from one root seed."""

    def __init__(self, root_seed: int) -> None:
        self._root = root_seed
        self._streams: dict[str, random.Random] = {}

    def get(self, name: str) -> random.Random:
        stream = self._streams.get(name)
        if stream is None:
            digest = hashlib.sha256(f"{self._root}|{name}".encode()).digest()
            stream = random.Random(int.from_bytes(digest[:8], "big"))
            self._streams[name] = stream
        return stream


# --- defect ledger ----------------------------------------------------------------------------


@dataclass(slots=True)
class Defect:
    """One injected defect, with the true value it replaced (D-11)."""

    table: str
    record_id: str
    field: str
    defect_type: str
    corrupted_value: Any
    true_value: Any
    note: str = ""


class DefectLedger:
    def __init__(self) -> None:
        self._defects: list[Defect] = []
        self._rows_touched: dict[str, set[str]] = {}

    def record(self, defect: Defect) -> None:
        self._defects.append(defect)
        self._rows_touched.setdefault(defect.table, set()).add(defect.record_id)

    def touched(self, table: str) -> int:
        return len(self._rows_touched.get(table, ()))

    def would_exceed_cap(self, table: str, record_id: str, table_rows: int) -> bool:
        """True when damaging this row would push the table past the 10% union cap."""

        if table_rows <= 0:
            return False
        touched = self._rows_touched.get(table, set())
        if record_id in touched:
            return False  # clustering onto an already-damaged row is free
        return (len(touched) + 1) / table_rows > RECORD_UNION_CAP

    def write(self, path: Path) -> int:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for defect in self._defects:
                handle.write(
                    json.dumps(
                        {
                            "table": defect.table,
                            "record_id": defect.record_id,
                            "field": defect.field,
                            "defect_type": defect.defect_type,
                            "corrupted_value": defect.corrupted_value,
                            "true_value": defect.true_value,
                            "note": defect.note,
                        },
                        ensure_ascii=False,
                        default=str,
                    )
                    + "\n"
                )
        return len(self._defects)

    def __len__(self) -> int:
        return len(self._defects)


# --- systemic format divergence (generated, NOT counted as defects) ---------------------------


@dataclass(frozen=True, slots=True)
class SystemFormat:
    """Each source system is internally consistent but differs from its neighbours."""

    date_format: str = "iso"  # iso | dmy | mdy | compact | dmon
    amount_unit: str = "major"  # major | minor
    name_format: str = "given_surname"  # given_surname | surname_given | slash_upper | upper
    country_format: str = "iso2"  # iso2 | iso3 | full
    null_token: str = ""

    def format_date(self, value: date | None) -> str:
        if value is None:
            return self.null_token
        if self.date_format == "dmy":
            return value.strftime("%d/%m/%Y")
        if self.date_format == "mdy":
            return value.strftime("%m/%d/%Y")
        if self.date_format == "compact":
            return value.strftime("%Y%m%d")
        if self.date_format == "dmon":
            return value.strftime("%d-%b-%Y")
        return value.isoformat()

    def format_amount(self, value: float | None, places: int = 2) -> str:
        if value is None:
            return self.null_token
        if self.amount_unit == "minor":
            return str(int(round(value * 100)))
        return f"{value:.{places}f}"

    def format_name(self, given: str, surname: str) -> str:
        if self.name_format == "surname_given":
            return f"{surname.upper()}, {given}"
        if self.name_format == "slash_upper":
            return f"{surname.upper()}/{given.upper()}"
        if self.name_format == "upper":
            return f"{given} {surname}".upper()
        return f"{given} {surname}"

    def format_country(self, iso2: str, iso3: str, full: str) -> str:
        if self.country_format == "iso3":
            return iso3
        if self.country_format == "full":
            return full
        return iso2


# --- output writing ---------------------------------------------------------------------------


class TableWriter:
    """Streaming CSV writer for one source table; counts rows and hashes content."""

    def __init__(self, root: Path, schema: str, table: str, columns: Sequence[str]) -> None:
        self.schema = schema
        self.table = table
        self.columns = list(columns)
        self.qualified = f"{schema}.{table}"
        self._path = root / "source" / f"{self.qualified}.csv"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self._path.open("w", encoding="utf-8", newline="")
        self._writer = csv.writer(self._handle, lineterminator="\n")
        self._writer.writerow(self.columns)
        self._digest = hashlib.sha256()
        self.rows = 0

    def write(self, row: Sequence[Any]) -> None:
        if len(row) != len(self.columns):
            raise ValueError(
                f"{self.qualified}: row has {len(row)} values but {len(self.columns)} columns "
                f"were declared ({', '.join(self.columns)})"
            )
        rendered = ["" if value is None else str(value) for value in row]
        self._writer.writerow(rendered)
        self._digest.update(("\x1f".join(rendered) + "\x1e").encode("utf-8"))
        self.rows += 1

    def close(self) -> tuple[str, int, str]:
        self._handle.close()
        return self.qualified, self.rows, self._digest.hexdigest()

    @property
    def path(self) -> Path:
        return self._path


class Manifest:
    def __init__(self, dataset: str, tier: str, spec_version: str, seed: int) -> None:
        self.dataset = dataset
        self.tier = tier
        self.spec_version = spec_version
        self.seed = seed
        self.tables: dict[str, dict[str, Any]] = {}
        self.counts: dict[str, int] = {}

    def add_table(self, qualified: str, rows: int, checksum: str) -> None:
        self.tables[qualified] = {"rows": rows, "sha256": checksum}

    def add_count(self, name: str, value: int) -> None:
        self.counts[name] = value

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "dataset": self.dataset,
            "tier": self.tier,
            "spec_version": self.spec_version,
            "seed": self.seed,
            "history_start": HISTORY_START.isoformat(),
            "history_end": HISTORY_END.isoformat(),
            "as_of": AS_OF.isoformat(),
            "counts": self.counts,
            "total_source_rows": sum(t["rows"] for t in self.tables.values()),
            "tables": dict(sorted(self.tables.items())),
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


# --- entity-layer accumulation ----------------------------------------------------------------


@dataclass(slots=True)
class EntityRecord:
    """One Manju Entity plus its property values."""

    resource_id: str
    topic_id: str
    name: str
    description: str = ""
    properties: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TopicSpec:
    resource_id: str
    name: str
    description: str
    namespace: str
    properties: tuple[tuple[str, str], ...]  # (property_name, property_kind)
    parent_topic_id: str | None = None


@dataclass(slots=True)
class ProjectSpec:
    resource_id: str
    name: str
    description: str
    parent_project_id: str | None = None


# --- sealed reference graph -------------------------------------------------------------------


@dataclass(slots=True)
class LatentRelationship:
    """A relationship the generator planted evidence for. SEALED — see E-Q2."""

    source_resource_id: str
    target_resource_id: str
    relation: str
    evidence: list[str]
    text_only: bool = False
    destroyed: bool = False


class SealedReference:
    """Written to out/<dataset>/_sealed/. Neither team may read this (E-Q2)."""

    BANNER = (
        "SEALED REFERENCE GRAPH - DO NOT OPEN.\n"
        "This file exists only for post-hoc analysis after human scoring is complete (E-Q2).\n"
        "Reading it, training on it, or diffing against it during development invalidates the\n"
        "result of the approach that did so. Both methods are required to discover relationships\n"
        "from the raw data alone.\n"
    )

    def __init__(self) -> None:
        self.relationships: list[LatentRelationship] = []
        self._index: dict[tuple[str, str, str], LatentRelationship] = {}

    def add(self, relationship: LatentRelationship) -> None:
        """Idempotent on (source, target, relation) — repeated evidence merges into one edge.

        Source rows attest the same relationship many times over (a driver appears on hundreds of
        roster rows), but that is one relationship supported by many pieces of evidence, not many
        relationships.
        """

        key = (
            relationship.source_resource_id,
            relationship.target_resource_id,
            relationship.relation,
        )
        existing = self._index.get(key)
        if existing is None:
            self._index[key] = relationship
            self.relationships.append(relationship)
            return
        for item in relationship.evidence:
            if item not in existing.evidence:
                existing.evidence.append(item)
        existing.text_only = existing.text_only and relationship.text_only

    def write(self, root: Path) -> dict[str, int]:
        sealed = root / "_sealed"
        sealed.mkdir(parents=True, exist_ok=True)
        (sealed / "DO_NOT_OPEN.txt").write_text(self.BANNER, encoding="utf-8")
        path = sealed / "reference_graph.jsonl"
        by_relation: dict[str, int] = {}
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for item in self.relationships:
                by_relation[item.relation] = by_relation.get(item.relation, 0) + 1
                handle.write(
                    json.dumps(
                        {
                            "source_resource_id": item.source_resource_id,
                            "target_resource_id": item.target_resource_id,
                            "relation": item.relation,
                            "evidence": item.evidence,
                            "text_only": item.text_only,
                            "destroyed": item.destroyed,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return by_relation


# --- small helpers ----------------------------------------------------------------------------


def daterange(start: date = HISTORY_START, end: date = HISTORY_END) -> Iterator[date]:
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def business_days(start: date = HISTORY_START, end: date = HISTORY_END) -> Iterator[date]:
    for value in daterange(start, end):
        if value.weekday() < 5:
            yield value


def random_date(rng: random.Random, start: date = HISTORY_START, end: date = HISTORY_END) -> date:
    return start + timedelta(days=rng.randrange((end - start).days + 1))


def random_ts(rng: random.Random, day: date) -> datetime:
    return datetime(
        day.year, day.month, day.day, rng.randrange(24), rng.randrange(60), rng.randrange(60)
    )


def chunked(items: Sequence[Any], size: int) -> Iterator[Sequence[Any]]:
    for index in range(0, len(items), size):
        yield items[index : index + size]
