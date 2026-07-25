/* View resolution, client-side (integration_analysis.md §6.5 interim).
   A bound View Definition on the real backend wins; otherwise we mechanically
   generate the same default sections the panel has always rendered. Generated
   defaults are parseable ViewDefinitions, not a hard-coded frontend bypass —
   when the backend grows a /views/resolve read this module collapses into one
   HTTP call. */

import { v1 } from './client';
import type { ViewDefinition, ViewSection } from '../types';
import type { ResourceResponse } from './types';

const DEFAULT_SECTIONS: Record<string, ViewSection[]> = {
  project: [
    { type: 'summary' },
    { type: 'topics', title: 'Topics in this project' },
    { type: 'members', title: 'Connected resources' }
  ],
  topic: [
    { type: 'summary' },
    { type: 'sources', title: 'Template schema' },
    { type: 'entities', title: 'Entities', display: 'table' }
  ],
  entity: [
    { type: 'summary' },
    { type: 'properties', title: 'Properties' },
    { type: 'connections', title: 'Connections' }
  ]
};

export async function resolveView(resource: ResourceResponse): Promise<ViewDefinition> {
  const kind = resource.resource_type;
  if (kind === 'entity' || kind === 'topic' || kind === 'project') {
    try {
      const bindings = await v1.viewBindings([resource.resource_id], 'detail');
      const binding = bindings.items.find((b) => b.target_resource_id === resource.resource_id);
      if (binding) {
        const def = await v1.definition(binding.view_ref.resource_id, binding.view_ref.version);
        if (def.spec.kind === 'view') {
          return {
            view_id: def.definition.resource.resource_id,
            kind: 'detail',
            generated: false,
            applies_to: kind,
            resource_id: resource.resource_id,
            title: def.definition.resource.name || resource.name,
            sections: sectionsFromViewSpec(kind, def.spec.fields.map((f) => f.property_key))
          };
        }
      }
    } catch {
      /* binding lookup is best-effort; fall through to the generated default */
    }
  }
  return {
    view_id: `view-default-${kind}`,
    kind: 'detail',
    generated: true,
    applies_to: kind,
    resource_id: resource.resource_id,
    title: resource.name,
    sections: DEFAULT_SECTIONS[kind] ?? [{ type: 'summary' }]
  };
}

/* A bound View selects which properties the detail surface shows; the other
   default sections stay so the panel remains navigable. */
function sectionsFromViewSpec(kind: string, fieldKeys: string[]): ViewSection[] {
  const base = DEFAULT_SECTIONS[kind] ?? [{ type: 'summary' as const }];
  return base.map((section) =>
    section.type === 'properties' && fieldKeys.length
      ? { ...section, fields: fieldKeys }
      : section
  );
}
