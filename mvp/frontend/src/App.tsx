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
import { InboxDrawer } from './panels/InboxDrawer';
import { Wizard } from './onboarding/Wizard';
import { StartupOverlay } from './startup/StartupOverlay';

function Logo() {
  /* company logo (asset/company_logo.png → squared by scripts/prepare-assets.mjs) */
  return <img src="/company_logo.png" alt="Company logo" width="26" height="26" style={{ display: 'block' }} />;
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
          {(data?.items || []).map((h) => (
            <div key={h.resource_id} className="gsrow" onClick={() => { open_(h); setOpen(false); setQ(''); }}>
              <span className={'typebadge ' + h.resource_type}>{h.resource_type}</span>
              <div style={{ minWidth: 0 }}>
                <div className="nm">{h.name}</div>
                <div className="sn">{h.snippet}</div>
              </div>
            </div>
          ))}
          {data && data.items.length === 0 && <div className="gsempty">No resources match “{q}”.</div>}
        </div>
      )}
    </div>
  );
}

export default function App() {
  const { selectedId, select, projectScope, setProjectScope, inboxOpen, setInboxOpen, wizardOpen, setWizardOpen, theme, setTheme, refreshTick } = useManju();
  const curtain = useViewCurtain();
  const { data: org } = useAsync(() => api.org(), []);

  /* theme → <html data-theme> so every CSS token flips */
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const { data: projects } = useAsync(() => api.projects(), [refreshTick]);
  const { data: pending } = useAsync(() => api.candidates('pending'), [refreshTick]);

  /* mirror selection → URL (?selected=<resource_id>); the boot read happens in the store */
  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    if ((sp.get('selected') || null) === (selectedId || null)) return;
    if (selectedId) sp.set('selected', selectedId);
    else sp.delete('selected');
    window.history.replaceState(null, '', window.location.pathname + (sp.toString() ? '?' + sp : ''));
  }, [selectedId]);

  const pendingCount = pending?.items.length || 0;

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
        <GlobalSearch />
        <button
          className="tbtn icon" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          title={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {theme === 'dark' ? '☀️' : '🌙'}
        </button>
        <button className="tbtn" onClick={() => setInboxOpen(true)} title="AI connection candidates awaiting review">
          ✦ Candidates
          {pendingCount > 0 && <span className="badge">{pendingCount}</span>}
        </button>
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
          </Routes>
          <AskDock />
        </div>
        {selectedId && <ResourcePanel resourceId={selectedId} onClose={() => select(null)} />}
      </div>

      {inboxOpen && <InboxDrawer onClose={() => setInboxOpen(false)} />}
      {wizardOpen && <Wizard onClose={() => setWizardOpen(false)} />}
      {curtain.job && <Curtain job={curtain.job} navigate={curtain.navigate} onDone={curtain.clear} />}
      <StartupOverlay />
    </div>
  );
}
