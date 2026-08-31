"""The corruption engine — the ten defect types from decision D-11.

Two separate denominators (decisions file, section 3):
  * record defects   -> capped at a 10% union of rows per table, clustering allowed
  * identity defects -> measured per entity, so duplicates can run hotter
"""

from __future__ import annotations

import hashlib
import random
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .common import (
    IDENTITY_DEFECT_RATES,
    RECORD_DEFECT_RATES,
    RECORD_UNION_CAP,
    TIER_MULTIPLIER,
    Defect,
    DefectLedger,
    Streams,
)

MISSING_TOKENS = ("", "N/A", "UNKNOWN", "-", "NULL", "n/a")

JUNK_NAMES = (
    "TEST CUSTOMER 01",
    "zzz_delete_me",
    "DO NOT USE - migration",
    "TEMP ROW (dba)",
    "test test",
    "MIGRATION PLACEHOLDER",
    "XXX TEST XXX",
)

JUNK_DATE = date(1900, 1, 1)

#: Character confusions typical of OCR and of hurried manual re-keying.
_TYPO_CONFUSIONS = {
    "0": "O",
    "O": "0",
    "1": "l",
    "l": "1",
    "5": "S",
    "S": "5",
    "8": "B",
    "B": "8",
    "rn": "m",
    "m": "rn",
    "cl": "d",
}

_CORP_SUFFIXES = (
    ("Corporation", "Corp"),
    ("Corp", "Corporation"),
    ("Limited", "Ltd"),
    ("Ltd", "Limited"),
    ("Incorporated", "Inc"),
    ("Inc", "Incorporated"),
    ("Company", "Co"),
    ("Co", "Company"),
    ("Holdings", "Hldgs"),
    ("International", "Intl"),
    ("and", "&"),
    ("&", "and"),
)


@dataclass(slots=True)
class NoiseConfig:
    dataset: str
    tier: str = "medium"

    @property
    def multiplier(self) -> float:
        return TIER_MULTIPLIER[self.tier]

    def record_rate(self, defect_type: str) -> float:
        return min(1.0, RECORD_DEFECT_RATES[defect_type] * self.multiplier)

    def identity_rate(self, defect_type: str) -> float:
        return min(1.0, IDENTITY_DEFECT_RATES[defect_type][self.dataset] * self.multiplier)


class Noise:
    """Applies defects to values and records every one of them in the ledger."""

    def __init__(self, config: NoiseConfig, streams: Streams, ledger: DefectLedger) -> None:
        self.config = config
        self.streams = streams
        self.ledger = ledger
        self._salt = f"{config.dataset}|{config.tier}"

    # -- gate ---------------------------------------------------------------------------------

    def hits(self, defect_type: str, table: str, record_id: str, table_rows: int) -> bool:
        """Decide whether this defect fires.

        The union cap is enforced by **pre-selecting** a deterministic random subset of rows that
        are eligible to be damaged at all, rather than by damaging rows first-come-first-served
        until the cap is reached. Greedy capping would concentrate every defect in the first N
        rows of each table, which is both unrealistic and trivially detectable.

        Within an eligible row each defect type fires at ``base_rate / RECORD_UNION_CAP``, so the
        unconditional per-type rate still comes out at the settled figure (2% missing values, and
        so on) while the union stays inside the cap and defects cluster onto the same rows — the
        "one bad migration batch damaged these records" pattern from the decisions file.
        """

        if not self._eligible(table, record_id):
            return False
        conditional = min(1.0, RECORD_DEFECT_RATES[defect_type] / RECORD_UNION_CAP)
        rng = self.streams.get(f"noise:{defect_type}:{table}")
        return rng.random() < conditional

    def _eligible(self, table: str, record_id: str) -> bool:
        """Deterministic, order-independent membership of the damageable subset."""

        cap = min(1.0, RECORD_UNION_CAP * self.config.multiplier)
        digest = hashlib.sha256(f"{self._salt}|{table}|{record_id}".encode()).digest()
        return (int.from_bytes(digest[:6], "big") / float(1 << 48)) < cap

    def _log(
        self,
        table: str,
        record_id: str,
        field: str,
        defect_type: str,
        corrupted: Any,
        true_value: Any,
        note: str = "",
    ) -> None:
        self.ledger.record(
            Defect(
                table=table,
                record_id=record_id,
                field=field,
                defect_type=defect_type,
                corrupted_value=corrupted,
                true_value=true_value,
                note=note,
            )
        )

    # -- defect 2: missing value --------------------------------------------------------------

    def maybe_missing(
        self, value: Any, table: str, record_id: str, field: str, table_rows: int
    ) -> Any:
        if value is None or not self.hits("missing_value", table, record_id, table_rows):
            return value
        rng = self.streams.get(f"noise:missing_value:{table}")
        token = rng.choice(MISSING_TOKENS)
        self._log(table, record_id, field, "missing_value", token, value)
        return token

    # -- defect 1: conflicting value across systems -------------------------------------------

    def conflicting(
        self, value: Any, table: str, record_id: str, field: str, table_rows: int, kind: str
    ) -> Any:
        """Return a value that disagrees with the authoritative one, without looking absurd."""

        if not self.hits("conflicting_value", table, record_id, table_rows):
            return value
        rng = self.streams.get(f"noise:conflicting_value:{table}")
        altered = self._divergent_value(rng, value, kind)
        if altered == value:
            return value
        self._log(table, record_id, field, "conflicting_value", altered, value, f"kind={kind}")
        return altered

    def _divergent_value(self, rng: random.Random, value: Any, kind: str) -> Any:
        if kind == "date" and isinstance(value, date):
            return value + timedelta(days=rng.choice((-730, -365, -31, -1, 1, 31, 365)))
        if kind == "name" and isinstance(value, str):
            return self.name_variant(rng, value)
        if kind == "address" and isinstance(value, str):
            return self._address_variant(rng, value)
        if kind == "amount" and isinstance(value, int | float):
            return round(float(value) * rng.choice((0.92, 0.97, 1.03, 1.11)), 2)
        if kind == "rating" and isinstance(value, str):
            return self._rating_shift(rng, value)
        if isinstance(value, str):
            return self.typo(rng, value)
        return value

    @staticmethod
    def _rating_shift(rng: random.Random, value: str) -> str:
        ladder = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC", "CC", "C", "D"]
        if value not in ladder:
            return value
        index = ladder.index(value)
        return ladder[max(0, min(len(ladder) - 1, index + rng.choice((-1, 1))))]

    @staticmethod
    def _address_variant(rng: random.Random, value: str) -> str:
        swaps = (
            ("Street", "St"),
            ("St", "Street"),
            ("Road", "Rd"),
            ("Rd", "Road"),
            ("Avenue", "Ave"),
            ("Suite", "Ste"),
            ("Floor", "Fl"),
            ("Apartment", "Apt"),
        )
        for full, short in swaps:
            if re.search(rf"\b{re.escape(full)}\b", value):
                return re.sub(rf"\b{re.escape(full)}\b", short, value, count=1)
        return value + rng.choice((" ", ", ", " Unit 2, "))

    # -- defect 3: dangling / typo'd foreign key ----------------------------------------------

    def maybe_dangling_fk(
        self,
        value: str | None,
        table: str,
        record_id: str,
        field: str,
        table_rows: int,
        pool: list[str],
    ) -> str | None:
        """1.0pp point at nothing, 0.5pp point at a wrong-but-existing row."""

        if value is None or not self.hits("dangling_fk", table, record_id, table_rows):
            return value
        rng = self.streams.get(f"noise:dangling_fk:{table}")
        if rng.random() < (1.0 / 1.5) or not pool:
            broken = self.typo(rng, value) if rng.random() < 0.5 else ""
            note = "points at nothing"
        else:
            broken = rng.choice(pool)
            note = "points at a wrong but existing row"
        if broken == value:
            return value
        self._log(table, record_id, field, "dangling_fk", broken, value, note)
        return broken

    # -- defect 4: stale record ----------------------------------------------------------------

    def is_stale(self, table: str, record_id: str, table_rows: int) -> bool:
        """Caller keeps the old status/date instead of the current one."""

        if not self.hits("stale_record", table, record_id, table_rows):
            return False
        self._log(table, record_id, "<record>", "stale_record", "stale", "current", "")
        return True

    # -- defect 5: plausible but wrong ---------------------------------------------------------

    def maybe_plausible_wrong(
        self, value: Any, table: str, record_id: str, field: str, table_rows: int
    ) -> Any:
        if value is None or not self.hits("plausible_wrong", table, record_id, table_rows):
            return value
        rng = self.streams.get(f"noise:plausible_wrong:{table}")
        if isinstance(value, bool):
            altered: Any = not value
        elif isinstance(value, int):
            altered = value + rng.choice((-1000, -100, -10, 10, 100, 1000))
        elif isinstance(value, float):
            altered = round(value * rng.uniform(1.15, 2.4), 2)
        elif isinstance(value, date):
            altered = value + timedelta(days=rng.choice((-400, -200, 200, 400)))
        elif isinstance(value, str) and value:
            altered = self.typo(rng, value)
        else:
            return value
        if altered == value:
            return value
        self._log(table, record_id, field, "plausible_wrong", altered, value)
        return altered

    # -- defect 6: junk rows --------------------------------------------------------------------

    def junk_row_count(self, table: str, table_rows: int) -> int:
        rng = self.streams.get(f"noise:junk_row:{table}")
        expected = table_rows * self.config.record_rate("junk_row")
        base = int(expected)
        return base + (1 if rng.random() < (expected - base) else 0)

    def junk_name(self, table: str) -> str:
        return self.streams.get(f"noise:junk_row:{table}").choice(JUNK_NAMES)

    # -- defect 7: fact only present in free text ----------------------------------------------

    def text_only(self, table: str, record_id: str, table_rows: int) -> bool:
        return self.hits("text_only_fact", table, record_id, table_rows)

    # -- defect 8: within-system format anomaly -------------------------------------------------

    def maybe_format_anomaly(
        self, value: str | None, table: str, record_id: str, field: str, table_rows: int
    ) -> str | None:
        if not value or not self.hits("format_anomaly", table, record_id, table_rows):
            return value
        rng = self.streams.get(f"noise:format_anomaly:{table}")
        altered = rng.choice(
            (
                value.upper(),
                value.lower(),
                f"  {value} ",
                value.replace(" ", "  "),
                value.replace("-", " "),
                f"{value}\t",
            )
        )
        if altered == value:
            return value
        self._log(table, record_id, field, "format_anomaly", altered, value)
        return altered

    # -- defect 9: duplicate entity with a name variant -----------------------------------------

    def wants_duplicate(self, entity_id: str) -> bool:
        rng = self.streams.get(f"noise:duplicate_variant:{entity_id}")
        return rng.random() < self.config.identity_rate("duplicate_variant")

    def name_variant(self, rng: random.Random, name: str) -> str:
        """`Acme Corp` -> `ACME Corporation` / `Acme Crop` — a plausible restatement."""

        choice = rng.random()
        if choice < 0.35:
            for full, short in _CORP_SUFFIXES:
                if re.search(rf"\b{re.escape(full)}\b", name):
                    return re.sub(rf"\b{re.escape(full)}\b", short, name, count=1)
            return name.upper()
        if choice < 0.55:
            return name.upper()
        if choice < 0.70:
            return name.replace(" ", "")
        if choice < 0.85:
            return self.typo(rng, name)
        return f"{name} (old)"

    # -- defect 10: same party under a different ID scheme --------------------------------------

    def wants_id_mismatch(self, entity_id: str) -> bool:
        rng = self.streams.get(f"noise:id_scheme_mismatch:{entity_id}")
        return rng.random() < self.config.identity_rate("id_scheme_mismatch")

    # -- generic row pass -------------------------------------------------------------------------

    def apply_row(
        self,
        table: str,
        record_id: str,
        table_rows: int,
        row: dict[str, object],
        corruptible: dict[str, str],
        fk_pools: dict[str, list[str]] | None = None,
    ) -> dict[str, object]:
        """Run the field-level defects across one business row.

        ``corruptible`` maps column name -> semantic kind, one of:
        ``text``, ``name``, ``address``, ``amount``, ``date``, ``rating``, ``fk``.
        Telemetry tables are deliberately excluded from this pass: their physical defect model
        (dropouts, flatlines, spikes, drift) is generated directly and would otherwise be
        double-counted against the record budget.
        """

        pools = fk_pools or {}
        result = dict(row)
        for column, kind in corruptible.items():
            if column not in result:
                continue
            value = result[column]
            if kind == "fk":
                result[column] = self.maybe_dangling_fk(
                    value if isinstance(value, str) else None,
                    table,
                    record_id,
                    column,
                    table_rows,
                    pools.get(column, []),
                )
                continue
            value = self.conflicting(value, table, record_id, column, table_rows, kind)
            value = self.maybe_plausible_wrong(value, table, record_id, column, table_rows)
            if kind in {"text", "name", "address"} and isinstance(value, str):
                value = self.maybe_format_anomaly(value, table, record_id, column, table_rows)
            value = self.maybe_missing(value, table, record_id, column, table_rows)
            result[column] = value
        return result

    # -- shared primitive ------------------------------------------------------------------------

    @staticmethod
    def typo(rng: random.Random, value: str) -> str:
        """A single realistic character-level slip."""

        if len(value) < 3:
            return value
        mode = rng.random()
        if mode < 0.35:
            for source, target in _TYPO_CONFUSIONS.items():
                if source in value:
                    return value.replace(source, target, 1)
            mode = 0.5
        if mode < 0.6:  # transpose two adjacent characters
            index = rng.randrange(len(value) - 1)
            return value[:index] + value[index + 1] + value[index] + value[index + 2 :]
        if mode < 0.8:  # drop a character
            index = rng.randrange(len(value))
            return value[:index] + value[index + 1 :]
        index = rng.randrange(len(value))  # double a character
        return value[:index] + value[index] + value[index:]
