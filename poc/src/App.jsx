import React from 'react';
import { NodeIcon } from './icons.jsx';
import { NODES, EDGES, LAYERS, STATUS, PENDING } from './data/system.js';
import { DEPLOYS } from './data/deploy.js';
import DIAGRAM from './data/diagram.json';
import CoreModel from './views/CoreModel.jsx';
import Journey from './views/Journey.jsx';

/* Three graphs for the team, plus the deployment bindings:
     1 · Core Model      — the Semantic Twin every other page assumes
     2 · System Design   — what is running today and what is not
     3 · User Journey    — what a person can actually trigger
     4 · Deployment      — where it all physically runs
   The ontology sphere that used to live here now ships in the MVP frontend. */

const TABS = [
  { id: 'model', ix: 'G1', name: 'Core Model' },
  { id: 'system', ix: 'G2', name: 'System Design' },
  { id: 'journey', ix: 'G3', name: 'User Journey' },
  { id: 'deploy', ix: 'G4', name: 'Deployment' }
];

const NW = 236, NH = 104;

/* a category (zone) implies the accent an added node wears */
const GROUP_FOR = { ui: 'frontend', api: 'control', work: 'process', store: 'storage', ext: 'external' };
const EMPTY_DIAGRAM = { positions: {}, customNodes: [], nodeEdits: {}, removedNodes: {}, customEdges: [], removedEdges: {} };
const EDGE_KINDS = [{ k: '', label: 'plain call' }, { k: 'out', label: 'outbox lease' }, { k: 'proj', label: 'projection write' }];

export default class App extends React.Component {
  constructor(props) {
    super(props);
    this.defPos = {};
    this.livePos = {};
    this._drag = { mode: null, id: null, sx: 0, sy: 0, opx: 0, opy: 0, moved: false };
    this.state = {
      tab: 'model',
      positions: {}, pan: { x: 64, y: 30 }, zoom: 0.6,
      selected: null, filter: 'all', pendingOpen: false,
      /* live edits to the system diagram — persisted, exportable */
      customNodes: [], nodeEdits: {}, removedNodes: {}, customEdges: [], removedEdges: {},
      editor: null, linkDraft: { peer: '', dir: 'out', k: '' },
      journeyMode: 'onboarding',
      /* savedJson is the diagram as it was last written to disk — the diff
         against it is what "unsaved" means */
      savedJson: '', savedAt: null, saving: false, justSaved: false,
      deployScn: 'saas'
    };
  }

  /* everything that makes up "the diagram as this person edited it" */
  DIAGRAM_KEYS = ['positions', 'customNodes', 'nodeEdits', 'removedNodes', 'customEdges', 'removedEdges'];

  /* ---------- persistence ---------- */
  componentDidMount() {
    const restored = this.readStored();
    if (restored) this.setState((st) => ({ ...st, ...restored, selected: null, pendingOpen: false, editor: null }), () => this.hydrateFromFile());
    else this.hydrateFromFile();
    this._wire();
    requestAnimationFrame(() => {
      this.applyTransforms();
      if (this.state.tab === 'system') setTimeout(() => this.zoomFit(), 60);
    });
  }
  componentDidUpdate() { this.applyTransforms(); }
  componentWillUnmount() {
    clearTimeout(this._savedT);
    if (this._winWired) {
      window.removeEventListener('pointermove', this._onMove);
      window.removeEventListener('pointerup', this._onUp);
    }
  }
  /* Two places hold a diagram: this browser, and the file committed in the repo.
     Newest save wins — except that unsaved local work is never overwritten. */
  readStored() {
    let local = null;
    try {
      const raw = localStorage.getItem('manju-poc-v2');
      if (raw) local = JSON.parse(raw);
    } catch (e) { /* private mode or corrupt entry */ }
    const fileAt = DIAGRAM.savedAt || null;
    const localDirty = !!local && this.diagramPayload(local) !== (local.savedJson || '');
    const preferFile = !!fileAt && !localDirty && (!local || !local.savedAt || fileAt > local.savedAt);
    if (!preferFile) return local;
    const out = { savedAt: fileAt, savedJson: this.diagramPayload(DIAGRAM) };
    this.DIAGRAM_KEYS.forEach((k) => { out[k] = DIAGRAM[k] || EMPTY_DIAGRAM[k]; });
    /* the file carries the diagram, not this person's viewport */
    if (local) ['tab', 'pan', 'zoom', 'filter', 'deployScn'].forEach((k) => { if (local[k] !== undefined) out[k] = local[k]; });
    return out;
  }
  /* The imported diagram.json is a build-time snapshot, and the dev watcher
     deliberately ignores that file so saving does not bounce the page — so ask
     the dev server for the current one. This is also how a teammate's save (or a
     git pull) is picked up: newest save wins, unsaved local work always wins. */
  async hydrateFromFile() {
    let file = null;
    try {
      const res = await fetch('/api/diagram');
      if (res.ok) file = await res.json();
    } catch (e) { /* static build — the imported baseline is all there is */ }
    if (!file || !file.savedAt) return;
    if (this.isDirty()) return;
    if (this.state.savedAt && !(file.savedAt > this.state.savedAt)) return;
    const patch = { savedAt: file.savedAt, savedJson: this.diagramPayload(file) };
    this.DIAGRAM_KEYS.forEach((k) => { patch[k] = file[k] || EMPTY_DIAGRAM[k]; });
    this.livePos = {}; this.defPos = {};
    this.set(patch);
  }
  /* the exact bytes Save writes — also the yardstick for "has anything changed" */
  diagramPayload(src) {
    const from = src || this.state;
    const out = {};
    this.DIAGRAM_KEYS.forEach((k) => { out[k] = from[k] || EMPTY_DIAGRAM[k]; });
    return JSON.stringify(out);
  }
  /* before the first save there is nothing to compare against, so an untouched
     diagram counts as clean rather than as one big pending change */
  isDirty() { return this.diagramPayload() !== (this.state.savedJson || this.diagramPayload(EMPTY_DIAGRAM)); }

  persist() {
    const { tab, pan, zoom, filter, deployScn, journeyMode, savedJson, savedAt } = this.state;
    const out = { tab, pan, zoom, filter, deployScn, journeyMode, savedJson, savedAt };
    this.DIAGRAM_KEYS.forEach((k) => { out[k] = this.state[k]; });
    try { localStorage.setItem('manju-poc-v2', JSON.stringify(out)); } catch (e) { /* private mode */ }
  }
  set(patch, cb) { this.setState(patch, () => { this.persist(); cb && cb(); }); }

  goTab(tab) {
    this.set({ tab, selected: null, pendingOpen: false }, () => {
      if (tab === 'system') requestAnimationFrame(() => { this.applyTransforms(); this.zoomFit(); });
    });
  }

  /* ---------- the edited diagram ---------- */
  /* built-ins minus removals, with per-node overrides applied, plus additions */
  nodes() {
    const s = this.state;
    const base = NODES.filter((n) => !s.removedNodes[n.id])
      .map((n) => (s.nodeEdits[n.id] ? { ...n, ...s.nodeEdits[n.id] } : n));
    return [...base, ...s.customNodes];
  }
  edges() {
    const s = this.state;
    const ids = new Set(this.nodes().map((n) => n.id));
    return [...EDGES, ...s.customEdges]
      .filter((e) => ids.has(e.f) && ids.has(e.t) && !s.removedEdges[e.f + '__' + e.t]);
  }
  nodeById(id) { return this.nodes().find((n) => n.id === id) || null; }
  isCustom(id) { return this.state.customNodes.some((n) => n.id === id); }
  editCount() {
    const s = this.state;
    return s.customNodes.length + Object.keys(s.removedNodes).length + Object.keys(s.nodeEdits).length
      + s.customEdges.length + Object.keys(s.removedEdges).length;
  }

  /* ---------- add / edit / remove ---------- */
  openAdd() { this.set({ editor: { mode: 'add', id: null, draft: { name: '', sub: '', what: '', layer: 'api', st: 'planned', links: [] } }, selected: null, pendingOpen: false }); }
  openEdit(id) {
    const n = this.nodeById(id);
    if (!n) return;
    this.set({ editor: { mode: 'edit', id, draft: { name: n.name, sub: n.sub || '', what: n.what || '', layer: n.layer, st: n.st, links: [] } } });
  }
  /* updater form: two chip toggles inside one React batch must not clobber each other */
  setDraft(patch) {
    this.setState((st) => (st.editor ? { editor: { ...st.editor, draft: { ...st.editor.draft, ...patch } } } : null));
  }
  toggleDraftLink(id) {
    this.setState((st) => {
      if (!st.editor) return null;
      const cur = st.editor.draft.links;
      const links = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
      return { editor: { ...st.editor, draft: { ...st.editor.draft, links } } };
    });
  }
  /* drop a new node at the foot of its own category column, so the zone box
     grows downward instead of swallowing its neighbours */
  spawnPos(layer) {
    this.ensureDefaults();
    const peers = this.nodes().filter((n) => n.layer === layer);
    if (peers.length) {
      let x0 = 1e9, y1 = -1e9;
      peers.forEach((n) => {
        const p = this.effPos(n.id);
        if (p.x < x0) x0 = p.x;
        if (p.y + NH > y1) y1 = p.y + NH;
      });
      return { x: Math.round(x0), y: Math.round(y1 + 34) };
    }
    const c = this._canvas;
    const r = c ? c.getBoundingClientRect() : { width: 900, height: 600 };
    const { pan, zoom } = this.state;
    return { x: Math.round((r.width / 2 - pan.x) / zoom - NW / 2), y: Math.round((r.height / 2 - pan.y) / zoom - NH / 2) };
  }
  /* pan the new node into view without disturbing the zoom the user chose */
  centerOn(id) {
    const c = this._canvas;
    if (!c) return;
    const r = c.getBoundingClientRect();
    const p = this.effPos(id);
    const { zoom } = this.state;
    this.set({ pan: { x: r.width / 2 - (p.x + NW / 2) * zoom, y: r.height / 2 - (p.y + NH / 2) * zoom } });
  }
  saveNode() {
    const e = this.state.editor;
    if (!e) return;
    const d = e.draft;
    const name = d.name.trim();
    if (!name) return;
    const patch = { name, sub: d.sub.trim(), what: d.what.trim(), layer: d.layer, st: d.st, g: GROUP_FOR[d.layer] };
    if (e.mode === 'edit') {
      if (this.isCustom(e.id)) this.set({ customNodes: this.state.customNodes.map((n) => (n.id === e.id ? { ...n, ...patch } : n)), editor: null });
      else this.set({ nodeEdits: { ...this.state.nodeEdits, [e.id]: { ...(this.state.nodeEdits[e.id] || {}), ...patch } }, editor: null });
      return;
    }
    const id = 'x-' + Date.now().toString(36);
    const p = this.spawnPos(d.layer);
    this.defPos[id] = p;
    this.set({
      customNodes: [...this.state.customNodes, { id, custom: true, x: p.x, y: p.y, ...patch }],
      customEdges: [...this.state.customEdges, ...d.links.map((t) => ({ f: id, t, k: '' }))],
      editor: null, selected: id
    }, () => this.centerOn(id));
  }
  removeNode(id) {
    const s = this.state;
    if (this.isCustom(id)) {
      this.set({
        customNodes: s.customNodes.filter((n) => n.id !== id),
        customEdges: s.customEdges.filter((e) => e.f !== id && e.t !== id),
        selected: null, editor: null
      });
    } else {
      /* built-ins are hidden, not destroyed — "Reset diagram" brings them back */
      this.set({ removedNodes: { ...s.removedNodes, [id]: 1 }, selected: null, editor: null });
    }
  }
  addEdge() {
    const { selected, linkDraft } = this.state;
    const peer = linkDraft.peer;
    if (!selected || !peer || peer === selected) return;
    const f = linkDraft.dir === 'out' ? selected : peer;
    const t = linkDraft.dir === 'out' ? peer : selected;
    const rm = { ...this.state.removedEdges };
    delete rm[f + '__' + t];
    /* re-drawing a wire that was deleted just un-suppresses the original — adding a
       custom twin on top of it would render the same key twice */
    const already = EDGES.some((e) => e.f === f && e.t === t)
      || this.state.customEdges.some((e) => e.f === f && e.t === t);
    this.set({
      removedEdges: rm,
      customEdges: already ? this.state.customEdges : [...this.state.customEdges, { f, t, k: linkDraft.k }],
      linkDraft: { peer: '', dir: linkDraft.dir, k: linkDraft.k }
    });
  }
  removeEdge(f, t) {
    const s = this.state;
    if (s.customEdges.some((e) => e.f === f && e.t === t)) this.set({ customEdges: s.customEdges.filter((e) => !(e.f === f && e.t === t)) });
    else this.set({ removedEdges: { ...s.removedEdges, [f + '__' + t]: 1 } });
  }
  /* Write the diagram into the repo. localStorage already survives a reboot, but
     only for this browser on this port — the file survives everything and can be
     committed, so the team sees the same diagram. */
  async saveDiagram() {
    if (this.state.saving) return;
    const body = this.diagramPayload();
    this.set({ saving: true });
    try {
      const res = await fetch('/api/diagram', { method: 'POST', headers: { 'content-type': 'application/json' }, body });
      const out = await res.json().catch(() => ({}));
      if (!res.ok || !out.ok) throw new Error(out.error || res.statusText || 'save failed');
      this.set({ saving: false, savedJson: body, savedAt: out.savedAt, justSaved: true });
      clearTimeout(this._savedT);
      this._savedT = setTimeout(() => this.set({ justSaved: false }), 2400);
    } catch (e) {
      this.set({ saving: false });
      /* a static build has no dev server to write the file — hand back a download
         rather than silently dropping the work */
      window.alert('Could not write poc/src/data/diagram.json.\n\n'
        + 'Saving to the repo needs the dev server (npm run dev). Downloading the diagram instead — '
        + 'you can put it back with ⤒ Import.\n\n' + String((e && e.message) || e));
      this.exportDiagram();
    }
  }

  /* ---------- export / import ---------- */
  exportDiagram() {
    const payload = { manju: 'system-design', version: 1, savedAt: new Date().toISOString() };
    this.DIAGRAM_KEYS.forEach((k) => { payload[k] = this.state[k]; });
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'manju-system-design.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  importDiagram(file) {
    if (!file) return;
    const r = new FileReader();
    r.onload = () => {
      let patch = null;
      try {
        const j = JSON.parse(String(r.result));
        patch = {};
        this.DIAGRAM_KEYS.forEach((k) => { if (j[k]) patch[k] = j[k]; });
        if (!Object.keys(patch).length) patch = null;
      } catch (e) { patch = null; }
      if (!patch) { window.alert('That file is not a Manju system-design export.'); return; }
      this.livePos = {}; this.defPos = {};
      this.set({ ...patch, selected: null, editor: null }, () => this.zoomFit());
    };
    r.readAsText(file);
  }

  /* ---------- system-design layout ---------- */
  visible(n) { const f = this.state.filter; return f === 'all' || n.st === f; }
  effPos(id) { return this.livePos[id] || this.state.positions[id] || this.defPos[id] || { x: 0, y: 0 }; }
  ensureDefaults() {
    const XS = 1.02, YS = 1.34;
    /* added nodes already carry world coordinates; built-ins use the grid */
    this.nodes().forEach((d) => {
      if (!this.defPos[d.id]) this.defPos[d.id] = d.custom ? { x: d.x, y: d.y } : { x: d.x * XS, y: d.y * YS };
    });
  }
  applyTransforms() {
    this.ensureDefaults();
    const world = this._world;
    if (!world) return;
    const { pan, zoom } = this.state;
    world.style.transform = `translate(${pan.x}px,${pan.y}px) scale(${zoom})`;
    const zb = {};
    world.querySelectorAll('.anode').forEach((el) => {
      const p = this.effPos(el.dataset.id);
      el.style.transform = `translate(${p.x}px,${p.y}px)`;
      const lay = el.dataset.layer;
      if (lay) {
        const g = zb[lay] || (zb[lay] = { x0: 1e9, y0: 1e9, x1: -1e9, y1: -1e9 });
        if (p.x < g.x0) g.x0 = p.x;
        if (p.y < g.y0) g.y0 = p.y;
        if (p.x + NW > g.x1) g.x1 = p.x + NW;
        if (p.y + NH > g.y1) g.y1 = p.y + NH;
      }
    });
    const PX = 30, PT = 40, PB = 26;
    world.querySelectorAll('.zonebox').forEach((el) => {
      const g = zb[el.dataset.zone];
      if (!g || g.x0 > g.x1) { el.style.display = 'none'; return; }
      el.style.display = 'block';
      el.style.left = (g.x0 - PX) + 'px';
      el.style.top = (g.y0 - PT) + 'px';
      el.style.width = (g.x1 - g.x0 + PX * 2) + 'px';
      el.style.height = (g.y1 - g.y0 + PT + PB) + 'px';
    });
    const center = (id) => { const p = this.effPos(id); return { x: p.x + NW / 2, y: p.y + NH / 2 }; };
    this._edges && this._edges.querySelectorAll('path[data-edge]').forEach((pa) => {
      const [f, t] = pa.dataset.edge.split('__');
      const a = center(f), b = center(t);
      const dx = Math.max(46, Math.abs(b.x - a.x) / 2);
      pa.setAttribute('d', `M ${a.x} ${a.y} C ${a.x + dx} ${a.y} ${b.x - dx} ${b.y} ${b.x} ${b.y}`);
    });
  }
  autoLayout() { this.livePos = {}; this.set({ positions: {} }); }
  zoomBy(f, cx, cy) {
    const c = this._canvas;
    const r = c ? c.getBoundingClientRect() : { width: 900, height: 600 };
    cx = cx == null ? r.width / 2 : cx;
    cy = cy == null ? r.height / 2 : cy;
    const { pan, zoom } = this.state;
    const nz = Math.min(1.8, Math.max(0.24, zoom * f));
    const wx = (cx - pan.x) / zoom, wy = (cy - pan.y) / zoom;
    this.set({ zoom: nz, pan: { x: cx - wx * nz, y: cy - wy * nz } });
  }
  zoomFit() {
    const c = this._canvas;
    if (!c) return;
    const r = c.getBoundingClientRect();
    let minX = 1e9, minY = 1e9, maxX = -1e9, maxY = -1e9;
    this.nodes().forEach((n) => {
      const p = this.effPos(n.id);
      minX = Math.min(minX, p.x); minY = Math.min(minY, p.y);
      maxX = Math.max(maxX, p.x + NW); maxY = Math.max(maxY, p.y + NH);
    });
    if (minX > maxX) return;
    const pad = 70;
    const gw = maxX - minX + pad * 2, gh = maxY - minY + pad * 2;
    const zoom = Math.max(0.24, Math.min(1.1, Math.min(r.width / gw, r.height / gh)));
    this.set({ zoom, pan: { x: (r.width - gw * zoom) / 2 - (minX - pad) * zoom, y: (r.height - gh * zoom) / 2 - (minY - pad) * zoom } });
  }

  /* ---------- pointer wiring ---------- */
  _wire() {
    const c = this._canvas;
    if (!c) return;
    if (!c._awired) {
      c._awired = true;
      c.addEventListener('pointerdown', this._onDown);
      c.addEventListener('wheel', this._onWheel, { passive: false });
    }
    if (!this._winWired) {
      this._winWired = true;
      window.addEventListener('pointermove', this._onMove);
      window.addEventListener('pointerup', this._onUp);
    }
  }
  _onDown = (e) => {
    const c = this._canvas;
    if (!c) return;
    const d = this._drag;
    const node = e.target.closest('.anode');
    if (node) {
      d.mode = 'node'; d.id = node.dataset.id;
      const p = this.effPos(d.id);
      d.opx = p.x; d.opy = p.y; d.sx = e.clientX; d.sy = e.clientY; d.moved = false;
      c.classList.add('grab'); e.preventDefault();
    } else if (!e.target.closest('.detail,.zoomctl,.hint,.archtop,.pendsheet')) {
      d.mode = 'pan'; d.sx = e.clientX; d.sy = e.clientY;
      d.opx = this.state.pan.x; d.opy = this.state.pan.y; d.moved = false;
      c.classList.add('grab');
    }
  };
  _onMove = (e) => {
    const d = this._drag;
    if (!d.mode) return;
    const dx = e.clientX - d.sx, dy = e.clientY - d.sy;
    if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
    if (d.mode === 'node') { this.livePos[d.id] = { x: d.opx + dx / this.state.zoom, y: d.opy + dy / this.state.zoom }; this.applyTransforms(); }
    else if (d.mode === 'pan') { this.state.pan.x = d.opx + dx; this.state.pan.y = d.opy + dy; this.applyTransforms(); }
  };
  _onUp = (e) => {
    const d = this._drag, c = this._canvas;
    if (d.mode === 'node') {
      if (d.moved) { this.set({ positions: { ...this.state.positions, [d.id]: this.livePos[d.id] } }); delete this.livePos[d.id]; }
      else this.set({ selected: d.id });
    } else if (d.mode === 'pan') {
      if (d.moved) this.set({ pan: { ...this.state.pan } });
      else if (!e.target.closest('.anode')) this.set({ selected: null });
    }
    d.mode = null; d.id = null;
    c && c.classList.remove('grab');
  };
  _onWheel = (e) => {
    const c = this._canvas;
    if (!c) return;
    e.preventDefault();
    const r = c.getBoundingClientRect();
    this.zoomBy(e.deltaY < 0 ? 1.1 : 0.9, e.clientX - r.left, e.clientY - r.top);
  };

  /* ---------- pages ---------- */
  renderSystem() {
    const s = this.state;
    const nodes = this.nodes();
    const edges = this.edges();
    const byId = {};
    nodes.forEach((n) => { byId[n.id] = n; });
    const counts = { live: 0, partial: 0, planned: 0 };
    nodes.forEach((n) => { counts[n.st]++; });
    const sel = s.selected ? byId[s.selected] : null;
    /* clicking a node lights its wires and its immediate peers, and mutes the rest */
    const peers = new Set();
    if (sel) edges.forEach((e) => { if (e.f === sel.id) peers.add(e.t); if (e.t === sel.id) peers.add(e.f); });
    const selEdges = sel ? edges.filter((e) => e.f === sel.id || e.t === sel.id) : [];
    const edits = this.editCount();
    const dirty = this.isDirty();
    const ed = s.editor;

    return (
      <div className="sysarea">
        <div className="archtop">
          <span className="lbl">Show</span>
          <div className="seg">
            <button className={'segbtn' + (s.filter === 'all' ? ' on' : '')} onClick={() => this.set({ filter: 'all' })}>
              Everything <b>{nodes.length}</b>
            </button>
            {Object.keys(STATUS).map((k) => (
              <button key={k} className={'segbtn' + (s.filter === k ? ' on' : '')} onClick={() => this.set({ filter: k })}>
                <span className="segpip" style={{ background: STATUS[k].color }} />{STATUS[k].label} <b>{counts[k]}</b>
              </button>
            ))}
          </div>
          {edits > 0 && (
            <span className={'editbadge' + (dirty ? ' dirty' : '')}
              title={dirty
                ? 'Kept in this browser. Save to write them into the repo (poc/src/data/diagram.json).'
                : 'Written to poc/src/data/diagram.json — commit it to share the diagram.'}>
              ✎ {edits} edit{edits === 1 ? '' : 's'}
              {dirty ? ' · unsaved' : s.savedAt ? ' · saved ' + new Date(s.savedAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : ''}
            </span>
          )}
          <div className="spacer" />
          <button className="tbtn primary" onClick={() => this.openAdd()}>+ Add component</button>
          <button className="tbtn" onClick={() => this.set({ pendingOpen: !s.pendingOpen, selected: null })}>
            ⚑ Pending <b style={{ color: 'var(--amber)' }}>{PENDING.length}</b>
          </button>
          <button className="tbtn" onClick={() => this.exportDiagram()} title="Download this diagram as JSON — hand it to someone, or commit it as the new baseline">⤓ Export</button>
          <button className="tbtn" onClick={() => this._file && this._file.click()} title="Load a diagram exported earlier">⤒ Import</button>
          <input type="file" accept="application/json,.json" ref={(el) => { this._file = el; }} style={{ display: 'none' }}
            onChange={(e) => { this.importDiagram(e.target.files[0]); e.target.value = ''; }} />
          <button className="tbtn" onClick={() => this.autoLayout()} title="Send every node back to its default position">⊞ Tidy</button>
          <button className={'tbtn' + (s.justSaved ? ' ok' : dirty ? ' dirty' : '')} disabled={s.saving}
            onClick={() => this.saveDiagram()}
            title="Write this diagram into the repo (poc/src/data/diagram.json) so it outlives the browser and can be committed">
            {s.saving ? '⋯ Saving' : s.justSaved ? '✓ Saved' : '💾 Save'}
          </button>
        </div>
        <div className="canvaswrap">
        <div className="canvas" ref={(el) => { this._canvas = el; if (el) this._wire(); }}>
          <div className="gridbg" />
          <div className="world" ref={(el) => { this._world = el; }}>
            {LAYERS.map((l) => (
              <div key={l.id} className="zonebox" data-zone={l.id} style={{ '--zone': l.color }}>
                <div className="zonelabel">{l.name}</div>
              </div>
            ))}
            <svg className="aedges" ref={(el) => { this._edges = el; }}>
              <defs>
                <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M0,0 L8,4 L0,8 Z" fill="rgba(150,170,190,.5)" />
                </marker>
                <marker id="arrowhot" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M0,0 L8,4 L0,8 Z" fill="#3fe3d6" />
                </marker>
              </defs>
              {edges.map((e, i) => {
                const a = byId[e.f], b = byId[e.t];
                const live = a.st === 'live' && b.st === 'live';
                const shown = this.visible(a) && this.visible(b);
                const hot = !!sel && (e.f === sel.id || e.t === sel.id);
                const cls = 'aedge' + (e.k ? ' ' + e.k : '') + (live ? '' : ' pend')
                  + (shown ? '' : ' dim') + (sel ? (hot ? ' hot' : ' faded') : '');
                const key = e.f + '__' + e.t;
                return (
                  <g key={key}>
                    <path id={'ap-' + key} className={cls} data-edge={key} markerEnd={hot ? 'url(#arrowhot)' : 'url(#arrow)'} />
                    {live && shown && (!sel || hot) && (
                      <circle r="3" fill={e.k === 'out' ? '#e7b24d' : e.k === 'proj' ? '#a78bfa' : '#3fe3d6'} className="apulse">
                        <animateMotion dur={(2.6 + (i % 5) * 0.42).toFixed(2) + 's'} repeatCount="indefinite">
                          <mpath href={'#ap-' + key} />
                        </animateMotion>
                      </circle>
                    )}
                  </g>
                );
              })}
            </svg>
            {nodes.map((n) => (
              <div key={n.id} data-id={n.id} data-layer={n.layer}
                className={'anode g-' + n.g + ' st-' + n.st + (n.custom ? ' custom' : '')
                  + (s.selected === n.id ? ' sel' : '') + (this.visible(n) ? '' : ' dim')
                  + (peers.has(n.id) ? ' peer' : '')
                  + (sel && n.id !== sel.id && !peers.has(n.id) ? ' faded' : '')}>
                <div className="nicon"><NodeIcon iconKey={n.tech || n.id} /></div>
                <div className="nbody">
                  <span className="ngrp">{n.custom ? 'added' : n.g}</span>
                  <div className="nname">{n.name}</div>
                  <div className="nsub">{n.sub}</div>
                  {n.pending && <div className="ndesc">{n.pending.split('.')[0]}.</div>}
                </div>
                <span className="npip" style={{ background: STATUS[n.st].color }} title={STATUS[n.st].label} />
              </div>
            ))}
          </div>
          <div className="hint"><span><b>drag</b> node · <b>scroll</b> zoom · <b>drag bg</b> pan · <b>click</b> a node to light its connections</span></div>
          <div className="zoomctl">
            <button className="zbtn" onClick={() => this.zoomBy(1.15)}>+</button>
            <button className="zbtn" onClick={() => this.zoomBy(0.87)}>−</button>
            <button className="zbtn" onClick={() => this.zoomFit()}>⊡</button>
          </div>

          {sel && (
            <div className="detail">
              <button className="dclose" onClick={() => this.set({ selected: null })}>✕</button>
              <div className="dhead">
                <div className="dheadtop">
                  <div className={'nicon g-' + sel.g}><NodeIcon iconKey={sel.tech || sel.id} size={24} /></div>
                  <span className={'stchip st-' + sel.st}>{STATUS[sel.st].label}</span>
                  {sel.custom && <span className="stchip st-live" style={{ '--st': '#3fe3d6' }}>added</span>}
                </div>
                <div className="dname">{sel.name}</div>
                <div className="dsub">{sel.sub}</div>
                <div className="dactions">
                  <button className="tbtn" onClick={() => this.openEdit(sel.id)}>✎ Edit</button>
                  <button className="tbtn warn" onClick={() => this.removeNode(sel.id)}>✕ Remove</button>
                </div>
              </div>
              <div className="dbody">
                {sel.what && <div className="field"><div className="k">What it is</div><div className="v">{sel.what}</div></div>}
                {sel.pending && (
                  <div className="field"><div className="k">What is missing</div><div className="v warn">{sel.pending}</div></div>
                )}
                {sel.code && (
                  <div className="field"><div className="k">Where it lives</div><div className="v mono small">{sel.code}</div></div>
                )}
                <div className="field"><div className="k">Category</div>
                  <div className="v mono small">{(LAYERS.find((l) => l.id === sel.layer) || {}).name}</div></div>

                <div className="field">
                  <div className="k">Connections <b>{selEdges.length}</b></div>
                  {selEdges.map((e) => {
                    const out = e.f === sel.id;
                    const peer = byId[out ? e.t : e.f];
                    return (
                      <div key={e.f + '__' + e.t} className="connrow">
                        <span className="conndir">{out ? '→' : '←'}</span>
                        <span className="connnm">{peer.name}</span>
                        {e.k && <span className="connk">{e.k === 'out' ? 'outbox' : 'projection'}</span>}
                        <button className="rx" title="Remove this connection" onClick={() => this.removeEdge(e.f, e.t)}>✕</button>
                      </div>
                    );
                  })}
                  {!selEdges.length && <div className="connempty">Nothing wired up yet.</div>}
                  <div className="connadd">
                    <button className="dirbtn" title="Flip direction"
                      onClick={() => this.set({ linkDraft: { ...s.linkDraft, dir: s.linkDraft.dir === 'out' ? 'in' : 'out' } })}>
                      {s.linkDraft.dir === 'out' ? 'this →' : '← this'}
                    </button>
                    <select className="stsel" value={s.linkDraft.peer}
                      onChange={(e) => this.set({ linkDraft: { ...s.linkDraft, peer: e.target.value } })}>
                      <option value="">connect to…</option>
                      {nodes.filter((n) => n.id !== sel.id).map((n) => (
                        <option key={n.id} value={n.id}>{n.name}</option>
                      ))}
                    </select>
                    <select className="stsel" value={s.linkDraft.k}
                      onChange={(e) => this.set({ linkDraft: { ...s.linkDraft, k: e.target.value } })}>
                      {EDGE_KINDS.map((o) => <option key={o.k} value={o.k}>{o.label}</option>)}
                    </select>
                    <button className="addbtn" disabled={!s.linkDraft.peer} onClick={() => this.addEdge()}>+</button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {s.pendingOpen && (
            <div className="pendsheet">
              <button className="dclose" onClick={() => this.set({ pendingOpen: false })}>✕</button>
              <div className="dhead">
                <div className="dname">Pending implementations</div>
                <div className="dsub">{counts.partial + counts.planned} of {nodes.length} components are not fully built. Ordered by how much they block, not by effort.</div>
              </div>
              <div className="dbody">
                {PENDING.map((p) => (
                  <div key={p.area} className={'pendcard sev-' + p.sev}>
                    <div className="pendhd"><span className="pendarea">{p.area}</span><span className={'pendsev ' + p.sev}>{p.sev}</span></div>
                    <div className="pendwhat">{p.what}</div>
                    <div className="pendwhy">{p.why}</div>
                    <div className="pendnext"><b>Next:</b> {p.next}</div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {ed && (
            <div className="modalwrap" onClick={() => this.set({ editor: null })}>
              <div className="modal" onClick={(e) => e.stopPropagation()}>
                <div className="dhead">
                  <div className="dname">{ed.mode === 'add' ? 'Add a component' : 'Edit component'}</div>
                  <div className="dsub">Saved in this browser. Use ⤓ Export to hand the diagram to someone else.</div>
                </div>
                <div className="dbody">
                  <label className="fld"><span>Name</span>
                    <input autoFocus value={ed.draft.name} placeholder="e.g. Alerting service"
                      onChange={(e) => this.setDraft({ name: e.target.value })}
                      onKeyDown={(e) => { if (e.key === 'Enter') this.saveNode(); }} />
                  </label>
                  <label className="fld"><span>Role</span>
                    <input value={ed.draft.sub} placeholder="one line — what it does here"
                      onChange={(e) => this.setDraft({ sub: e.target.value })} />
                  </label>
                  <label className="fld"><span>What it is</span>
                    <textarea rows="3" value={ed.draft.what} placeholder="the longer explanation shown in this panel"
                      onChange={(e) => this.setDraft({ what: e.target.value })} />
                  </label>
                  <div className="fld"><span>Category</span>
                    <div className="catgrid">
                      {LAYERS.map((l) => (
                        <button key={l.id} className={'catbtn' + (ed.draft.layer === l.id ? ' on' : '')}
                          style={{ '--zone': l.color }} onClick={() => this.setDraft({ layer: l.id })}>
                          {l.name.split('·')[0].trim()}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="fld"><span>Status</span>
                    <div className="seg">
                      {Object.keys(STATUS).map((k) => (
                        <button key={k} className={'segbtn' + (ed.draft.st === k ? ' on' : '')} onClick={() => this.setDraft({ st: k })}>
                          <span className="segpip" style={{ background: STATUS[k].color }} />{STATUS[k].label}
                        </button>
                      ))}
                    </div>
                  </div>
                  {ed.mode === 'add' && (
                    <div className="fld"><span>Connects to</span>
                      <div className="linkpick">
                        {nodes.map((n) => (
                          <button key={n.id} className={'lpick' + (ed.draft.links.includes(n.id) ? ' on' : '')}
                            onClick={() => this.toggleDraftLink(n.id)}>{n.name}</button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
                <div className="modalfoot">
                  {ed.mode === 'edit' && (
                    <button className="tbtn warn" onClick={() => this.removeNode(ed.id)}>✕ Remove from diagram</button>
                  )}
                  <div className="spacer" />
                  <button className="tbtn" onClick={() => this.set({ editor: null })}>Cancel</button>
                  <button className="tbtn primary" disabled={!ed.draft.name.trim()} onClick={() => this.saveNode()}>
                    {ed.mode === 'add' ? 'Add component' : 'Save'}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
        </div>
      </div>
    );
  }

  renderDeploy() {
    const dp = DEPLOYS.find((x) => x.id === this.state.deployScn) || DEPLOYS[0];
    return (
      <div className="deploywrap">
        <div className="boardhead" style={{ maxWidth: '1280px', margin: '0 auto' }}>
          <div>
            <div className="btitle">Deployment scenarios</div>
            <div className="bsub">Same logical architecture, four physical bindings — from pooled budget SaaS to a fully air-gapped datacenter. Pick a scenario to see where the data plane, the trust boundaries and the LLM live, with the flows that actually cross each boundary.</div>
          </div>
        </div>
        <div className="scnrow">
          {DEPLOYS.map((sc) => (
            <button key={sc.id} className={'scncard' + (sc.id === dp.id ? ' on' : '')} onClick={() => this.set({ deployScn: sc.id })}>
              <span className="scnico">{sc.icon}</span>
              <span className="scnmain"><span className="scnname">{sc.name}</span><span className="scnwho">{sc.who}</span></span>
              <span className="scncost">{sc.cost}</span>
            </button>
          ))}
        </div>
        <div className="dpgrid">
          <div className="dpdiag">
            <svg viewBox="0 0 1160 520" className="dpsvg" preserveAspectRatio="xMidYMid meet">
              <defs>
                <marker id="dparr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M0,0 L8,4 L0,8 Z" fill="rgba(150,170,190,.55)" />
                </marker>
              </defs>
              {dp.boundaries.map((bd, i) => (
                <g key={i}>
                  <rect x={bd.x} y={bd.y} width={bd.w} height={bd.h} rx="14" className="dpbound" style={{ stroke: bd.color, fill: 'transparent' }} />
                  <rect x={bd.x} y={bd.y} width={bd.w} height={bd.h} rx="14" style={{ fill: bd.color, opacity: 0.03, stroke: 'none' }} />
                  <text x={bd.x + 16} y={bd.y + 22} className="dpboundlbl" style={{ fill: bd.color }}>{bd.label}</text>
                </g>
              ))}
              {dp.flows.map((f, i) => (
                <g key={'f' + i}>
                  <path d={f.d} className={'dpflow' + (f.kind ? ' ' + f.kind : '') + (f.blocked ? ' blocked' : '')} style={{ stroke: f.color }} markerEnd={f.blocked ? undefined : 'url(#dparr)'} />
                  {!f.blocked && [0, 1].map((k) => (
                    <circle key={k} r="3.4" fill={f.color} className="dppulse">
                      <animateMotion dur={f.dur || '3s'} begin={(-k * (parseFloat(f.dur || '3') / 2)) + 's'} repeatCount="indefinite" path={f.d} />
                    </circle>
                  ))}
                  {f.blocked && (<text x={f.bx} y={f.by} className="dpblocked">✕ no route</text>)}
                  {f.label && (<text x={f.lx} y={f.ly} className="dpflowlbl">{f.label}</text>)}
                </g>
              ))}
              {dp.boxes.map((bx, i) => (
                <g key={'b' + i}>
                  <rect x={bx.x} y={bx.y} width={bx.w || 190} height={bx.h || 58} rx="9" className="dpbox" style={bx.color ? { stroke: bx.color } : null} />
                  <text x={bx.x + 12} y={bx.y + 23} className="dpboxttl">{bx.title}</text>
                  {bx.sub && (<text x={bx.x + 12} y={bx.y + 40} className="dpboxsub">{bx.sub}</text>)}
                  {(bx.lanes || []).map((ln, j) => (
                    <g key={j}>
                      <rect x={bx.x + 12} y={bx.y + 52 + j * 36} width={(bx.w || 190) - 24} height={28} rx="6" className="dplane" />
                      <text x={bx.x + 22} y={bx.y + 52 + j * 36 + 18} className="dplanetxt">{ln}</text>
                    </g>
                  ))}
                </g>
              ))}
            </svg>
          </div>
          <div className="dpfacts">
            <div className="dpsummary">{dp.summary}</div>
            {dp.facts.map((f, i) => (<div key={i} className="dpfact"><div className="k">{f.k}</div><div className="v">{f.v}</div></div>))}
            <div className="dppros">
              {dp.pros.map((p, i) => (<div key={'p' + i} className="dpp plus">+ {p}</div>))}
              {dp.cons.map((p, i) => (<div key={'c' + i} className="dpp minus">− {p}</div>))}
            </div>
          </div>
        </div>
      </div>
    );
  }

  render() {
    const s = this.state;
    return (
      <div className="app">
        <div className="topbar">
          <div className="brand">
            <div className="logo">
              <svg viewBox="0 0 22 22" width="22" height="22">
                <circle cx="11" cy="11" r="9" fill="none" stroke="#3fe3d6" strokeWidth="1.2" opacity=".5" />
                <circle cx="11" cy="11" r="3.2" fill="#3fe3d6" />
                <circle cx="11" cy="2.5" r="1.6" fill="#7af0e6" />
                <circle cx="18.5" cy="15" r="1.6" fill="#a78bfa" />
                <circle cx="4" cy="15.5" r="1.6" fill="#e7b24d" />
                <line x1="11" y1="11" x2="11" y2="2.5" stroke="#3fe3d6" strokeWidth="1" opacity=".4" />
                <line x1="11" y1="11" x2="18.5" y2="15" stroke="#3fe3d6" strokeWidth="1" opacity=".4" />
                <line x1="11" y1="11" x2="4" y2="15.5" stroke="#3fe3d6" strokeWidth="1" opacity=".4" />
              </svg>
            </div>
            <div><div className="brandname">Manju</div><div className="brandsub">Semantic Twin Platform</div></div>
          </div>
          <div className="subnav inline">
            {TABS.map((t) => (
              <button key={t.id} className={'subtab' + (s.tab === t.id ? ' on' : '')} onClick={() => this.goTab(t.id)}>
                <span className="ix">{t.ix}</span>{t.name}
              </button>
            ))}
          </div>
          <div className="spacer" />
          <div className="envtag">INTERNAL · TEAM BRIEF · v0.2</div>
        </div>

        <div className="areawrap">
          <div className="panebody">
            {s.tab === 'model' && <CoreModel />}
            {s.tab === 'system' && this.renderSystem()}
            {s.tab === 'journey' && (
              <Journey onOpenModel={() => this.goTab('model')}
                mode={s.journeyMode} onMode={(m) => this.set({ journeyMode: m })} />
            )}
            {s.tab === 'deploy' && this.renderDeploy()}
          </div>
        </div>
      </div>
    );
  }
}
