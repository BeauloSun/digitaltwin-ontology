"use client";

import { useMemo, useState } from "react";
import { manjuApi } from "@/lib/manju-api";
import type {
  ConnectionTypeStructureResponse,
  DomainResourceType,
  ResourceResponse,
} from "@/lib/manju-types";
import { writeConnectionTypeToCatalog } from "./ConnectionTypeCatalog";
import type { ConnectionDirection, ConnectionTypeOption } from "./ConnectionEditor";
import { useConnectionTypeStructureCatalog } from "./ConnectionTypeStructureCatalog";

export function ConnectionTypeCreator({
  connectionTypes,
  rootType,
  direction,
  embedded = false,
  onCreated,
}: {
  connectionTypes: Record<string, ConnectionTypeOption>;
  rootType: DomainResourceType;
  direction: ConnectionDirection;
  embedded?: boolean;
  onCreated: (resource: ResourceResponse) => void;
}) {
  const structures = useConnectionTypeStructureCatalog();
  const [name, setName] = useState("");
  const [resourceId, setResourceId] = useState("");
  const [description, setDescription] = useState("");
  const [structureKey, setStructureKey] = useState("");
  const [idEdited, setIdEdited] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const compatibleStructures = useMemo(
    () => structures.items.filter((structure) =>
      structureSupportsRoot(structure, rootType, direction),
    ),
    [direction, rootType, structures.items],
  );
  const selectedStructure = compatibleStructures.find((structure) => structure.structure_key === structureKey);
  const normalizedName = normalizeConnectionTypeName(name);
  const duplicateName = Boolean(
    normalizedName && Object.values(connectionTypes).some((connectionType) =>
      normalizeConnectionTypeName(connectionType.resource.name) === normalizedName,
    ),
  );
  const canSubmit = Boolean(
    normalizedName && resourceId.trim() && selectedStructure && !duplicateName && !submitting,
  );

  async function submit() {
    if (!canSubmit || !selectedStructure) return;
    setSubmitting(true);
    setError(null);
    try {
      const detail = await manjuApi.createConnectionType({
        resource_id: resourceId.trim(),
        name: collapseConnectionTypeName(name),
        description: description.trim(),
        structure_key: selectedStructure.structure_key,
      });
      writeConnectionTypeToCatalog(detail);
      onCreated(detail.definition.resource);
    } catch (reason: unknown) {
      // The local catalog check is only an early hint. The API remains the
      // authority for uniqueness and concurrent-create conflicts.
      setError(errorMessage(reason));
    } finally {
      setSubmitting(false);
    }
  }

  const Wrapper = embedded ? "section" : "form";
  return (
    <Wrapper
      className="connection-type-creator"
      onSubmit={(event) => {
        event.preventDefault();
        if (!embedded) void submit();
      }}
    >
      <strong>Create and select a Connection Type</strong>
      <p>Choose a platform-governed structure, then give the business relationship a unique name.</p>
      <label>
        <span>Unique name</span>
        <input
          value={name}
          onChange={(event) => {
            const nextName = event.target.value;
            setName(nextName);
            setError(null);
            if (!idEdited) setResourceId(connectionTypeId(nextName));
          }}
          placeholder="Contains"
          required
        />
      </label>
      <label>
        <span>Type structure</span>
        <select
          value={structureKey}
          disabled={structures.status === "idle" || structures.status === "loading" || submitting}
          required
          onChange={(event) => {
            setStructureKey(event.target.value);
            setError(null);
          }}
        >
          <option value="">
            {structures.status === "idle" || structures.status === "loading"
              ? "Loading structures…"
              : "Select a structure"}
          </option>
          {compatibleStructures.map((structure) => (
            <option value={structure.structure_key} key={structure.structure_key}>
              {structureLabel(structure)}
            </option>
          ))}
        </select>
      </label>
      <label className="connection-type-description">
        <span>Description · optional</span>
        <input
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="What this relationship means"
        />
      </label>
      <details className="connection-type-description">
        <summary>Advanced identity</summary>
        <label>
          <span>Resource ID</span>
          <input
            value={resourceId}
            onChange={(event) => {
              setResourceId(event.target.value);
              setIdEdited(true);
              setError(null);
            }}
            pattern="[A-Za-z0-9][A-Za-z0-9._~-]{0,127}"
            maxLength={128}
            placeholder="connection-type-contains"
            required
          />
        </label>
      </details>
      {selectedStructure && (
        <p className="connection-form-note">
          Constraint: {structureLabel(selectedStructure)}
        </p>
      )}
      {duplicateName && (
        <p className="connection-submit-message error" role="alert">
          A Connection Type with this normalized name already exists. Select it or choose a unique name.
        </p>
      )}
      {structures.status === "error" && (
        <p className="connection-submit-message error" role="alert">
          {structures.error}{" "}
          <button type="button" className="text-button" onClick={() => void structures.retry()}>
            Retry structures
          </button>
        </p>
      )}
      {structures.status === "ready" && compatibleStructures.length === 0 && (
        <p className="connection-submit-message error" role="alert">
          No governed structure supports this endpoint direction.
        </p>
      )}
      {error && <p className="connection-submit-message error" role="alert">{error}</p>}
      <button
        type={embedded ? "button" : "submit"}
        disabled={!canSubmit}
        onClick={embedded ? () => void submit() : undefined}
      >
        {submitting ? "Creating type…" : "Create and select"}
      </button>
    </Wrapper>
  );
}

export function normalizeConnectionTypeName(value: string): string {
  return collapseConnectionTypeName(value).toLowerCase();
}

function collapseConnectionTypeName(value: string): string {
  return value.trim().replace(/\s+/g, " ");
}

function structureSupportsRoot(
  structure: ConnectionTypeStructureResponse,
  rootType: DomainResourceType,
  direction: ConnectionDirection,
): boolean {
  const forward = structure.allowed_source_types.includes(rootType) && structure.allowed_target_types.length > 0;
  const reverse = structure.allowed_target_types.includes(rootType) && structure.allowed_source_types.length > 0;
  if (structure.directionality === "symmetric") return forward || reverse;
  return direction === "outgoing" ? forward : reverse;
}

function structureLabel(structure: ConnectionTypeStructureResponse): string {
  const mark = structure.directionality === "symmetric" ? "↔" : "→";
  return `${structure.structure_key} · ${structure.allowed_source_types.join("|")} ${mark} ${structure.allowed_target_types.join("|")}`;
}

function connectionTypeId(name: string): string {
  const slug = collapseConnectionTypeName(name)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return slug ? `connection-type-${slug}` : "";
}

function errorMessage(reason: unknown): string {
  return reason instanceof Error ? reason.message : "The Connection Type could not be created.";
}
