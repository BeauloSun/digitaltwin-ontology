"""Adapter-private encoding for Neo4j property values."""

from __future__ import annotations

import json
from typing import Any

from manju_backend.ports.types import ProvenanceRef, ResourceId


class Neo4jProjectionDataError(RuntimeError):
    """Raised when a stored projection cannot satisfy a backend Port contract."""


def encode_provenance_refs(references: tuple[ProvenanceRef, ...]) -> list[str]:
    """Encode references into deterministic JSON strings for a Neo4j list property.

    Neo4j properties cannot contain lists of maps.  Canonical JSON strings preserve
    each structured locator without introducing addressable provenance nodes or
    pretending that evidence metadata is a business value on the Connection.
    """

    values = [
        {
            "locator": reference.locator,
            "resource_id": str(reference.resource_id),
            "source_version": reference.source_version,
        }
        for reference in references
    ]
    values.sort(
        key=lambda value: (
            value["resource_id"],
            -1 if value["source_version"] is None else value["source_version"],
            "" if value["locator"] is None else value["locator"],
        )
    )
    return [
        json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        for value in values
    ]


def decode_provenance_refs(value: Any, *, owner: str) -> tuple[ProvenanceRef, ...]:
    """Decode and validate a projection property at the adapter boundary."""

    if value is None:
        return ()
    if not isinstance(value, list):
        raise Neo4jProjectionDataError(f"{owner} provenance references must be a list")

    references: list[ProvenanceRef] = []
    for index, encoded in enumerate(value):
        if not isinstance(encoded, str):
            raise Neo4jProjectionDataError(
                f"{owner} provenance reference {index} must be a JSON string"
            )
        try:
            item = json.loads(encoded)
        except json.JSONDecodeError as error:
            raise Neo4jProjectionDataError(
                f"{owner} provenance reference {index} is not valid JSON"
            ) from error
        if not isinstance(item, dict):
            raise Neo4jProjectionDataError(
                f"{owner} provenance reference {index} must be an object"
            )
        try:
            reference = ProvenanceRef(
                resource_id=ResourceId(item["resource_id"]),
                source_version=item.get("source_version"),
                locator=item.get("locator"),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise Neo4jProjectionDataError(
                f"{owner} provenance reference {index} is invalid"
            ) from error
        references.append(reference)

    result = tuple(references)
    if len(set(result)) != len(result):
        raise Neo4jProjectionDataError(f"{owner} provenance references contain duplicates")
    return result
