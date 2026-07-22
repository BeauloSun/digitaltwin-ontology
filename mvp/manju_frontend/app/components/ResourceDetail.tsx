"use client";

import type {
  DefinitionDetailResponse,
  EntityDetailResponse,
  ResourceResponse,
  TopicDetailResponse,
} from "@/lib/manju-types";

export type SelectedDetail =
  | {
      kind: "entity";
      value: EntityDetailResponse;
      resolvedView: DefinitionDetailResponse | null;
    }
  | { kind: "topic"; value: TopicDetailResponse }
  | { kind: "definition"; value: DefinitionDetailResponse }
  | { kind: "resource"; value: ResourceResponse };

export function ResourceDetail({
  resource,
  detail,
  loading,
  embedded = false,
}: {
  resource: ResourceResponse | null;
  detail: SelectedDetail | null;
  loading: boolean;
  embedded?: boolean;
}) {
  const panelClassName = `panel detail-panel${embedded ? " embedded-detail-panel" : ""}`;
  if (!resource) {
    return (
      <aside className={panelClassName}>
        <div className="detail-empty">
          <div>
            <div className="detail-empty-mark">ID</div>
            <strong>Select a Domain</strong>
            <p>Inspect identity, storage context, Properties, and Connections.</p>
          </div>
        </div>
      </aside>
    );
  }

  if (loading || !detail) {
    return (
      <aside className={panelClassName}>
        <div className="loading-state">
          <div><div className="loading-bar" />Loading {resource.name}…</div>
        </div>
      </aside>
    );
  }

  if (detail.kind === "entity") {
    return (
      <EntityDetailCard
        value={detail.value}
        resolvedView={detail.resolvedView}
        panelClassName={panelClassName}
        showHeader={!embedded}
      />
    );
  }
  if (detail.kind === "topic") return <TopicDetailCard value={detail.value} panelClassName={panelClassName} />;
  if (detail.kind === "definition") return <DefinitionDetailCard value={detail.value} panelClassName={panelClassName} />;
  return <CommonDetailCard value={detail.value} panelClassName={panelClassName} />;
}

function EntityDetailCard({
  value,
  resolvedView,
  panelClassName,
  showHeader,
}: {
  value: EntityDetailResponse;
  resolvedView: DefinitionDetailResponse | null;
  panelClassName: string;
  showHeader: boolean;
}) {
  const propertyValues = new Map(value.property_values.map((item) => [item.key, item.value]));
  const definitionsByKey = new Map(
    value.property_definitions.map((definition) => [definition.key, definition]),
  );
  const configuredFields = resolvedView?.spec.kind === "view" ? resolvedView.spec.fields : [];
  const visibleProperties = configuredFields.length
    ? configuredFields.flatMap((field) => {
        const definition = definitionsByKey.get(field.property_key);
        return definition ? [{ definition, label: field.label ?? definition.label }] : [];
      })
    : value.property_definitions.map((definition) => ({
        definition,
        label: definition.label,
      }));

  return (
    <aside className={panelClassName}>
      <div className="detail-body">
        {showHeader && <DetailHeader resource={value.resource} />}
        <section className="detail-section">
          <h4>Properties</h4>
          {visibleProperties.length === 0 ? (
            <p className="detail-description">This Topic template declares no structured Properties.</p>
          ) : (
            <div
              className={`property-list view-layout-${resolvedView?.spec.layout ?? "auto"}`}
            >
              {visibleProperties.map(({ definition, label }) => {
                const propertyValue = propertyValues.get(definition.key);
                const hasValue = propertyValues.has(definition.key) && propertyValue !== null;
                return (
                  <div className="property-row" key={definition.key}>
                    <span className="property-key">
                      {label}{definition.required ? " *" : ""}
                    </span>
                    <span className={`property-value${hasValue ? "" : " missing-value"}`}>
                      {hasValue ? displayValue(propertyValue) : "Not set"}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </section>
        <section className="detail-section">
          <h4>Routing</h4>
          <div className="meta-list">
            <MetaRow label="Owning Topic" value={value.owning_topic_resource_id} />
            <MetaRow
              label="Template"
              value={`${value.topic_template_ref.resource_id} v${value.topic_template_ref.version}`}
            />
            <MetaRow label="Source version" value={String(value.resource.source_version)} />
          </div>
        </section>
      </div>
    </aside>
  );
}

function TopicDetailCard({ value, panelClassName }: { value: TopicDetailResponse; panelClassName: string }) {
  return (
    <aside className={panelClassName}>
      <div className="detail-body">
        <DetailHeader resource={value.resource} />
        <div className="definition-note">
          This Topic is the logical storage and schema boundary for its Entities. It does not need to
          belong to a Project.
        </div>
        <section className="detail-section">
          <h4>Structure</h4>
          <div className="meta-list">
            <MetaRow label="Template" value={`${value.template_ref.resource_id} v${value.template_ref.version}`} />
            <MetaRow label="Parent Topic" value={value.parent_topic_resource_id ?? "Root Topic"} />
          </div>
        </section>
      </div>
    </aside>
  );
}

function CommonDetailCard({ value, panelClassName }: { value: ResourceResponse; panelClassName: string }) {
  return (
    <aside className={panelClassName}>
      <div className="detail-body">
        <DetailHeader resource={value} />
        {value.resource_type === "project" && (
          <div className="definition-note">
            A Project is an optional horizontal context formed by Connections between Domains.
          </div>
        )}
        <section className="detail-section">
          <h4>Resource</h4>
          <div className="meta-list">
            <MetaRow label="Resource ID" value={value.resource_id} />
            <MetaRow label="Source version" value={String(value.source_version)} />
            <MetaRow label="Status" value={value.status} />
          </div>
        </section>
      </div>
    </aside>
  );
}

function DefinitionDetailCard({ value, panelClassName }: { value: DefinitionDetailResponse; panelClassName: string }) {
  return (
    <aside className={panelClassName}>
      <div className="detail-body">
        <DetailHeader resource={value.definition.resource} />
        <section className="detail-section">
          <h4>Definition</h4>
          <div className="meta-list">
            <MetaRow label="Kind" value={value.spec.kind} />
            <MetaRow label="Version" value={String(value.version.version)} />
          </div>
        </section>
      </div>
    </aside>
  );
}

function DetailHeader({ resource }: { resource: ResourceResponse }) {
  return (
    <>
      <div className="detail-kicker">
        <span>{resource.resource_type.replaceAll("_", " ")}</span>
        <span className="row-status">{resource.status}</span>
      </div>
      <h3 className="detail-name">{resource.name}</h3>
      <p className="detail-description">
        {resource.description || "No description has been added yet."}
      </p>
      <div className="resource-id" style={{ marginTop: 12 }}>{resource.resource_id}</div>
    </>
  );
}

function MetaRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="meta-row">
      <span className="meta-key">{label}</span>
      <span className="meta-value">{value}</span>
    </div>
  );
}

function displayValue(value: unknown): string {
  if (value === null) return "Null";
  if (typeof value === "boolean") return value ? "True" : "False";
  return String(value);
}
