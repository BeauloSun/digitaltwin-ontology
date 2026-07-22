import type { ReactNode } from "react";
import type { ResourceResponse } from "@/lib/manju-types";

/**
 * Every Domain uses the same page anatomy. The primary presentation may vary
 * by Domain (and later by View), while system-owned Connections stay in the
 * same predictable region.
 */
export function DomainWorkspaceShell({
  resource,
  eyebrow,
  primary,
  connections,
}: {
  resource: ResourceResponse;
  eyebrow: string;
  primary: ReactNode;
  connections: ReactNode;
}) {
  return (
    <div className="resource-workspace domain-workspace">
      <ResourceHeader resource={resource} eyebrow={eyebrow} />
      <div className="domain-workspace-layout">
        <section className="domain-primary" aria-label={`${resource.name} primary content`}>
          {primary}
        </section>
        <aside className="domain-connections" aria-label={`${resource.name} Connections`}>
          {connections}
        </aside>
      </div>
    </div>
  );
}

export function ResourceHeader({
  resource,
  eyebrow,
}: {
  resource: ResourceResponse;
  eyebrow: string;
}) {
  return (
    <header className="resource-header">
      <div className="resource-header-copy">
        <p className="workspace-eyebrow">{eyebrow}</p>
        <h1>{resource.name}</h1>
        <p>{resource.description || "No description has been added yet."}</p>
      </div>
      <div className="resource-header-meta">
        <span>{resource.resource_type}</span>
        <strong>{resource.resource_id}</strong>
        <small>source v{resource.source_version}</small>
      </div>
    </header>
  );
}
