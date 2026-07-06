import React, { forwardRef, memo, useEffect, useRef, useState } from 'react';
import { TYPE_META } from '../data/catalog.js';

const NODE_W = 240;
const NODE_H = 92;
const PORT_R = 7;

function bezierPath(x1, y1, x2, y2) {
  const mx = (x1 + x2) / 2;
  const c1x = mx;
  const c1y = y1;
  const c2x = mx;
  const c2y = y2;
  return `M ${x1} ${y1} C ${c1x} ${c1y} ${c2x} ${c2y} ${x2} ${y2}`;
}

const Edge = memo(
  function Edge({ a, b, running }) {
    const ax = a.x + NODE_W;
    const ay = a.y + NODE_H / 2;
    const bx = b.x;
    const by = b.y + NODE_H / 2;
    const d = bezierPath(ax, ay, bx, by);
    return (
      <g>
        <path d={d} stroke="url(#pipe)" strokeWidth="1.8" fill="none" opacity=".55" />
        {running && (
          <path
            d={d}
            stroke="url(#pipeRun)"
            strokeWidth="2.2"
            fill="none"
            strokeDasharray="2 8"
            strokeLinecap="round"
          >
            <animate attributeName="stroke-dashoffset" from="0" to="-40" dur="0.9s" repeatCount="indefinite" />
          </path>
        )}
        <circle r="2.5" fill="#6ef0ff">
          <animateMotion dur={`${3 + ((a.x + b.x) % 5) * 0.4}s`} repeatCount="indefinite" path={d} />
        </circle>
        <circle r="1.8" fill="#ff6ecb" opacity=".8">
          <animateMotion dur={`${4 + ((a.y + b.y) % 4) * 0.3}s`} repeatCount="indefinite" path={d} begin="-1s" />
        </circle>
      </g>
    );
  },
  (prev, next) =>
    prev.running === next.running &&
    prev.a.x === next.a.x &&
    prev.a.y === next.a.y &&
    prev.b.x === next.b.x &&
    prev.b.y === next.b.y,
);

function portStyle(side, tint) {
  return {
    position: 'absolute',
    top: '50%',
    [side]: -PORT_R,
    transform: 'translateY(-50%)',
    width: PORT_R * 2,
    height: PORT_R * 2,
    borderRadius: '50%',
    background: tint,
    boxShadow: `0 0 12px ${tint}`,
    cursor: 'crosshair',
    border: '2px solid rgba(5,6,11,.9)',
  };
}

function MiniBars({ color }) {
  return (
    <div style={{ display: 'flex', alignItems: 'end', gap: 2, height: 22 }}>
      {Array.from({ length: 14 }).map((_, i) => (
        <div
          key={i}
          style={{
            width: 3,
            height: `${20 + Math.abs(Math.sin(i * 1.1)) * 80}%`,
            background: `linear-gradient(180deg, ${color}, ${color}22)`,
            borderRadius: 1,
          }}
        />
      ))}
    </div>
  );
}

function SourceNodeBody({ node }) {
  const m = TYPE_META[node.src.type];
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <div
          style={{
            width: 26,
            height: 26,
            borderRadius: 6,
            background: `${m.color}22`,
            color: m.color,
            display: 'grid',
            placeItems: 'center',
            fontSize: 14,
            border: `1px solid ${m.color}44`,
          }}
        >
          {m.glyph}
        </div>
        <div style={{ minWidth: 0 }}>
          <div
            className="mono"
            style={{ fontSize: 9, letterSpacing: '.14em', color: 'var(--text-faint)' }}
          >
            {m.label.toUpperCase()}
          </div>
          <div
            style={{
              fontSize: 12,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              maxWidth: 180,
            }}
          >
            {node.src.name}
          </div>
        </div>
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 10, alignItems: 'end' }}>
        <MiniBars color={m.color} />
        <div className="mono" style={{ fontSize: 10, color: 'var(--text-dim)', textAlign: 'right' }}>
          <div>{node.src.rows}</div>
          <div style={{ color: 'var(--text-faint)' }}>{node.src.size}</div>
        </div>
      </div>
    </>
  );
}

function ModelNodeBody({ node, running }) {
  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <div
            className="mono"
            style={{ fontSize: 9, letterSpacing: '.14em', color: 'var(--text-faint)' }}
          >
            DIGITAL TWIN
          </div>
          <div style={{ fontSize: 13, fontWeight: 500, marginTop: 2 }}>{node.name}</div>
        </div>
        <div style={{ position: 'relative', width: 44, height: 44 }}>
          <div
            style={{
              position: 'absolute',
              inset: 0,
              borderRadius: '50%',
              background: 'conic-gradient(from 0deg, #6ef0ff, #9a7bff, #ff6ecb, #6ef0ff)',
              animation: `spin ${running ? '1.2s' : '8s'} linear infinite`,
            }}
          />
          <div
            style={{
              position: 'absolute',
              inset: 5,
              borderRadius: '50%',
              background: 'rgba(20,12,40,.9)',
              display: 'grid',
              placeItems: 'center',
              fontSize: 18,
              color: '#fff',
            }}
          >
            ◎
          </div>
        </div>
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginTop: 12 }}>
        {[
          ['ENTITIES', '14'],
          ['RELATIONS', '38'],
          ['COHERENCE', '98%'],
        ].map(([k, v]) => (
          <div
            key={k}
            style={{
              padding: '6px 8px',
              borderRadius: 6,
              background: 'rgba(255,110,203,.08)',
              border: '1px solid rgba(255,110,203,.2)',
            }}
          >
            <div
              className="mono"
              style={{ fontSize: 9, color: 'var(--text-faint)', letterSpacing: '.1em' }}
            >
              {k}
            </div>
            <div style={{ fontSize: 13, fontWeight: 500, color: '#ffbbe3' }}>{v}</div>
          </div>
        ))}
      </div>
    </>
  );
}

function TypingLine({ agent }) {
  const msgs = {
    forecast: 'projecting 30-day horizon · MAPE 4.2%',
    causal: 'estimating ATE · bootstrap n=2048',
    narrative: 'composing insight · tokens 318/1024',
  };
  return (
    <span>
      <span style={{ color: agent.tint }}>▸</span> {msgs[agent.kind]}
      <span style={{ animation: 'blink 0.8s step-end infinite' }}>▍</span>
    </span>
  );
}

function AgentNodeBody({ node, running }) {
  const a = node.agent;
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
        <div
          style={{
            width: 30,
            height: 30,
            borderRadius: 8,
            background: `${a.tint}22`,
            color: a.tint,
            display: 'grid',
            placeItems: 'center',
            fontSize: 16,
            border: `1px solid ${a.tint}44`,
            boxShadow: running ? `0 0 16px ${a.tint}99` : `0 0 8px ${a.tint}33`,
          }}
        >
          {a.icon}
        </div>
        <div>
          <div
            className="mono"
            style={{ fontSize: 9, letterSpacing: '.14em', color: 'var(--text-faint)' }}
          >
            AGENT
          </div>
          <div style={{ fontSize: 12, fontWeight: 500 }}>{a.name}</div>
        </div>
        <div style={{ marginLeft: 'auto' }}>
          <span className="chip" style={{ fontSize: 9, padding: '2px 6px' }}>
            <span className="dot" style={{ background: running ? a.tint : 'var(--text-faint)' }} />
            {running ? 'RUN' : 'IDLE'}
          </span>
        </div>
      </div>
      <div className="mono" style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 10, lineHeight: 1.5 }}>
        {running ? (
          <TypingLine agent={a} />
        ) : (
          <>
            model: manju/{a.kind}-pro · ctx 32k
            <br />
            prompt: auto-synthesized
          </>
        )}
      </div>
    </>
  );
}

function OutputNodeBody({ running }) {
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <div
          style={{
            width: 26,
            height: 26,
            borderRadius: 6,
            background: '#7effc022',
            color: '#7effc0',
            display: 'grid',
            placeItems: 'center',
            fontSize: 14,
            border: '1px solid #7effc044',
          }}
        >
          ⬢
        </div>
        <div>
          <div
            className="mono"
            style={{ fontSize: 9, letterSpacing: '.14em', color: 'var(--text-faint)' }}
          >
            INSIGHT OUTPUT
          </div>
          <div style={{ fontSize: 12 }}>Business briefing</div>
        </div>
      </div>
      <div
        className="mono"
        style={{
          fontSize: 10,
          color: running ? '#7effc0' : 'var(--text-dim)',
          marginTop: 10,
          padding: '4px 8px',
          borderRadius: 6,
          background: running ? '#7effc015' : 'transparent',
          border: running ? '1px solid #7effc044' : '1px solid transparent',
        }}
      >
        {running ? '▸ streaming…' : '→ view in insight panel'}
      </div>
    </>
  );
}

function NodeHoverPreview({ node }) {
  const m = TYPE_META[node.src.type];
  return (
    <div
      style={{
        position: 'absolute',
        left: NODE_W + 12,
        top: 0,
        width: 240,
        padding: 12,
        borderRadius: 12,
        background: 'rgba(20,24,48,.95)',
        border: `1px solid ${m.color}44`,
        backdropFilter: 'blur(14px)',
        zIndex: 10,
        boxShadow: `0 20px 40px rgba(0,0,0,.5), 0 0 30px ${m.color}33`,
        pointerEvents: 'none',
      }}
    >
      <div className="mono" style={{ fontSize: 9, letterSpacing: '.14em', color: m.color }}>
        LIVE PREVIEW
      </div>
      <div
        style={{
          fontSize: 11,
          marginTop: 6,
          fontWeight: 500,
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        }}
      >
        {node.src.name}
      </div>
      <div style={{ marginTop: 10, display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 2 }}>
        {['id', 'sku', 'qty', 'ts', 'loc', 'cost', 'delta'].map((h, i) => (
          <div
            key={i}
            className="mono"
            style={{
              fontSize: 9,
              padding: '3px 4px',
              background: i < 3 ? `${m.color}15` : 'transparent',
              color: i < 3 ? m.color : 'var(--text-faint)',
              borderBottom: '1px solid rgba(140,170,255,.1)',
            }}
          >
            {h}
          </div>
        ))}
        {Array.from({ length: 18 }).map((_, i) => (
          <div
            key={'r' + i}
            className="mono"
            style={{ fontSize: 9, padding: '3px 4px', color: 'var(--text-dim)' }}
          >
            {i % 3 === 0
              ? `A${1000 + i}`
              : i % 3 === 1
                ? `sku_${Math.floor(Math.random() * 999)}`
                : Math.floor(Math.random() * 400)}
          </div>
        ))}
      </div>
      <div className="mono" style={{ fontSize: 9, color: 'var(--text-faint)', marginTop: 8 }}>
        · showing 6 of {node.src.rows} rows
      </div>
    </div>
  );
}

function NodeCard({ node, selected, onSelect, onDragAbsolute, onDragEnd, onStartConnect, onCompleteConnect, running, zoom }) {
  const [isDragging, setIsDragging] = useState(false);
  const [hovered, setHovered] = useState(false);
  const dragRef = useRef({
    active: false,
    startX: 0,
    startY: 0,
    originX: 0,
    originY: 0,
    raf: 0,
    lastEvent: null,
  });

  const down = (e) => {
    if (e.target.dataset.port) return;
    e.stopPropagation();
    e.preventDefault();
    onSelect();
    dragRef.current.active = true;
    dragRef.current.startX = e.clientX;
    dragRef.current.startY = e.clientY;
    dragRef.current.originX = node.x;
    dragRef.current.originY = node.y;
    setIsDragging(true);
  };

  useEffect(() => {
    if (!isDragging) return;
    const z = zoom || 1;
    const tick = () => {
      const ev = dragRef.current.lastEvent;
      if (ev && dragRef.current.active) {
        const dx = (ev.clientX - dragRef.current.startX) / z;
        const dy = (ev.clientY - dragRef.current.startY) / z;
        onDragAbsolute(dragRef.current.originX + dx, dragRef.current.originY + dy);
      }
      if (dragRef.current.active) {
        dragRef.current.raf = requestAnimationFrame(tick);
      }
    };
    const move = (e) => {
      dragRef.current.lastEvent = e;
    };
    const up = () => {
      dragRef.current.active = false;
      cancelAnimationFrame(dragRef.current.raf);
      onDragEnd();
      setIsDragging(false);
    };
    dragRef.current.raf = requestAnimationFrame(tick);
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => {
      cancelAnimationFrame(dragRef.current.raf);
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isDragging, zoom]);

  const renderInner = () => {
    if (node.kind === 'source') return <SourceNodeBody node={node} />;
    if (node.kind === 'model') return <ModelNodeBody node={node} running={running} />;
    if (node.kind === 'agent') return <AgentNodeBody node={node} running={running} />;
    if (node.kind === 'output') return <OutputNodeBody running={running} />;
    return null;
  };

  const tint =
    node.kind === 'model'
      ? '#ff6ecb'
      : node.kind === 'agent'
        ? node.agent.tint
        : node.kind === 'output'
          ? '#7effc0'
          : TYPE_META[node.src.type].color;

  const W = node.kind === 'model' ? 260 : NODE_W;
  const H = node.kind === 'model' ? 132 : node.kind === 'agent' ? 112 : NODE_H;

  return (
    <div
      onMouseDown={down}
      onMouseUp={() => onCompleteConnect()}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      style={{
        position: 'absolute',
        left: 0,
        top: 0,
        width: W,
        height: H,
        transform: `translate3d(${node.x}px, ${node.y}px, 0)`,
        willChange: isDragging ? 'transform' : 'auto',
        background:
          node.kind === 'model'
            ? 'linear-gradient(145deg, rgba(50,30,70,.95), rgba(30,20,50,.88))'
            : 'rgba(20,24,48,.78)',
        border: `1px solid ${selected ? tint : 'rgba(140,170,255,.18)'}`,
        borderRadius: 14,
        padding: 12,
        cursor: isDragging ? 'grabbing' : 'grab',
        backdropFilter: isDragging ? 'none' : 'blur(14px)',
        boxShadow: selected
          ? `0 0 0 3px ${tint}22, 0 20px 40px rgba(0,0,0,.5), 0 0 40px ${tint}55`
          : '0 10px 30px rgba(0,0,0,.4), 0 0 0 1px rgba(255,255,255,.03) inset',
        transition: isDragging ? 'none' : 'box-shadow .18s, border-color .18s',
        userSelect: 'none',
      }}
    >
      {renderInner()}

      {node.kind !== 'source' && (
        <div
          data-port="in"
          onMouseUp={(e) => {
            e.stopPropagation();
            onCompleteConnect();
          }}
          style={portStyle('left', tint)}
        />
      )}
      {node.kind !== 'output' && (
        <div
          data-port="out"
          onMouseDown={(e) => {
            e.stopPropagation();
            onStartConnect(e.clientX, e.clientY);
          }}
          style={portStyle('right', tint)}
          title="Drag to connect"
        />
      )}

      {hovered && node.kind === 'source' && <NodeHoverPreview node={node} />}
    </div>
  );
}

export const CanvasRegion = forwardRef(function CanvasRegion(
  {
    nodes,
    edges,
    moveNodeAbsolute,
    moveNodeSnap,
    selected,
    setSelected,
    startConnect,
    completeConnect,
    connecting,
    running,
    pan,
    setPan,
    zoom,
    setZoom,
  },
  ref,
) {
  const [panning, setPanning] = useState(null);

  const onCanvasMouseDown = (e) => {
    if (e.target === e.currentTarget || e.target.dataset.canvasbg === '1') {
      setSelected(null);
      if (e.button === 0 && e.shiftKey === false) {
        setPanning({ x: e.clientX, y: e.clientY, px: pan.x, py: pan.y });
      }
    }
  };
  useEffect(() => {
    if (!panning) return;
    const move = (e) => setPan({ x: panning.px + e.clientX - panning.x, y: panning.py + e.clientY - panning.y });
    const up = () => setPanning(null);
    window.addEventListener('mousemove', move);
    window.addEventListener('mouseup', up);
    return () => {
      window.removeEventListener('mousemove', move);
      window.removeEventListener('mouseup', up);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [panning]);

  const onWheel = (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const nz = Math.min(1.6, Math.max(0.5, zoom * (e.deltaY < 0 ? 1.08 : 0.92)));
    setZoom(nz);
  };

  return (
    <div
      ref={ref}
      data-canvasbg="1"
      onMouseDown={onCanvasMouseDown}
      onWheel={onWheel}
      style={{
        position: 'relative',
        overflow: 'hidden',
        cursor: panning ? 'grabbing' : 'default',
        background: 'transparent',
      }}
    >
      <div
        data-canvasbg="1"
        style={{
          position: 'absolute',
          inset: 0,
          backgroundImage: `
            radial-gradient(circle at center, rgba(140,170,255,.35) 1px, transparent 1.2px),
            linear-gradient(rgba(140,170,255,.05) 1px, transparent 1px),
            linear-gradient(90deg, rgba(140,170,255,.05) 1px, transparent 1px)
          `,
          backgroundSize: `${20 * zoom}px ${20 * zoom}px, ${100 * zoom}px ${100 * zoom}px, ${100 * zoom}px ${100 * zoom}px`,
          backgroundPosition: `${pan.x}px ${pan.y}px`,
          maskImage: 'radial-gradient(ellipse at center, black 40%, transparent 90%)',
          WebkitMaskImage: 'radial-gradient(ellipse at center, black 40%, transparent 90%)',
          opacity: 0.35,
        }}
      />

      <div
        style={{
          position: 'absolute',
          left: 16,
          top: 16,
          zIndex: 5,
          display: 'flex',
          gap: 6,
          alignItems: 'center',
        }}
      >
        <div className="chip mono" style={{ background: 'var(--surface-2)' }}>
          <span className="dot" style={{ background: 'var(--cyan)', boxShadow: '0 0 8px var(--cyan)' }} />
          CANVAS · snap 20
        </div>
        <div className="chip mono" style={{ background: 'var(--surface-2)' }}>
          {Math.round(zoom * 100)}%
        </div>
      </div>
      <div style={{ position: 'absolute', right: 16, top: 16, display: 'flex', gap: 4, zIndex: 5 }}>
        <button className="btn sm icon" onClick={() => setZoom(Math.max(0.5, zoom - 0.1))}>
          −
        </button>
        <button className="btn sm icon" onClick={() => setZoom(Math.min(1.6, zoom + 0.1))}>
          +
        </button>
        <button
          className="btn sm icon"
          onClick={() => {
            setZoom(1);
            setPan({ x: 0, y: 0 });
          }}
        >
          ⟲
        </button>
      </div>

      <div
        className="mono"
        style={{
          position: 'absolute',
          left: 16,
          bottom: 16,
          zIndex: 5,
          padding: '10px 12px',
          background: 'var(--surface)',
          border: '1px solid var(--stroke)',
          borderRadius: 10,
          backdropFilter: 'blur(10px)',
          display: 'flex',
          gap: 14,
          fontSize: 11,
          color: 'var(--text-dim)',
        }}
      >
        <span>▦ SOURCE</span>
        <span>◎ MODEL</span>
        <span>✦ AGENT</span>
        <span>⬢ OUTPUT</span>
        <span style={{ color: 'var(--text-faint)' }}>│</span>
        <span>⌘+scroll zoom · drag bg to pan</span>
      </div>

      <div
        data-canvasbg="1"
        style={{
          position: 'absolute',
          inset: 0,
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: '0 0',
        }}
      >
        <svg
          data-canvasbg="1"
          style={{
            position: 'absolute',
            left: 0,
            top: 0,
            width: 4000,
            height: 3000,
            pointerEvents: 'none',
            overflow: 'visible',
          }}
        >
          <defs>
            <linearGradient id="pipe" x1="0" x2="1">
              <stop offset="0" stopColor="#6ef0ff" stopOpacity=".7" />
              <stop offset="1" stopColor="#ff6ecb" stopOpacity=".7" />
            </linearGradient>
            <linearGradient id="pipeRun" x1="0" x2="1">
              <stop offset="0" stopColor="#6ef0ff" stopOpacity="1" />
              <stop offset=".5" stopColor="#fff" stopOpacity="1" />
              <stop offset="1" stopColor="#ff6ecb" stopOpacity="1" />
            </linearGradient>
          </defs>
          {edges.map((e, i) => {
            const a = nodes.find((n) => n.id === e.from);
            const b = nodes.find((n) => n.id === e.to);
            if (!a || !b) return null;
            return <Edge key={i} a={a} b={b} running={running} />;
          })}
          {connecting &&
            (() => {
              const a = nodes.find((n) => n.id === connecting.fromId);
              if (!a) return null;
              const ax = a.x + NODE_W;
              const ay = a.y + NODE_H / 2;
              const path = bezierPath(ax, ay, connecting.x, connecting.y);
              return (
                <path d={path} stroke="#6ef0ff" strokeWidth="2" strokeDasharray="6 4" fill="none" opacity=".8" />
              );
            })()}
        </svg>

        {nodes.map((n) => (
          <NodeCard
            key={n.id}
            node={n}
            selected={selected === n.id}
            onSelect={() => setSelected(n.id)}
            onDragAbsolute={(x, y) => moveNodeAbsolute(n.id, x, y)}
            onDragEnd={() => moveNodeSnap(n.id)}
            onStartConnect={(cx, cy) => startConnect(n.id, cx, cy)}
            onCompleteConnect={() => completeConnect(n.id)}
            running={running}
            zoom={zoom}
          />
        ))}
      </div>
    </div>
  );
});

const panelStyle = {
  background: 'linear-gradient(180deg, rgba(10,12,22,.9), rgba(10,12,22,.75))',
  borderLeft: '1px solid var(--stroke)',
  backdropFilter: 'blur(14px)',
  display: 'flex',
  flexDirection: 'column',
  minHeight: 0,
};
const panelHeader = {
  padding: '14px 16px',
  borderBottom: '1px solid var(--stroke)',
  display: 'flex',
  justifyContent: 'space-between',
  alignItems: 'center',
};

function Section({ label, children }) {
  return (
    <div style={{ marginBottom: 22 }}>
      <div
        className="mono"
        style={{ fontSize: 10, letterSpacing: '.16em', color: 'var(--text-faint)', marginBottom: 8 }}
      >
        {label.toUpperCase()}
      </div>
      {children}
    </div>
  );
}

function KV({ k, v }) {
  return (
    <div
      style={{
        display: 'flex',
        justifyContent: 'space-between',
        padding: '5px 0',
        borderBottom: '1px solid var(--stroke)',
        fontSize: 12,
      }}
    >
      <span style={{ color: 'var(--text-dim)' }}>{k}</span>
      <span style={{ color: 'var(--text)' }}>{v}</span>
    </div>
  );
}

function SourceInspector({ node }) {
  const m = TYPE_META[node.src.type];
  return (
    <>
      <Section label="Connection">
        <KV k="Type" v={m.label} />
        <KV k="Rows" v={node.src.rows} />
        <KV k="Size" v={node.src.size} />
        <KV k="Sync" v={<span style={{ color: '#7effc0' }}>● healthy · 12s ago</span>} />
      </Section>
      <Section label="Schema (12 cols)">
        <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 4, fontSize: 12 }}>
          {[
            ['order_id', 'INT64'],
            ['sku', 'STRING'],
            ['warehouse_id', 'INT32'],
            ['qty', 'INT32'],
            ['cost_usd', 'DECIMAL'],
            ['received_at', 'TIMESTAMP'],
            ['shipped_at', 'TIMESTAMP'],
            ['status', 'ENUM'],
            ['region', 'STRING'],
          ].map(([k, t]) => (
            <React.Fragment key={k}>
              <div className="mono" style={{ color: 'var(--text)' }}>
                {k}
              </div>
              <div className="mono" style={{ color: m.color }}>
                {t}
              </div>
            </React.Fragment>
          ))}
        </div>
      </Section>
      <Section label="Sample data">
        <div style={{ borderRadius: 8, border: '1px solid var(--stroke)', overflow: 'hidden' }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', background: 'var(--surface-2)' }}>
            {['sku', 'qty', 'cost'].map((h) => (
              <div key={h} className="mono" style={{ fontSize: 10, color: m.color, padding: '6px 8px' }}>
                {h}
              </div>
            ))}
          </div>
          {Array.from({ length: 6 }).map((_, i) => (
            <div
              key={i}
              style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', borderTop: '1px solid var(--stroke)' }}
            >
              {[`sku_${830 + i}`, 12 + i * 3, `$${(40 + i * 5).toFixed(2)}`].map((c, j) => (
                <div
                  key={j}
                  className="mono"
                  style={{ fontSize: 10, color: 'var(--text-dim)', padding: '6px 8px' }}
                >
                  {c}
                </div>
              ))}
            </div>
          ))}
        </div>
      </Section>
    </>
  );
}

function ModelInspector() {
  return (
    <>
      <Section label="Twin status">
        <KV k="Entities" v="14" />
        <KV k="Relations" v="38" />
        <KV k="Coherence" v={<span style={{ color: '#7effc0' }}>98%</span>} />
        <KV k="Last compiled" v="14s ago" />
      </Section>
      <Section label="Entity graph">
        <div style={{ fontSize: 12, color: 'var(--text-dim)', lineHeight: 1.7 }}>
          <div>
            ◦ Warehouse ⇄ Shipment{' '}
            <span className="mono" style={{ color: 'var(--text-faint)' }}>
              1:N
            </span>
          </div>
          <div>
            ◦ Warehouse ⇄ Sensor{' '}
            <span className="mono" style={{ color: 'var(--text-faint)' }}>
              1:N
            </span>
          </div>
          <div>
            ◦ Shipment ⇄ Order{' '}
            <span className="mono" style={{ color: 'var(--text-faint)' }}>
              N:1
            </span>
          </div>
          <div>
            ◦ Product ⇄ Order{' '}
            <span className="mono" style={{ color: 'var(--text-faint)' }}>
              N:M
            </span>
          </div>
          <div>
            ◦ Sensor → Capacity{' '}
            <span className="mono" style={{ color: 'var(--text-faint)' }}>
              derived
            </span>
          </div>
        </div>
      </Section>
    </>
  );
}

function AgentInspector({ node }) {
  const a = node.agent;
  return (
    <>
      <Section label="Configuration">
        <KV k="Model" v={`manju/${a.kind}-pro`} />
        <KV k="Context" v="32,000 tokens" />
        <KV k="Temperature" v="0.3" />
      </Section>
      <Section label="Prompt (auto)">
        <div
          className="mono"
          style={{
            fontSize: 11,
            padding: 10,
            borderRadius: 8,
            background: 'rgba(140,170,255,.05)',
            border: '1px solid var(--stroke)',
            color: 'var(--text-dim)',
            lineHeight: 1.5,
          }}
        >
          "Given the warehouse_ops twin state at t=now,{' '}
          {a.kind === 'forecast'
            ? 'project capacity and restock cadence 30 days forward, explain drivers.'
            : a.kind === 'causal'
              ? 'estimate the causal effect of restock cadence on capacity utilization.'
              : "write an executive briefing on the twin's current posture."}
          "
        </div>
      </Section>
    </>
  );
}

function NodeInspector({ node, onClose, deleteNode }) {
  const tint =
    node.kind === 'model'
      ? '#ff6ecb'
      : node.kind === 'agent'
        ? node.agent.tint
        : node.kind === 'output'
          ? '#7effc0'
          : TYPE_META[node.src.type].color;
  const title =
    node.kind === 'source'
      ? node.src.name
      : node.kind === 'model'
        ? node.name
        : node.kind === 'agent'
          ? node.agent.name
          : 'Insight output';
  return (
    <aside style={panelStyle}>
      <div style={panelHeader}>
        <div>
          <div className="mono" style={{ fontSize: 10, letterSpacing: '.14em', color: tint }}>
            INSPECTOR
          </div>
          <div
            style={{
              fontSize: 14,
              fontWeight: 500,
              marginTop: 2,
              maxWidth: 280,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {title}
          </div>
        </div>
        <button className="btn sm icon" onClick={onClose}>
          ×
        </button>
      </div>

      <div style={{ padding: 16, overflowY: 'auto', flex: 1 }}>
        {node.kind === 'source' && <SourceInspector node={node} />}
        {node.kind === 'model' && <ModelInspector />}
        {node.kind === 'agent' && <AgentInspector node={node} />}
        {node.kind === 'output' && (
          <div style={{ color: 'var(--text-dim)', fontSize: 13 }}>Run the model to populate insights.</div>
        )}

        <button
          className="btn sm"
          onClick={() => deleteNode(node.id)}
          style={{
            marginTop: 24,
            width: '100%',
            justifyContent: 'center',
            color: '#ff6ecb',
            borderColor: '#ff6ecb44',
          }}
        >
          Remove node
        </button>
      </div>
    </aside>
  );
}

function HeadlineKpis() {
  const items = [
    { k: 'CAPACITY', v: '80%', s: '+3%', tone: '#ffd37a' },
    { k: 'MARGIN AT RISK', v: '$18.4k', s: '/mo', tone: '#ff6ecb' },
    { k: 'FILL RATE', v: '94.1%', s: '−0.6%', tone: '#7effc0' },
  ];
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8, marginBottom: 8 }}>
      {items.map((i) => (
        <div
          key={i.k}
          style={{
            padding: '10px 10px',
            borderRadius: 10,
            background: `linear-gradient(145deg, ${i.tone}15, transparent)`,
            border: `1px solid ${i.tone}33`,
          }}
        >
          <div
            className="mono"
            style={{ fontSize: 9, color: 'var(--text-faint)', letterSpacing: '.14em' }}
          >
            {i.k}
          </div>
          <div style={{ fontSize: 20, fontWeight: 500, marginTop: 2, color: i.tone }}>{i.v}</div>
          <div className="mono" style={{ fontSize: 10, color: 'var(--text-dim)' }}>
            {i.s}
          </div>
        </div>
      ))}
    </div>
  );
}

function DriverBar({ label, pct, color }) {
  return (
    <div style={{ padding: '6px 0' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
        <span>{label}</span>
        <span className="mono" style={{ color }}>
          {pct}%
        </span>
      </div>
      <div
        style={{
          height: 6,
          borderRadius: 3,
          background: 'rgba(140,170,255,.08)',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            width: `${pct}%`,
            height: '100%',
            background: `linear-gradient(90deg, ${color}, ${color}66)`,
          }}
        />
      </div>
    </div>
  );
}

function ForecastChart() {
  const H = 110;
  const W = 320;
  const past = Array.from({ length: 20 }, (_, i) => 40 + Math.sin(i * 0.7) * 8 + i * 1.5);
  const future = Array.from({ length: 12 }, (_, i) => past[past.length - 1] + i * 2.4 + Math.cos(i * 0.8) * 3);
  const all = [...past, ...future];
  const max = Math.max(...all);
  const min = Math.min(...all);
  const to = (v, idx, n) => [(idx / (n - 1)) * W, H - ((v - min) / (max - min)) * (H - 10) - 5];
  const pathAll = all.map((v, i) => to(v, i, all.length));
  const pathPast = pathAll.slice(0, past.length);
  const pathFuture = pathAll.slice(past.length - 1);
  const band = pathFuture.map(([x, y], i) => [x, y - i * 1.2 - 4]);
  const bandLo = pathFuture.map(([x, y], i) => [x, y + i * 1.2 + 4]);

  const toPath = (pts) => pts.map(([x, y], i) => `${i ? 'L' : 'M'} ${x.toFixed(1)} ${y.toFixed(1)}`).join(' ');

  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: H }}>
      <defs>
        <linearGradient id="fc" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="#6ef0ff" stopOpacity=".4" />
          <stop offset="1" stopColor="#6ef0ff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={`${toPath(band)} ${toPath([...bandLo].reverse())} Z`} fill="#ff6ecb" opacity=".15" />
      <path
        d={`${toPath(pathPast)} L ${(W * (past.length - 1)) / (all.length - 1)} ${H} L 0 ${H} Z`}
        fill="url(#fc)"
      />
      <path d={toPath(pathPast)} stroke="#6ef0ff" strokeWidth="1.8" fill="none" />
      <path
        d={toPath(pathFuture)}
        stroke="#ff6ecb"
        strokeWidth="1.8"
        fill="none"
        strokeDasharray="4 3"
      />
      <line
        x1={(W * (past.length - 1)) / (all.length - 1)}
        x2={(W * (past.length - 1)) / (all.length - 1)}
        y1="0"
        y2={H}
        stroke="rgba(140,170,255,.2)"
        strokeDasharray="2 3"
      />
      <text
        x={(W * (past.length - 1)) / (all.length - 1) + 4}
        y="12"
        className="mono"
        fill="var(--text-faint)"
        fontSize="8"
      >
        NOW
      </text>
    </svg>
  );
}

function ActionRow({ icon, tint, title, body }) {
  return (
    <div
      style={{
        padding: '10px 12px',
        borderRadius: 10,
        marginBottom: 8,
        background: `linear-gradient(135deg, ${tint}10, transparent)`,
        border: `1px solid ${tint}22`,
        display: 'flex',
        gap: 10,
      }}
    >
      <div style={{ color: tint, fontSize: 16 }}>{icon}</div>
      <div>
        <div style={{ fontSize: 12, fontWeight: 500 }}>{title}</div>
        <div style={{ fontSize: 11, color: 'var(--text-dim)', lineHeight: 1.5, marginTop: 2 }}>{body}</div>
      </div>
    </div>
  );
}

function InsightOutput({ running, hasRun, onClose }) {
  const [phase, setPhase] = useState(0);
  useEffect(() => {
    if (!running) return;
    setPhase(0);
    const t1 = setTimeout(() => setPhase(1), 600);
    const t2 = setTimeout(() => setPhase(2), 1400);
    const t3 = setTimeout(() => setPhase(3), 2200);
    return () => {
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
    };
  }, [running]);

  return (
    <aside style={panelStyle}>
      <div style={panelHeader}>
        <div>
          <div className="mono" style={{ fontSize: 10, letterSpacing: '.14em', color: 'var(--mint)' }}>
            INSIGHT · warehouse_ops
          </div>
          <div style={{ fontSize: 14, fontWeight: 500, marginTop: 2 }}>
            {running ? 'Composing briefing…' : hasRun ? 'Capacity & restock brief' : 'Awaiting run'}
          </div>
        </div>
        <button className="btn sm icon" onClick={onClose}>
          ×
        </button>
      </div>

      <div style={{ padding: 16, overflowY: 'auto', flex: 1 }}>
        {running && (
          <div style={{ marginBottom: 16 }}>
            {['Compiling twin state…', 'Forecasting demand horizon…', 'Composing narrative…'].map((s, i) => (
              <div
                key={s}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  padding: '8px 0',
                  opacity: phase >= i ? 1 : 0.3,
                  transition: 'opacity .3s',
                }}
              >
                <span
                  style={{
                    width: 16,
                    height: 16,
                    borderRadius: '50%',
                    background: phase > i ? 'var(--mint)' : 'transparent',
                    border: `1.5px solid ${phase > i ? 'var(--mint)' : 'var(--text-faint)'}`,
                    display: 'grid',
                    placeItems: 'center',
                    fontSize: 10,
                    color: '#05060b',
                  }}
                >
                  {phase > i ? (
                    '✓'
                  ) : phase === i ? (
                    <span style={{ animation: 'spin 0.8s linear infinite', display: 'inline-block' }}>◐</span>
                  ) : (
                    ''
                  )}
                </span>
                <span className="mono" style={{ fontSize: 11, color: 'var(--text-dim)' }}>
                  {s}
                </span>
              </div>
            ))}
          </div>
        )}

        {!running && !hasRun && (
          <div style={{ color: 'var(--text-dim)', fontSize: 13, lineHeight: 1.6, padding: '20px 0' }}>
            Press{' '}
            <span className="chip mono" style={{ fontSize: 10 }}>
              ▶ Run model
            </span>{' '}
            in the top bar to propagate the sources through the twin and let your agents compose a briefing.
          </div>
        )}

        {!running && hasRun && (
          <>
            <HeadlineKpis />

            <Section label="Executive briefing">
              <div style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--text)' }}>
                Warehouse <b style={{ color: '#ff6ecb' }}>EU-ROT-03</b> is at{' '}
                <b style={{ color: '#ffd37a' }}>80%</b> capacity this month — a{' '}
                <span style={{ color: '#ff9aa0' }}>20% underutilization</span> of active footprint given a fixed
                maintenance cost of <b className="mono">$20,000/mo</b>. At current amortization that implies a{' '}
                <b style={{ color: '#ff9aa0' }}>~$4,000/mo dead-weight</b> on this site alone.
                <br />
                <br />
                Customer demand remains strong — <b className="mono">+8.4%</b> WoW on inbound orders — yet restock
                cadence on the top-40 SKUs <b style={{ color: '#ffd37a' }}>lags consumption by 1.8 days</b>, driving
                partial-pack shipments and downstream margin erosion.
              </div>
            </Section>

            <Section label="Causal drivers">
              <DriverBar label="Restock latency → stockout" pct={62} color="#ff6ecb" />
              <DriverBar label="Inbound dock throughput" pct={48} color="#9a7bff" />
              <DriverBar label="SKU velocity variance" pct={34} color="#6ef0ff" />
              <DriverBar label="Carrier lead-time drift" pct={22} color="#ffd37a" />
            </Section>

            <Section label="Forecast · next 30 days">
              <ForecastChart />
            </Section>

            <Section label="Recommended actions">
              <ActionRow
                icon="◆"
                tint="#ff6ecb"
                title="Rebalance top-40 SKUs to EU-ROT-03"
                body="Projected reclaim of 14% capacity; ~$2.4k/mo saved."
              />
              <ActionRow
                icon="◈"
                tint="#9a7bff"
                title="Shorten restock cadence by 36h"
                body="Closes the 1.8d consumption gap; lifts fill rate to 97.2%."
              />
              <ActionRow
                icon="✦"
                tint="#6ef0ff"
                title="Promote dual-sourcing for SKU-830/841"
                body="Counterfactual ATE: −58% stockout risk over 30d horizon."
              />
            </Section>
          </>
        )}
      </div>
    </aside>
  );
}

export function InsightPanel({ running, hasRun, selectedNode, deleteNode, onClose }) {
  if (selectedNode) {
    return <NodeInspector node={selectedNode} onClose={onClose} deleteNode={deleteNode} />;
  }
  return <InsightOutput running={running} hasRun={hasRun} onClose={onClose} />;
}
