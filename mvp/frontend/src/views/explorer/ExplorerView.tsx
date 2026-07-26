import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { api } from '../../api/client';
import { fmt, useAsync, useDebounced } from '../../hooks';
import { useManju } from '../../state/store';
import { NewProjectModal } from '../../studio/NewProjectModal';
import { signalViewReady } from '../../transition/ViewTransition';
import type { Source } from '../../api/types';

function Crumbs({ trail }: { trail: { label: string; to?: string }[] }) {
  return (
    <div className="crumbs">
      {trail.map((t, i) => (
        <span key={i} style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
          {i > 0 && <span className="sep">/</span>}
          {t.to ? <Link to={t.to}>{t.label}</Link> : <span className="here">{t.label}</span>}
        </span>
      ))}
    </div>
  );
}

export function SourceCard({ s }: { s: Source }) {
  return (
    <div className="srccard">
      <div className="schead">
        <span className={'kindtag ' + s.kind}>{s.kind}</span>
        {s.name}
        {s.user_created && <span className="newflag">NEW</span>}
      </div>
      <div className="scdesc">{s.description}</div>
      <div className="scmeta">
        <span>system <b>{s.system}</b></span>
        <span>freshness <b>{s.freshness}</b></span>
        <span><b>{fmt(s.record_count)}</b> records</span>
      </div>
      {s.schema?.length > 0 && (
        <div className="schemarows">
          {s.schema.slice(0, 8).map(([c, t]) => (
            <div key={c} className="schemarow"><span>{c}</span><span className="t">{t}</span></div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ── level 0: projects + all topics ─────────────────────────────────── */
export function ExplorerHome() {
  const navigate = useNavigate();
  const select = useManju((s) => s.select);
  const refreshTick = useManju((s) => s.refreshTick);
  const [newProject, setNewProject] = useState(false);
  const { data: projects } = useAsync(() => api.projects(), [refreshTick]);
  const { data: topics } = useAsync(() => api.topics(), [refreshTick]);

  /* DOM view: ready as soon as it commits (curtain unveils immediately) */
  useEffect(() => { signalViewReady(); }, []);

  return (
    <div className="explorer">
      <div className="explorer-inner">
        <div className="pagehead">
          <div>
            <div className="ptitle">Explore the organization</div>
            <div className="pdesc">
              Navigate the semantic twin level by level: a <b>Project</b> is a business context, a <b>Topic</b> groups
              similar entities over its source datasets, and an <b>Entity</b> is one business identity joined across them.
            </div>
          </div>
        </div>

        <div className="seclabel">Projects · {projects?.items.length ?? '…'}</div>
        <div className="cardgrid">
          {(projects?.items || []).map((p) => (
            <div
              key={p.resource_id} className="rescard" style={{ ['--ac' as string]: p.color }}
              onClick={() => { select(p.resource_id); navigate(`/explorer/project/${p.resource_id}`); }}
            >
              <div className="accent" />
              <div className="rchead"><span className="rcicon">{p.icon}</span>{p.name}</div>
              <div className="rcdesc">{p.description}</div>
              <div className="rcmeta">
                <span>{p.member_count} connected resources</span>
                <span>{p.topic_ids.length} topics</span>
              </div>
            </div>
          ))}
          <div className="rescard ghost" onClick={() => setNewProject(true)} title="Create a Project through the real modeling API">
            <div className="ghostplus">＋</div>
            <div className="rchead" style={{ justifyContent: 'center' }}>New project</div>
            <div className="rcdesc" style={{ textAlign: 'center' }}>A business context — entities join it through Connections.</div>
          </div>
        </div>
        {newProject && <NewProjectModal onClose={() => setNewProject(false)} />}

        <div className="seclabel">All topics · {topics?.items.length ?? '…'}</div>
        <div className="cardgrid">
          {(topics?.items || []).map((t) => (
            <div
              key={t.resource_id} className="rescard" style={{ ['--ac' as string]: t.color }}
              onClick={() => { select(t.resource_id); navigate(`/explorer/topic/${t.resource_id}`); }}
            >
              <div className="accent" />
              <div className="rchead">{t.name}</div>
              <div className="rcdesc">{t.description}</div>
              <div className="rcmeta">
                <span>{fmt(t.entity_count)} entities</span>
                <span className={'kindtag ' + t.template.kind}>{t.template.kind}</span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ── level 1: one project ───────────────────────────────────────────── */
export function ProjectPage() {
  const { id = '' } = useParams();
  const navigate = useNavigate();
  const select = useManju((s) => s.select);
  const refreshTick = useManju((s) => s.refreshTick);
  const { data: p, error } = useAsync(() => api.project(id), [id, refreshTick]);

  if (error) return <div className="explorer"><div className="explorer-inner">Failed to load project: {error}</div></div>;
  if (!p) return <div className="explorer"><div className="explorer-inner">Loading…</div></div>;

  return (
    <div className="explorer">
      <div className="explorer-inner">
        <Crumbs trail={[{ label: 'Explorer', to: '/explorer' }, { label: p.name }]} />
        <div className="pagehead">
          <div>
            <div className="ptitle"><span>{p.icon}</span>{p.name} <span className="typebadge project">project</span></div>
            <div className="pdesc">{p.description}</div>
            <div className="meta">
              <span className="chip static">{p.member_count} connected resources</span>
              <span className="chip static">{p.topics.length} topics</span>
              <span className="chip" onClick={() => select(p.resource_id)}>Open panel →</span>
            </div>
          </div>
        </div>

        <div className="seclabel">Topics in this project</div>
        <div className="cardgrid">
          {p.topics.map((t) => (
            <div
              key={t.resource_id} className="rescard" style={{ ['--ac' as string]: t.color || '#0891b2' }}
              onClick={() => { select(t.resource_id); navigate(`/explorer/topic/${t.resource_id}`); }}
            >
              <div className="accent" />
              <div className="rchead">{t.name}</div>
              <div className="rcmeta" style={{ marginTop: 8 }}>
                <span><b>{t.member_entity_count}</b> in project</span>
                <span>{t.entity_count} total</span>
              </div>
            </div>
          ))}
        </div>

        <div className="seclabel">Connected entities · {p.members.length}</div>
        <div className="tablewrap">
          <table className="data">
            <thead><tr><th>Name</th><th>Topic</th><th>Connections</th><th>Description</th></tr></thead>
            <tbody>
              {p.members.slice().sort((a, b) => b.salience - a.salience).map((m) => (
                <tr key={m.resource_id} onClick={() => select(m.resource_id)}>
                  <td style={{ fontWeight: 600 }}>{m.name}</td>
                  <td className="mono">{m.topic_id.replace('top-', '')}</td>
                  <td>{m.salience}</td>
                  <td style={{ color: 'var(--muted)', fontSize: 12 }}>{m.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/* ── level 2: one topic, searchable entity table ────────────────────── */
export function TopicPage() {
  const { id = '' } = useParams();
  const select = useManju((s) => s.select);
  const refreshTick = useManju((s) => s.refreshTick);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [sort, setSort] = useState<'salience' | 'name'>('salience');
  const dq = useDebounced(search, 250);
  const PAGE = 25;

  const { data: t, error } = useAsync(() => api.topic(id), [id, refreshTick]);
  const { data: ents } = useAsync(
    () => api.topicEntities(id, { search: dq, limit: PAGE, offset: page * PAGE, sort }),
    [id, dq, page, sort, refreshTick]
  );

  if (error) return <div className="explorer"><div className="explorer-inner">Failed to load topic: {error}</div></div>;
  if (!t) return <div className="explorer"><div className="explorer-inner">Loading…</div></div>;
  const total = ents?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE));

  return (
    <div className="explorer">
      <div className="explorer-inner">
        <Crumbs trail={[{ label: 'Explorer', to: '/explorer' }, { label: t.name }]} />
        <div className="pagehead">
          <div>
            <div className="ptitle">{t.name} <span className="typebadge topic">topic</span></div>
            <div className="pdesc">{t.description}</div>
            <div className="meta">
              <span className="chip static"><span className="dot" style={{ background: t.color }} />{fmt(t.entity_count)} entities</span>
              <span className="chip static">template: {t.template.kind}{t.template.identity_key ? ` · key ${t.template.identity_key}` : ''}</span>
              <span className="chip" onClick={() => select(t.resource_id)}>Open panel →</span>
            </div>
          </div>
        </div>

        <div className="seclabel">Governing template</div>
        <div className="srcgrid">
          {t.sources.map((s) => <SourceCard key={s.source_id} s={s} />)}
        </div>

        <div className="seclabel">Entities</div>
        <div className="listtools">
          <input
            type="search" placeholder={`Search ${t.name.toLowerCase()}…`} value={search}
            onChange={(e) => { setSearch(e.target.value); setPage(0); }}
          />
          <select value={sort} onChange={(e) => { setSort(e.target.value as 'salience' | 'name'); setPage(0); }}
            style={{ padding: '7px 10px', border: '1px solid var(--line)', borderRadius: 8, background: 'var(--panel)', fontSize: 12.5 }}>
            <option value="salience">Sort: most connected</option>
            <option value="name">Sort: name</option>
          </select>
          <span className="count">{total} match{total === 1 ? '' : 'es'}</span>
        </div>
        <div className="tablewrap">
          <table className="data">
            <thead><tr><th>Name</th><th>Connections</th><th>Description</th></tr></thead>
            <tbody>
              {(ents?.items || []).map((e) => (
                <tr key={e.resource_id} onClick={() => select(e.resource_id)}>
                  <td style={{ fontWeight: 600 }}>{e.name}</td>
                  <td>{e.salience}</td>
                  <td style={{ color: 'var(--muted)', fontSize: 12 }}>{e.description}</td>
                </tr>
              ))}
              {ents && ents.items.length === 0 && (
                <tr><td colSpan={3} style={{ color: 'var(--muted)', textAlign: 'center', padding: 22 }}>No entities match.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {pages > 1 && (
          <div className="pager">
            <button disabled={page === 0} onClick={() => setPage(page - 1)}>‹ Prev</button>
            <span>page {page + 1} / {pages}</span>
            <button disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next ›</button>
          </div>
        )}
      </div>
    </div>
  );
}
