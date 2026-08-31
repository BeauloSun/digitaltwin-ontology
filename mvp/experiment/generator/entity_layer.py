"""Emits the Manju entity layer: projects, topics, templates, entities and property values.

This is the layer both approaches start from (decision D-05). It contains **zero business
connections** (F-Q2) — only the project/topic hierarchy, which the loader derives from the
parent columns exactly as the product does.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .common import EntityRecord, ProjectSpec, TopicSpec

_NAMESPACE_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,62}\Z")


class EntityLayer:
    """Accumulates the entity layer and writes it as CSV + JSON for the loader."""

    def __init__(self, dataset: str) -> None:
        self.dataset = dataset
        self.projects: list[ProjectSpec] = []
        self.topics: list[TopicSpec] = []
        self.entities: list[EntityRecord] = []
        self._topic_index: dict[str, TopicSpec] = {}

    # -- declaration --------------------------------------------------------------------------

    def add_project(self, spec: ProjectSpec) -> ProjectSpec:
        self.projects.append(spec)
        return spec

    def add_topic(self, spec: TopicSpec) -> TopicSpec:
        if not _NAMESPACE_PATTERN.fullmatch(spec.namespace):
            raise ValueError(f"invalid topic namespace: {spec.namespace!r}")
        self.topics.append(spec)
        self._topic_index[spec.resource_id] = spec
        return spec

    def add_entity(self, record: EntityRecord) -> EntityRecord:
        topic = self._topic_index.get(record.topic_id)
        if topic is None:
            raise ValueError(f"entity {record.resource_id} references unknown topic")
        known = {name for name, _ in topic.properties}
        unknown = set(record.properties) - known
        if unknown:
            raise ValueError(
                f"entity {record.resource_id} has properties outside its "
                f"template: {sorted(unknown)}"
            )
        self.entities.append(record)
        return record

    # -- counts -------------------------------------------------------------------------------

    def entity_count(self) -> int:
        return len(self.entities)

    def property_count(self) -> int:
        return sum(len(entity.properties) for entity in self.entities)

    def counts_by_topic(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for entity in self.entities:
            counts[entity.topic_id] = counts.get(entity.topic_id, 0) + 1
        return dict(sorted(counts.items()))

    # -- output -------------------------------------------------------------------------------

    def write(self, root: Path) -> dict[str, int]:
        target = root / "entities"
        target.mkdir(parents=True, exist_ok=True)
        self._write_model(target / "model.json")
        self._write_entities(target / "entities.csv")
        counts = {
            "projects": len(self.projects),
            "topics": len(self.topics),
            "entities": len(self.entities),
            "property_values": self.property_count(),
        }
        for topic in self.topics:
            self._write_topic_rows(target, topic)
        return counts

    def _write_model(self, path: Path) -> None:
        """Projects, topics and the TopicTemplate specs the loader will register."""

        payload = {
            "dataset": self.dataset,
            "projects": [
                {
                    "resource_id": project.resource_id,
                    "name": project.name,
                    "description": project.description,
                    "parent_project_resource_id": project.parent_project_id,
                }
                for project in self.projects
            ],
            "topics": [
                {
                    "resource_id": topic.resource_id,
                    "name": topic.name,
                    "description": topic.description,
                    "parent_topic_resource_id": topic.parent_topic_id,
                    "namespace": topic.namespace,
                    "template_resource_id": self.template_id(topic),
                    "properties": [
                        {"name": name, "kind": kind, "required": False}
                        for name, kind in topic.properties
                    ],
                }
                for topic in self.topics
            ],
        }
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    @staticmethod
    def template_id(topic: TopicSpec) -> str:
        return topic.resource_id.replace("top-", "tpl-", 1)

    def _write_entities(self, path: Path) -> None:
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["resource_id", "owning_topic_resource_id", "name", "description"])
            for entity in self.entities:
                writer.writerow(
                    [entity.resource_id, entity.topic_id, entity.name, entity.description]
                )

    def _write_topic_rows(self, target: Path, topic: TopicSpec) -> None:
        """One CSV per topic, matching the physical topic_data.<namespace> table."""

        columns = [name for name, _ in topic.properties]
        path = target / f"topic.{topic.namespace}.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(["resource_id", *columns])
            for entity in self.entities:
                if entity.topic_id != topic.resource_id:
                    continue
                writer.writerow(
                    [entity.resource_id, *(_render(entity.properties.get(c)) for c in columns)]
                )

    def checksum(self) -> str:
        digest = hashlib.sha256()
        for entity in sorted(self.entities, key=lambda item: item.resource_id):
            digest.update(entity.resource_id.encode())
            for key in sorted(entity.properties):
                digest.update(f"{key}={entity.properties[key]}".encode())
        return digest.hexdigest()


def _render(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
