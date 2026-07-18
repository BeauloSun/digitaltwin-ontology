import { api } from '../api/client';
import { fmt, useAsync, useOpenResource } from '../hooks';
import { useManju } from '../state/store';
import { SourceCard } from '../views/explorer/ExplorerView';
import type { EntityDetail, ProjectDetail, Topic, ViewDefinition, ViewSection } from '../api/types';

/* The right-side panel is contract-driven: it resolves the resource's View
   Definition from the backend and renders its sections — panels are not
   hard-coded per resource. Default views come mechanically from the server. */

function EntitySections({ e, sections }: { e: EntityDetail; sections: ViewSection[] }) {
  const open = useOpenResource();
  const refreshTick = useManju((s) => s.refreshTick);
  const { data: conns } = useAsync(() => api.entityConnections(e.resource_id), [e.resource_id, refreshTick]);
  return (
    <>
      {sections.map((sec, i) => {
        if (sec.type === 'summary') {
          return (
            <div className="rpsec" key={i}>
              {e.projects.length > 0 && (
                <>
                  <div className="seclabel">Projects</div>
                  <div className="chiprow">
                    {e.projects.map((p) => (
                      <span key={p.resource_id} className="chip" onClick={() => open(p)}>{p.name}</span>
                    ))}
                  </div>
                </>
              )}
            </div>
          );
        }
        if (sec.type === 'properties') {
          return (
            <div className="rpsec" key={i}>
              <div className="seclabel">{sec.title || 'Properties'}</div>
              {e.properties.map((p) => (
                <div className="proprow" key={p.key}>
                  <div className="pk">{p.label}</div>
                  <div className="pv">{String(p.value)}</div>
                  {sec.provenance && (
                    <div className="psrc" title={`Source: ${p.source.dataset} · record ${p.source.record}`}>
                      {p.source.dataset}
                    </div>
                  )}
                </div>
              ))}
            </div>
          );
        }
        if (sec.type === 'connections') {
          const items = conns?.items.filter((c) => c.connection_type !== 'connected_to_project') || [];
          return (
            <div className="rpsec" key={i}>
              <div className="seclabel">{sec.title || 'Connections'} · {items.length}</div>
              {items.map((c, j) => (
                <div className="connrow" key={j} onClick={() => open(c.peer)}>
                  <span className="dir">{c.direction === 'out' ? '→' : '←'}</span>
                  <span className="peer">{c.peer.name}</span>
                  <span className="ctype">{c.connection_type.replace(/_/g, ' ')}</span>
                  {c.provenance === 'ai_confirmed' && <span className="prov ai_confirmed" title="AI-proposed, user-confirmed">AI✓</span>}
                </div>
              ))}
              {items.length === 0 && <div style={{ color: 'var(--muted)', fontSize: 12.5 }}>No business connections yet.</div>}
            </div>
          );
        }
        if (sec.type === 'sources') {
          return (
            <div className="rpsec" key={i}>
              <div className="seclabel">{sec.title || 'Source bindings'}</div>
              {e.source_bindings.map((b) => (
                <div className="bindrow" key={b.source_id}>
                  <span className="bk">{b.source_id}</span>
                  <span className="bv">{b.external_key}</span>
                </div>
              ))}
            </div>
          );
        }
        return null;
      })}
    </>
  );
}

function TopicSections({ t, sections }: { t: Topic; sections: ViewSection[] }) {
  return (
    <>
      {sections.map((sec, i) => {
        if (sec.type === 'summary') {
          return (
            <div className="rpsec" key={i}>
              <div className="chiprow">
                <span className="chip static"><span className="dot" style={{ background: t.color }} />{fmt(t.entity_count)} entities</span>
                <span className="chip static">template: {t.template.kind}</span>
                {t.template.identity_key && <span className="chip static">key: {t.template.identity_key}</span>}
              </div>
            </div>
          );
        }
        if (sec.type === 'sources') {
          return (
            <div className="rpsec" key={i}>
              <div className="seclabel">{sec.title || 'Sources'} · {t.sources.length}</div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {t.sources.map((s) => <SourceCard key={s.source_id} s={s} />)}
              </div>
            </div>
          );
        }
        return null;
      })}
    </>
  );
}

function ProjectSections({ p, sections }: { p: ProjectDetail; sections: ViewSection[] }) {
  const open = useOpenResource();
  return (
    <>
      {sections.map((sec, i) => {
        if (sec.type === 'topics') {
          return (
            <div className="rpsec" key={i}>
              <div className="seclabel">{sec.title || 'Topics'} · {p.topics.length}</div>
              <div className="chiprow">
                {p.topics.map((t) => (
                  <span key={t.resource_id} className="chip" onClick={() => open({ resource_id: t.resource_id, resource_type: 'topic' })}>
                    <span className="dot" style={{ background: t.color }} />
                    {t.name} · {t.member_entity_count}
                  </span>
                ))}
              </div>
            </div>
          );
        }
        if (sec.type === 'members') {
          const top = p.members.slice().sort((a, b) => b.salience - a.salience).slice(0, 14);
          return (
            <div className="rpsec" key={i}>
              <div className="seclabel">{sec.title || 'Connected resources'} · {p.member_count}</div>
              <div className="chiprow">
                {top.map((m) => (
                  <span key={m.resource_id} className="chip" onClick={() => open(m)}>{m.name}</span>
                ))}
              </div>
            </div>
          );
        }
        return null;
      })}
    </>
  );
}

export function ResourcePanel({ resourceId, onClose }: { resourceId: string; onClose: () => void }) {
  const refreshTick = useManju((s) => s.refreshTick);
  const { data: view, error } = useAsync(() => api.view(resourceId), [resourceId, refreshTick]);
  const { data: resource } = useAsync(async () => {
    if (!view) return null;
    if (view.applies_to === 'entity') return { kind: 'entity' as const, data: await api.entity(resourceId) };
    if (view.applies_to === 'topic') return { kind: 'topic' as const, data: await api.topic(resourceId) };
    return { kind: 'project' as const, data: await api.project(resourceId) };
  }, [view?.view_id, resourceId, refreshTick]);

  const accent =
    resource?.kind === 'entity' ? resource.data.topic.color :
    resource?.kind === 'topic' ? resource.data.color :
    resource?.kind === 'project' ? resource.data.color : '#0891b2';

  return (
    <aside className="rpanel">
      <div className="rphead" style={{ ['--ac' as string]: accent }}>
        <div className="rpaccent" />
        <button className="rpclose" onClick={onClose}>✕</button>
        {error && <div className="rpname">Not found</div>}
        {view && resource && (
          <>
            <div className="rptype">
              <span className={'typebadge ' + view.applies_to}>{view.applies_to}</span>
              {resource.kind === 'entity' && (
                <span style={{ fontSize: 11.5, color: 'var(--muted)', fontWeight: 600 }}>{resource.data.topic.name}</span>
              )}
            </div>
            <div className="rpname">{view.title}</div>
            <div className="rpdesc">{(resource.data as { description?: string }).description}</div>
          </>
        )}
      </div>
      <div className="rpbody">
        {!view || !resource ? (
          !error && <div className="emptypanel">Loading…</div>
        ) : (
          <>
            {resource.kind === 'entity' && <EntitySections e={resource.data} sections={view.sections} />}
            {resource.kind === 'topic' && <TopicSections t={resource.data} sections={view.sections} />}
            {resource.kind === 'project' && <ProjectSections p={resource.data} sections={view.sections} />}
            <div className="viewtag">
              view: {view.view_id}{view.generated ? ' · platform default (generated from template)' : ''}
            </div>
          </>
        )}
        {error && <div className="emptypanel"><div className="big">⌖</div>Resource “{resourceId}” was not found.</div>}
      </div>
    </aside>
  );
}
