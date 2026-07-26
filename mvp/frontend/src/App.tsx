import { useEffect, useRef, useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { Curtain, useViewCurtain } from './transition/ViewTransition';
import { api } from './api/client';
import { useAsync, useDebounced, useOpenResource } from './hooks';
import { useManju } from './state/store';
import { ExplorerHome, ProjectPage, TopicPage } from './views/explorer/ExplorerView';
import { TwinView } from './views/twin/TwinView';
import { SphereView } from './views/sphere/SphereView';
import { ResourcePanel } from './panels/ResourcePanel';
import { AskDock } from './panels/AskDock';
import { Wizard } from './onboarding/Wizard';
import { ToolsMenu, TOOL_PANELS } from './tools/ToolsMenu';
import { AI_USAGE_ROUTE, AiUsagePage } from './tools/AiUsagePage';
import { StartupOverlay } from './startup/StartupOverlay';
import { probeCapabilities } from './api/v1/capabilities';

function Logo() {
  /* company logo (asset/company_logo.png → squared by scripts/prepare-assets.mjs) */
  return <img src="/company_logo.png" alt="Company logo" width="26" height="26" style={{ display: 'block' }} />;
}

/* Live backend capability readout: /health reachability plus which search
   stages the connected backend can actually serve right now. */
function HealthDot() {
  const refreshTick = useManju((s) => s.refreshTick);
  const { data: caps } = useAsync(() => probeCapabilities(true), [refreshTick]);
  if (!caps) return null;
  const label = !caps.online ? 'offline' : caps.semanticAvailable ? 'semantic' : 'lexical';
  const title = !caps.online
    ? 'Backend /health is unreachable'
    : [
        'Backend online.',
        caps.semanticAvailable
          ? 'Search: exact → lexical → semantic (vector fallback live).'
          : `Search: exact → lexical only${caps.degradedReason ? ` (${caps.degradedReason.replace(/_/g, ' ')})` : ''}.`,
        caps.cardsSeen ? 'Semantic Cards: projected summaries visible.' : 'Semantic Cards: generation pending.',
        'Ask engine: simulated (Retrieval Gateway not in this milestone).'
      ].join(' ');
  return (
    <span className="healthdot" title={title}>
      <span className={'hd ' + (caps.online ? 'ok' : 'down')} />
      {label}
    </span>
  );
}

/* Staged Resource Finder telemetry: which stage answered (exact → lexical →
   semantic) and whether the semantic fallback is available or degraded. */
function SearchStageBadge({ mode, semanticAvailable, degradedReason }: {
  mode?: string; semanticAvailable?: boolean; degradedReason?: string | null;
}) {
  if (!mode) return null;
  const stages = ['exact', 'lexical', 'semantic'] as const;
  const reached = stages.indexOf(mode as typeof stages[number]);
  return (
    <div className="gsstage" title={degradedReason
      ? `Semantic fallback degraded: ${degradedReason.replace(/_/g, ' ')}`
      : `Answered by the ${mode} stage of the staged Resource Finder`}>
      {stages.map((s, i) => (
        <span key={s} className={'stg' + (i === reached ? ' on' : i < reached ? ' passed' : '')}>{s}</span>
      ))}
      <span
        className={'semdot ' + (degradedReason ? 'bad' : semanticAvailable ? 'ok' : 'off')}
        title={degradedReason ? degradedReason.replace(/_/g, ' ') : semanticAvailable ? 'semantic vectors available' : 'semantic not attempted'}
      />
    </div>
  );
}

function GlobalSearch() {
  const [q, setQ] = useState('');
  const dq = useDebounced(q, 220);
  const [open, setOpen] = useState(false);
  const open_ = useOpenResource();
  const box = useRef<HTMLDivElement>(null);
  const { data } = useAsync(async () => (dq.trim().length >= 2 ? api.search(dq, undefined, 10) : { items: [] }), [dq]);

  useEffect(() => {
    const onDoc = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  return (
    <div className="gsearch" ref={box}>
      <span className="icon">⌕</span>
      <input
        placeholder="Search projects, topics, entities…"
        value={q}
        onChange={(e) => { setQ(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
      />
      {open && q.trim().length >= 2 && (
        <div className="gsresults">
          {'mode' in (data ?? {}) && (
            <SearchStageBadge
              mode={(data as { mode?: string }).mode}
              semanticAvailable={(data as { semantic_available?: boolean }).semantic_available}
              degradedReason={(data as { degraded_reason?: string | null }).degraded_reason}
            />
          )}
          {(data?.items || []).map((h) => (
            <div key={h.resource_id} className="gsrow" onClick={() => { open_(h); setOpen(false); setQ(''); }}>
              <span className={'typebadge ' + h.resource_type}>{h.resource_type}</span>
              <div style={{ minWidth: 0 }}>
                <div className="nm">{h.name}</div>
                <div className="sn">{h.snippet}</div>
              </div>
              {h.match_kind === 'semantic' && <span className="matchkind" title="Found by vector similarity, not text match">≈</span>}
            </div>
          ))}
          {data && data.items.length === 0 && <div className="gsempty">No resources match “{q}”.</div>}
        </div>
      )}
    </div>
  );
}

export default function App() {
  const { selectedId, select, projectScope, setProjectScope, wizardOpen, setWizardOpen, theme, setTheme, refreshTick } = useManju();
  const curtain = useViewCurtain();
  const { data: org } = useAsync(() => api.org(), []);
  const onToolsPage = TOOL_PANELS.some((panel) => curtain.pathname.startsWith(panel.route));

  /* theme → <html data-theme> so every CSS token flips */
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const { data: projects } = useAsync(() => api.projects(), [refreshTick]);

  /* mirror selection → URL (?selected=<resource_id>); the boot read happens in the store */
  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    if ((sp.get('selected') || null) === (selectedId || null)) return;
    if (selectedId) sp.set('selected', selectedId);
    else sp.delete('selected');
    window.history.replaceState(null, '', window.location.pathname + (sp.toString() ? '?' + sp : ''));
  }, [selectedId]);

  return (
    <div className="app">
      <div className="topbar">
        <div className="brand">
          <div className="logo"><Logo /></div>
          <div>
            <div className="brandname">Manju</div>
            <div className="brandsub">{org ? org.name : 'Semantic Twin'}</div>
          </div>
        </div>
        <nav className="viewnav">
          {([['/twin', '🏭 Digital Twin'], ['/sphere', '🌐 Sphere'], ['/explorer', '☰ Explorer']] as const).map(([to, label]) => (
            <button key={to} className={curtain.pathname.startsWith(to) ? 'on' : ''} onClick={() => curtain.go(to)}>
              {label}
            </button>
          ))}
        </nav>
        <div className="scopepick">
          <span>Project</span>
          <select value={projectScope} onChange={(e) => setProjectScope(e.target.value)}>
            <option value="all">All projects · whole org</option>
            {(projects?.items || []).map((p) => (
              <option key={p.resource_id} value={p.resource_id}>{p.icon} {p.name}</option>
            ))}
          </select>
        </div>
        <div className="spacer" />
        <HealthDot />
        <GlobalSearch />
        <button
          className="tbtn icon" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {theme === 'dark' ? '☀️' : '🌙'}
        </button>
        <ToolsMenu />
        <button className="tbtn primary" onClick={() => setWizardOpen(true)}>+ Add data</button>
      </div>

      <div className="main">
        <div className="viewhost">
          <Routes>
            <Route path="/" element={<Navigate to="/twin" replace />} />
            <Route path="/twin" element={<TwinView />} />
            <Route path="/sphere" element={<SphereView />} />
            <Route path="/explorer" element={<ExplorerHome />} />
            <Route path="/explorer/project/:id" element={<ProjectPage />} />
            <Route path="/explorer/topic/:id" element={<TopicPage />} />
            <Route path={AI_USAGE_ROUTE} element={<AiUsagePage />} />
          </Routes>
          {/* Ask is a question about the workspace; it has nothing to say on a
              tools page, and the dock would float over its footer. */}
          {!onToolsPage && <AskDock />}
        </div>
        {selectedId && <ResourcePanel resourceId={selectedId} onClose={() => select(null)} />}
      </div>

      {wizardOpen && <Wizard onClose={() => setWizardOpen(false)} />}
      {curtain.job && <Curtain job={curtain.job} navigate={curtain.navigate} onDone={curtain.clear} />}
      <StartupOverlay />
    </div>
  );
}
