"use client";

import { useMemo, useState, type FormEvent, type ReactNode } from "react";
import type {
  CreateConnectionInput,
  DomainResourceType,
  ResourceResponse,
} from "@/lib/manju-types";
import { ResourcePicker } from "../search/ResourcePicker";

export type ConnectionDirection = "outgoing" | "incoming";

export interface ConnectionTypeOption {
  resource: ResourceResponse;
  directionality: "directed" | "symmetric" | null;
  allowedSourceTypes: DomainResourceType[];
  allowedTargetTypes: DomainResourceType[];
  systemManaged?: boolean;
  selectable?: boolean;
}

export interface ConnectionEditorValue {
  connectionTypeResourceId: string;
  direction: ConnectionDirection;
  otherResource: ResourceResponse | null;
}

interface ConnectionEditorProps {
  root: ResourceResponse;
  value: ConnectionEditorValue;
  suggestions: readonly ResourceResponse[];
  connectionTypes: Record<string, ConnectionTypeOption>;
  typesLoading?: boolean;
  submitting?: boolean;
  submitLabel: string;
  onChange: (value: ConnectionEditorValue) => void;
  onSubmit: (connection: CreateConnectionInput) => void | Promise<void>;
  onCancel?: () => void;
  beforeEditor?: ReactNode;
  message?: ReactNode;
  className?: string;
}

const DOMAIN_TYPES: DomainResourceType[] = ["project", "topic", "entity"];

export function ConnectionEditor({
  root,
  value,
  suggestions,
  connectionTypes,
  typesLoading = false,
  submitting = false,
  submitLabel,
  onChange,
  onSubmit,
  onCancel,
  beforeEditor,
  message,
  className = "connection-form",
}: ConnectionEditorProps) {
  const [query, setQuery] = useState("");
  const compatibleConnectionTypes = useMemo(
    () => Object.values(connectionTypes)
      .filter((connectionType) =>
        connectionType.selectable !== false &&
        !connectionType.systemManaged &&
        connectionTypeSupportsRoot(connectionType, root.resource_type, value.direction),
      )
      .sort((left, right) =>
        left.resource.name.localeCompare(right.resource.name) ||
        left.resource.resource_id.localeCompare(right.resource.resource_id),
      ),
    [connectionTypes, root.resource_type, value.direction],
  );
  const selectedType = compatibleConnectionTypes.find(
    (connectionType) => connectionType.resource.resource_id === value.connectionTypeResourceId,
  );
  const directionality = selectedType?.directionality;
  const allowedOtherTypes = useMemo(
    () => DOMAIN_TYPES.filter((candidateType) =>
      connectionAllowsTypes(selectedType, root.resource_type, candidateType, value.direction),
    ),
    [root.resource_type, selectedType, value.direction],
  );
  const otherAllowed = Boolean(
    value.otherResource && allowedOtherTypes.includes(value.otherResource.resource_type as DomainResourceType),
  );
  const canSubmit = Boolean(
    selectedType && value.otherResource && otherAllowed && !submitting,
  );

  function update(patch: Partial<ConnectionEditorValue>) {
    onChange({ ...value, ...patch });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canSubmit || !value.otherResource) return;
    const symmetricOrOutgoing = directionality === "symmetric" || value.direction === "outgoing";
    void onSubmit({
      source_resource_id: symmetricOrOutgoing ? root.resource_id : value.otherResource.resource_id,
      connection_type_resource_id: value.connectionTypeResourceId,
      target_resource_id: symmetricOrOutgoing ? value.otherResource.resource_id : root.resource_id,
    });
  }

  return (
    <form className={className} onSubmit={submit}>
      {beforeEditor}
      <div className="connection-endpoint fixed-endpoint">
        <span>Current {root.resource_type}</span>
        <strong>{root.name}</strong>
        <small>{root.resource_id}</small>
      </div>
      <button
        type="button"
        className="connection-direction"
        onClick={() => {
          const nextDirection = value.direction === "outgoing" ? "incoming" : "outgoing";
          const selectedStillCompatible = selectedType && connectionTypeSupportsRoot(
            selectedType,
            root.resource_type,
            nextDirection,
          );
          update({
            direction: nextDirection,
            connectionTypeResourceId: selectedStillCompatible ? value.connectionTypeResourceId : "",
            otherResource: null,
          });
        }}
        aria-label={directionality === "symmetric" ? "Symmetric Connection" : "Reverse Connection direction"}
        title={directionality === "symmetric" ? "This Connection Type is symmetric" : "Reverse direction"}
        disabled={directionality === "symmetric" || submitting}
      >
        {directionality === "symmetric" ? "↔" : value.direction === "outgoing" ? "→" : "←"}
      </button>

      {value.otherResource ? (
        <div className="connection-endpoint selected-endpoint">
          <span>{value.otherResource.resource_type}</span>
          <strong>{value.otherResource.name}</strong>
          <small>{value.otherResource.resource_id}</small>
          <button
            type="button"
            className="text-button"
            disabled={submitting}
            onClick={() => {
              setQuery("");
              update({ otherResource: null });
            }}
          >
            Change
          </button>
        </div>
      ) : (
        <div className="domain-endpoint-picker connection-resource-picker">
          <ResourcePicker
            query={query}
            onQueryChange={setQuery}
            suggestions={suggestions}
            resourceTypes={allowedOtherTypes}
            excludedIds={[root.resource_id]}
            enabled={!submitting && allowedOtherTypes.length > 0}
            placeholder="Search Project, Topic, or Entity…"
            inputLabel="Other Domain"
            limit={30}
            onSelect={(resource) => {
              update({ otherResource: resource });
              setQuery("");
            }}
          />
        </div>
      )}

      <label className="connection-type-field">
        <span>Existing Connection Type</span>
        <select
          value={value.connectionTypeResourceId}
          disabled={typesLoading || submitting || compatibleConnectionTypes.length === 0}
          required
          onChange={(event) => update({
            connectionTypeResourceId: event.target.value,
            otherResource: null,
          })}
        >
          <option value="">{typesLoading ? "Loading types…" : "Select an existing Connection Type"}</option>
          {compatibleConnectionTypes.map((connectionType) => (
            <option value={connectionType.resource.resource_id} key={connectionType.resource.resource_id}>
              {connectionType.resource.name} · {connectionType.directionality ?? "resolving"}
            </option>
          ))}
        </select>
      </label>

      {!typesLoading && compatibleConnectionTypes.length === 0 && (
        <p className="connection-form-note">
          No selectable Connection Type supports this endpoint direction. Choose another direction or create a new Type.
        </p>
      )}

      <p className="connection-form-note">
        {directionality === "symmetric"
          ? "This Connection Type has no source-to-target direction."
          : `The current ${root.resource_type} remains one endpoint so the Connection is visible here.`}
      </p>
      {value.otherResource && !otherAllowed && (
        <p className="connection-submit-message error" role="alert">
          This Connection Type does not allow the selected endpoint types.
        </p>
      )}
      {message}
      <div className="connection-editor-actions">
        <button className="connection-submit" type="submit" disabled={!canSubmit}>
          {submitting ? "Saving…" : submitLabel}
        </button>
        {onCancel && (
          <button className="secondary-button" type="button" disabled={submitting} onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}

export function connectionAllowsTypes(
  rule: ConnectionTypeOption | undefined,
  rootType: ResourceResponse["resource_type"],
  candidateType: DomainResourceType,
  direction: ConnectionDirection,
): boolean {
  if (!rule || !DOMAIN_TYPES.includes(rootType as DomainResourceType)) return false;
  const root = rootType as DomainResourceType;
  const forward = rule.allowedSourceTypes.includes(root) && rule.allowedTargetTypes.includes(candidateType);
  const reverse = rule.allowedSourceTypes.includes(candidateType) && rule.allowedTargetTypes.includes(root);
  if (rule.directionality === "symmetric") return forward || reverse;
  return direction === "outgoing" ? forward : reverse;
}

export function connectionTypeSupportsRoot(
  rule: ConnectionTypeOption | undefined,
  rootType: ResourceResponse["resource_type"],
  direction: ConnectionDirection,
): boolean {
  return DOMAIN_TYPES.some((candidateType) =>
    connectionAllowsTypes(rule, rootType, candidateType, direction),
  );
}
