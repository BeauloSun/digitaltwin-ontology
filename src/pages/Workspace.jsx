import { useEffect, useRef, useState } from 'react';
import { CATALOG, AGENTS, TYPE_META } from '../data/catalog.js';
import { CanvasRegion, InsightPanel } from './Canvas.jsx';

function initialNodes() {
  return [
    { id: 'n_orders', kind: 'source', src: CATALOG[0].items[0], x: 120, y: 180 },
    { id: 'n_ship', kind: 'source', src: CATALOG[1].items[0], x: 120, y: 340 },
    { id: 'n_snow', kind: 'source', src: CATALOG[2].items[1], x: 120, y: 500 },
    { id: 'n_iot', kind: 'source', src: CATALOG[3].items[0], x: 120, y: 660 },
    { id: 'n_model', kind: 'model', name: 'warehouse_ops · twin', x: 560, y: 380 },
    { id: 'n_agent_fc', kind: 'agent', agent: AGENTS[0], x: 960, y: 240 },
    { id: 'n_agent_nr', kind: 'agent', agent: AGENTS[2], x: 960, y: 460 },
    { id: 'n_output', kind: 'output', x: 1340, y: 360 },
  ];
}
function initialEdges() {
  return [
    { from: 'n_orders', to: 'n_model' },
    { from: 'n_ship', to: 'n_model' },
    { from: 'n_snow', to: 'n_model' },
    { from: 'n_iot', to: 'n_model' },
    { from: 'n_model', to: 'n_agent_fc' },
    { from: 'n_model', to: 'n_agent_nr' },
    { from: 'n_agent_fc', to: 'n_output' },
    { from: 'n_agent_nr', to: 'n_output' },
  ];
}

export default function Workspace({ user, onLogout }) {
  const [nodes, setNodes] = useState(initialNodes());
  const [edges, setEdges] = useState(initialEdges());
  const [selected, setSelected] = useState(null);
  const [connecting, setConnecting] = useState(null);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [zoom, setZoom] = useState(1);
  const [running, setRunning] = useState(false);
  const [hasRun, setHasRun] = useState(false);
  const [insightOpen, setInsightOpen] = useState(true);
  const [nextId, setNextId] = useState(100);

  const canvasRef = useRef(null);

  const selectedNode = nodes.find((n) => n.id === selected) || null;

  const screenToCanvas = (cx, cy) => {
    const r = canvasRef.current.getBoundingClientRect();
    return { x: (cx - r.left - pan.x) / zoom, y: (cy - r.top - pan.y) / zoom };
  };

  const snap = (v) => Math.round(v / 20) * 20;

  const onDropSidebarItem = (item, clientX, clientY) => {
    const pt = screenToCanvas(clientX, clientY);
    const id = 'n' + nextId;
    setNextId(nextId + 1);
    setNodes((ns) => [...ns, { id, kind: 'source', src: item, x: snap(pt.x - 120), y: snap(pt.y - 40) }]);
  };
  const onDropAgent = (agent, clientX, clientY) => {
    const pt = screenToCanvas(clientX, clientY);
    const id = 'a' + nextId;
    setNextId(nextId + 1);
    setNodes((ns) => [...ns, { id, kind: 'agent', agent, x: snap(pt.x - 120), y: snap(pt.y - 40) }]);
  };

  const moveNodeAbsolute = (id, x, y) => {
    setNodes((ns) => {
      const i = ns.findIndex((n) => n.id === id);
      if (i < 0) return ns;
      const cur = ns[i];
      if (cur.x === x && cur.y === y) return ns;
      const next = ns.slice();
      next[i] = { ...cur, x, y };
      return next;
    });
  };

  const moveNodeSnap = (id) => {
    setNodes((ns) => ns.map((n) => (n.id === id ? { ...n, x: snap(n.x), y: snap(n.y) } : n)));
  };

  const startConnect = (fromId, clientX, clientY) => {
    const p = screenToCanvas(clientX, clientY);
    setConnecting({ fromId, x: p.x, y: p.y });
  };

  const completeConnect = (toId) => {
    if (connecting && connecting.fromId !== toId) {
      setEdges((es) => {
        if (es.some((e) => e.from === connecting.fromId && e.to === toId)) return es;
        return [...es, { from: connecting.fromId, to: toId }];
      });
    }
    setConnecting(null);
  };

  useEffect(() => {
    if (!connecting) return;
    let raf = 0;
    let lastEv = null;
    const tick = () => {
      if (lastEv && canvasRef.current) {
        const r = canvasRef.current.getBoundingClientRect();
        setConnecting((c) =>
          c ? { ...c, x: (lastEv.clientX - r.left - pan.x) / zoom, y: (lastEv.clientY - r.top - pan.y) / zoom } : c,
        );
      }
      raf = requestAnimationFrame(tick);
    };
    const onMove = (e) => {
      lastEv = e;
    };
    const onUp = () => setConnecting(null);
    raf = requestAnimationFrame(tick);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [connecting, pan, zoom]);

  const run = () => {
    setRunning(true);
    setInsightOpen(true);
    setTimeout(() => {
      setRunning(false);
      setHasRun(true);
    }, 2800);
  };

  const deleteNode = (id) => {
    setNodes((ns) => ns.filter((n) => n.id !== id));
    setEdges((es) => es.filter((e) => e.from !== id && e.to !== id));
    setSelected(null);
  };

  return (
    <div
      style={{
        position: 'relative',
        width: '100%',
        height: '100%',
        zIndex: 1,
        display: 'flex',
        flexDirection: 'column',
      }}
    >
      <WorkspaceTopbar
        user={user}
        onLogout={onLogout}
        running={running}
        onRun={run}
        insightOpen={insightOpen}
        setInsightOpen={setInsightOpen}
      />
      <div
        style={{
          flex: 1,
          display: 'grid',
          gridTemplateColumns: insightOpen ? '280px 1fr 380px' : '280px 1fr',
          minHeight: 0,
        }}
      >
        <Sidebar onDropItem={onDropSidebarItem} onDropAgent={onDropAgent} nodeCount={nodes.length} />
        <CanvasRegion
          ref={canvasRef}
          nodes={nodes}
          edges={edges}
          moveNodeAbsolute={moveNodeAbsolute}
          moveNodeSnap={moveNodeSnap}
          selected={selected}
          setSelected={setSelected}
          startConnect={startConnect}
          completeConnect={completeConnect}
          connecting={connecting}
          running={running}
          pan={pan}
          setPan={setPan}
          zoom={zoom}
          setZoom={setZoom}
        />
        {insightOpen && (
          <InsightPanel
            running={running}
            hasRun={hasRun}
            selectedNode={selectedNode}
            deleteNode={deleteNode}
            onClose={() => setInsightOpen(false)}
          />
        )}
      </div>
    </div>
  );
}

function WorkspaceTopbar({ user, onLogout, running, onRun, insightOpen, setInsightOpen }) {
  return (
    <div className="topbar" style={{ position: 'relative', height: 56 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 18 }}>
        <div className="brand">
          <div className="brand-mark" />
          <span>Manju</span>
        </div>
        <div style={{ width: 1, height: 24, background: 'var(--stroke)' }} />
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: 'var(--text-dim)' }}>
          <span>{user.org}</span>
          <span style={{ color: 'var(--text-faint)' }}>/</span>
          <span style={{ color: 'var(--text)' }}>warehouse_ops</span>
          <span className="chip" style={{ marginLeft: 8 }}>
            <span className="dot" /> <span className="mono">LIVE</span>
          </span>
        </div>
      </div>

      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: '50%',
          transform: 'translate(-50%, -50%)',
          display: 'flex',
          gap: 4,
        }}
      >
        {['Canvas', 'Schema', 'Lineage', 'Jobs'].map((t, i) => (
          <button
            key={t}
            className="btn sm"
            style={{
              background: i === 0 ? 'var(--surface-2)' : 'transparent',
              borderColor: i === 0 ? 'var(--stroke-2)' : 'transparent',
              color: i === 0 ? 'var(--text)' : 'var(--text-dim)',
            }}
          >
            {t}
          </button>
        ))}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <button className="btn sm" onClick={() => setInsightOpen(!insightOpen)}>
          {insightOpen ? 'Hide insights' : 'Show insights'}
        </button>
        <button
          className="btn primary sm"
          onClick={onRun}
          disabled={running}
          style={{ height: 32, padding: '0 14px' }}
        >
          {running ? <>⟳ Running…</> : <>▶ Run model</>}
        </button>
        <div style={{ width: 1, height: 22, background: 'var(--stroke)', margin: '0 4px' }} />
        <UserChip user={user} onLogout={onLogout} />
      </div>
    </div>
  );
}

function UserChip({ user, onLogout }) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ position: 'relative' }}>
      <button className="btn sm" onClick={() => setOpen(!open)} style={{ paddingLeft: 4 }}>
        <div
          style={{
            width: 22,
            height: 22,
            borderRadius: '50%',
            background: 'var(--accent-grad)',
            display: 'grid',
            placeItems: 'center',
            color: '#05060b',
            fontSize: 11,
            fontWeight: 700,
          }}
        >
          {user.name.slice(0, 1).toUpperCase()}
        </div>
        <span style={{ color: 'var(--text-dim)' }}>{user.name}</span>
      </button>
      {open && (
        <div
          style={{
            position: 'absolute',
            right: 0,
            top: 40,
            width: 180,
            background: 'var(--surface-2)',
            border: '1px solid var(--stroke-2)',
            borderRadius: 10,
            padding: 6,
            zIndex: 20,
            backdropFilter: 'blur(14px)',
          }}
        >
          <div style={{ padding: '8px 10px', fontSize: 12, color: 'var(--text-dim)' }}>{user.email}</div>
          <div style={{ height: 1, background: 'var(--stroke)', margin: '4px 0' }} />
          <button
            className="btn sm"
            onClick={onLogout}
            style={{ width: '100%', justifyContent: 'flex-start', background: 'transparent', border: 'none' }}
          >
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}

function Sidebar({ onDropItem, onDropAgent, nodeCount }) {
  const [q, setQ] = useState('');
  const [tab, setTab] = useState('data');

  return (
    <aside
      style={{
        background: 'linear-gradient(180deg, rgba(10,12,22,.85), rgba(10,12,22,.6))',
        borderRight: '1px solid var(--stroke)',
        backdropFilter: 'blur(14px)',
        display: 'flex',
        flexDirection: 'column',
        minHeight: 0,
      }}
    >
      <div style={{ padding: '14px 14px 8px', display: 'flex', flexDirection: 'column', gap: 10 }}>
        <div
          style={{
            display: 'flex',
            gap: 4,
            background: 'var(--surface)',
            padding: 3,
            borderRadius: 10,
            border: '1px solid var(--stroke)',
          }}
        >
          {[
            ['data', 'Data'],
            ['agents', 'Agents'],
          ].map(([k, l]) => (
            <button
              key={k}
              className="btn sm"
              onClick={() => setTab(k)}
              style={{
                flex: 1,
                justifyContent: 'center',
                background: tab === k ? 'var(--surface-2)' : 'transparent',
                border: 'none',
                color: tab === k ? 'var(--text)' : 'var(--text-dim)',
              }}
            >
              {l}
            </button>
          ))}
        </div>
        <div style={{ position: 'relative' }}>
          <input
            placeholder={tab === 'data' ? 'Search sources…' : 'Search agents…'}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            style={{
              width: '100%',
              height: 32,
              padding: '0 10px 0 30px',
              background: 'var(--surface)',
              border: '1px solid var(--stroke)',
              color: 'var(--text)',
              borderRadius: 8,
              font: "400 13px 'Space Grotesk', sans-serif",
              outline: 'none',
            }}
          />
          <span style={{ position: 'absolute', left: 10, top: 8, color: 'var(--text-faint)', fontSize: 13 }}>⌕</span>
        </div>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '4px 8px 12px' }}>
        {tab === 'data'
          ? CATALOG.map((g) => {
              const items = g.items.filter((i) => i.name.toLowerCase().includes(q.toLowerCase()));
              if (!items.length) return null;
              return (
                <SidebarGroup key={g.group} title={g.group}>
                  {items.map((it) => (
                    <DraggableSourceItem key={it.id} item={it} onDropAt={(x, y) => onDropItem(it, x, y)} />
                  ))}
                </SidebarGroup>
              );
            })
          : (
              <SidebarGroup title="Intelligence">
                {AGENTS.filter((a) => a.name.toLowerCase().includes(q.toLowerCase())).map((a) => (
                  <DraggableAgentItem key={a.id} agent={a} onDropAt={(x, y) => onDropAgent(a, x, y)} />
                ))}
              </SidebarGroup>
            )}
      </div>

      <div
        className="mono"
        style={{
          borderTop: '1px solid var(--stroke)',
          padding: '10px 14px',
          display: 'flex',
          justifyContent: 'space-between',
          fontSize: 11,
          color: 'var(--text-faint)',
        }}
      >
        <span>◉ {nodeCount} NODES</span>
        <span>◈ SYNC OK</span>
      </div>
    </aside>
  );
}

function SidebarGroup({ title, children }) {
  return (
    <div style={{ marginTop: 10, padding: '0 4px' }}>
      <div
        className="mono"
        style={{
          fontSize: 10,
          letterSpacing: '.16em',
          color: 'var(--text-faint)',
          padding: '6px 6px',
          textTransform: 'uppercase',
        }}
      >
        {title}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>{children}</div>
    </div>
  );
}

function DraggableSourceItem({ item, onDropAt }) {
  const meta = TYPE_META[item.type];
  const [drag, setDrag] = useState(null);
  const startRef = useRef({ x: 0, y: 0 });

  const down = (e) => {
    startRef.current = { x: e.clientX, y: e.clientY };
    setDrag({ x: e.clientX, y: e.clientY, active: false });
  };

  useEffect(() => {
    if (!drag) return;
    const move = (e) => {
      const dx = e.clientX - startRef.current.x;
      const dy = e.clientY - startRef.current.y;
      setDrag((d) => ({ ...d, x: e.clientX, y: e.clientY, active: d.active || Math.abs(dx) + Math.abs(dy) > 6 }));
    };
    const up = (e) => {
      setDrag((d) => {
        if (d && d.active) onDropAt(e.clientX, e.clientY);
        return null;
      });
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
  }, [drag, onDropAt]);

  return (
    <>
      <div
        onMouseDown={down}
        style={{
          display: 'flex',
          gap: 10,
          padding: '10px 10px',
          background: 'var(--surface)',
          border: '1px solid var(--stroke)',
          borderRadius: 10,
          cursor: 'grab',
          userSelect: 'none',
          transition: 'border-color .15s, transform .1s',
        }}
        onMouseEnter={(e) => (e.currentTarget.style.borderColor = 'rgba(140,170,255,.3)')}
        onMouseLeave={(e) => (e.currentTarget.style.borderColor = 'var(--stroke)')}
      >
        <div
          style={{
            width: 28,
            height: 28,
            borderRadius: 6,
            display: 'grid',
            placeItems: 'center',
            background: `${meta.color}18`,
            color: meta.color,
            fontSize: 14,
            flexShrink: 0,
            border: `1px solid ${meta.color}33`,
          }}
        >
          {meta.glyph}
        </div>
        <div style={{ minWidth: 0, flex: 1 }}>
          <div style={{ fontSize: 12, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
            {item.name}
          </div>
          <div className="mono" style={{ fontSize: 10, color: 'var(--text-faint)', marginTop: 2 }}>
            {meta.label} · {item.size}
          </div>
        </div>
      </div>
      {drag && drag.active && (
        <div
          style={{
            position: 'fixed',
            left: drag.x + 8,
            top: drag.y + 8,
            zIndex: 100,
            pointerEvents: 'none',
            padding: '8px 10px',
            borderRadius: 10,
            background: 'rgba(20,24,48,.95)',
            border: `1px solid ${meta.color}66`,
            boxShadow: `0 0 30px ${meta.color}66`,
            fontSize: 12,
            color: 'var(--text)',
            display: 'flex',
            gap: 8,
            alignItems: 'center',
          }}
        >
          <span style={{ color: meta.color }}>{meta.glyph}</span>
          {item.name}
        </div>
      )}
    </>
  );
}

function DraggableAgentItem({ agent, onDropAt }) {
  const [drag, setDrag] = useState(null);
  const startRef = useRef({ x: 0, y: 0 });

  const down = (e) => {
    startRef.current = { x: e.clientX, y: e.clientY };
    setDrag({ x: e.clientX, y: e.clientY, active: false });
  };

  useEffect(() => {
    if (!drag) return;
    const move = (e) => {
      const dx = e.clientX - startRef.current.x;
      const dy = e.clientY - startRef.current.y;
      setDrag((d) => ({ ...d, x: e.clientX, y: e.clientY, active: d.active || Math.abs(dx) + Math.abs(dy) > 6 }));
    };
    const up = (e) => {
      setDrag((d) => {
        if (d && d.active) onDropAt(e.clientX, e.clientY);
        return null;
      });
    };
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
  }, [drag, onDropAt]);

  return (
    <>
      <div
        onMouseDown={down}
        style={{
          padding: '12px 12px',
          borderRadius: 10,
          cursor: 'grab',
          userSelect: 'none',
          background: `linear-gradient(135deg, ${agent.tint}14, transparent)`,
          border: `1px solid ${agent.tint}33`,
          position: 'relative',
          overflow: 'hidden',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div
            style={{
              width: 28,
              height: 28,
              borderRadius: 8,
              display: 'grid',
              placeItems: 'center',
              background: `${agent.tint}25`,
              color: agent.tint,
              fontSize: 14,
              boxShadow: `0 0 16px ${agent.tint}55`,
            }}
          >
            {agent.icon}
          </div>
          <div>
            <div style={{ fontSize: 12, fontWeight: 500 }}>{agent.name}</div>
            <div className="mono" style={{ fontSize: 10, color: 'var(--text-faint)' }}>
              AGENT · v2.1
            </div>
          </div>
        </div>
        <div style={{ fontSize: 11, color: 'var(--text-dim)', marginTop: 8, lineHeight: 1.45 }}>{agent.desc}</div>
      </div>
      {drag && drag.active && (
        <div
          style={{
            position: 'fixed',
            left: drag.x + 8,
            top: drag.y + 8,
            zIndex: 100,
            pointerEvents: 'none',
            padding: '8px 10px',
            borderRadius: 10,
            background: 'rgba(20,24,48,.95)',
            border: `1px solid ${agent.tint}66`,
            boxShadow: `0 0 30px ${agent.tint}66`,
            fontSize: 12,
          }}
        >
          <span style={{ color: agent.tint }}>{agent.icon}</span> {agent.name}
        </div>
      )}
    </>
  );
}
