import React from 'react';
import { CORE, RAIL, IN, OUT, LOOP, LAYOUT, VERDICT } from '../data/journey.js';
import OiCycle from './OiCycle.jsx';

/* ── Graph 3 · The user journey ────────────────────────────────────────────
   Nobody edits an ontology. People connect sources, frame projects, look, ask
   and act — so the whole of Graph 1 collapses into one block in the middle and
   the graph becomes: what goes in, what comes back, and which of those we have
   actually built. */

const { BW, BH, core } = LAYOUT;

function Fn({ f, on, pick }) {
  return (
    <g className={'jhit' + (on ? ' on' : '')} onClick={() => pick(f.id)}>
      <rect x={f.x} y={f.y} width={BW} height={BH} rx={11} className={'jbox st-' + f.st} />
      <circle cx={f.x + 24} cy={f.y + 27} r={13} className="jnum" />
      <text x={f.x + 24} y={f.y + 31} className="jnumtxt" textAnchor="middle">{f.n}</text>
      <text x={f.x + 48} y={f.y + 32} className="jname">{f.icon} {f.name}</text>
      <text x={f.x + 48} y={f.y + 54} className="jwhere">{f.where}</text>
      <circle cx={f.x + BW - 15} cy={f.y + 15} r={4.5} className={'jpip st-' + f.st} />
    </g>
  );
}

/* one bezier from a box edge into the model's port */
function Feed({ from, to, dim }) {
  const dx = Math.max(50, Math.abs(to[0] - from[0]) * 0.55);
  const d = `M ${from[0]} ${from[1]} C ${from[0] + dx} ${from[1]} ${to[0] - dx} ${to[1]} ${to[0]} ${to[1]}`;
  return <path d={d} className={'jfeed' + (dim ? ' dim' : '')} markerEnd="url(#jarr)" />;
}

const chip = (label, x, y, cls) => {
  const w = label.length * 7.1 + 22;
  return (
    <g key={label + x}>
      <rect x={x} y={y} width={w} height={26} rx={7} className={'jchip ' + cls} />
      <text x={x + w / 2} y={y + 17} className="jchiptxt" textAnchor="middle">{label}</text>
    </g>
  );
};

/* lay chips out on wrapping rows inside the core panel */
function chipRow(items, x0, y0, maxX, cls) {
  const out = [];
  let x = x0, y = y0;
  items.forEach((label) => {
    const w = label.length * 7.1 + 22;
    if (x + w > maxX) { x = x0; y += 34; }
    out.push(chip(label, x, y, cls));
    x += w + 8;
  });
  return out;
}

/* the finite half: getting a company modelled in the first place */
function Onboarding({ onOpenModel, nav }) {
  const [sel, setSel] = React.useState('ask');
  const f = [...IN, ...OUT].find((i) => i.id === sel) || IN[0];
  const inPort = [core.x, 430];
  const outPort = [core.x + core.w, 430];

  return (
    <div className="gsplit">
      <div className="gwrap">
        <div className="ghead">
          {nav}
          <div className="btitle">What a person actually does</div>
          <div className="bsub">{VERDICT}</div>
        </div>

        <div className="jrail">
          {RAIL.map((r, i) => (
            <div key={r.k} className="jrailcard">
              <div className="jrk"><span className="jri">{i + 1}</span>{r.k}</div>
              <div className="jrv">{r.v}</div>
            </div>
          ))}
        </div>

        <svg viewBox={`0 104 ${LAYOUT.w} 706`} className="gsvg tall" preserveAspectRatio="xMidYMin meet">
          <defs>
            <marker id="jarr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 Z" fill="rgba(150,170,190,.55)" />
            </marker>
          </defs>

          {/* the model, abstracted */}
          <g className="jcore" onClick={onOpenModel}>
            <rect x={core.x} y={core.y} width={core.w} height={core.h} rx={22} className="jcorebox" />
            <text x={core.x + core.w / 2} y={core.y + 44} className="jcorename" textAnchor="middle">{CORE.name}</text>
            <text x={core.x + core.w / 2} y={core.y + 66} className="jcoretag" textAnchor="middle">{CORE.tag}</text>
            <text x={core.x + core.w / 2} y={core.y + 88} className="jcorelink" textAnchor="middle">▸ open Graph 1</text>

            <rect x={core.x + 30} y={core.y + 108} width={core.w - 60} height={110} rx={13} className="jpanel dom" />
            <text x={core.x + 46} y={core.y + 132} className="jpaneln">{CORE.domain.name}</text>
            {chipRow(CORE.domain.items, core.x + 46, core.y + 148, core.x + core.w - 40, 'dom')}

            <rect x={core.x + 30} y={core.y + 238} width={core.w - 60} height={150} rx={13} className="jpanel def" />
            <text x={core.x + 46} y={core.y + 262} className="jpaneln">{CORE.definition.name}</text>
            {chipRow(CORE.definition.items, core.x + 46, core.y + 278, core.x + core.w - 40, 'def')}

            <rect x={core.x + 30} y={core.y + 408} width={core.w - 60} height={44} rx={11} className="jpanel glue" />
            <text x={core.x + core.w / 2} y={core.y + 436} className="jglue" textAnchor="middle">{CORE.glue}</text>

            <text x={core.x + core.w / 2} y={core.y + 486} className="jbase" textAnchor="middle">
              <tspan x={core.x + core.w / 2}>one resource_id everywhere</tspan>
              <tspan x={core.x + core.w / 2} dy="16">PostgreSQL authoritative · Neo4j + vector projections</tspan>
            </text>
            <text x={core.x + core.w - 30} y={core.y + core.h - 16} className="jnote" textAnchor="end">{CORE.note}</text>
          </g>

          {/* gutter labels — rotated onto the wire, so they read as gates */}
          <g>
            <rect x={330} y={352} width={34} height={156} rx={8} className="jgate" />
            <text x={347} y={430} className="jgutter" textAnchor="middle" transform="rotate(-90 347 430)">
              fixed write commands →
            </text>
            <rect x={956} y={330} width={34} height={200} rx={8} className="jgate" />
            <text x={973} y={430} className="jgutter" textAnchor="middle" transform="rotate(-90 973 430)">
              → retrieval · GraphRAG · Views
            </text>
          </g>

          {IN.map((i) => (
            <Feed key={'fi' + i.id} from={[i.x + BW, i.y + BH / 2]} to={inPort} dim={i.st === 'planned'} />
          ))}
          {OUT.map((o) => (
            <Feed key={'fo' + o.id} from={outPort} to={[o.x, o.y + BH / 2]} dim={o.st === 'planned'} />
          ))}
          {IN.map((i) => <Fn key={i.id} f={i} on={sel === i.id} pick={setSel} />)}
          {OUT.map((o) => <Fn key={o.id} f={o} on={sel === o.id} pick={setSel} />)}
        </svg>

        <div className="jloop"><span className="jloopico">↺</span>{LOOP.text}</div>
      </div>

      <div className="gpanel">
        <div className="gpanhd" style={{ '--ac': f.st === 'live' ? '#3fd99b' : f.st === 'partial' ? '#e7b24d' : '#7e8c98' }}>
          <div className="gpanname">{f.icon} {f.name}</div>
          <div className="gpanmeta">
            <span className={'stchip st-' + (f.st === 'planned' ? 'post' : f.st)}>
              {f.st === 'live' ? 'built' : f.st === 'partial' ? 'partly built' : 'not built'}
            </span>
            <span className="chip2">{f.where}</span>
          </div>
        </div>
        <div className="gpanbody">
          <div className="seclbl">What the user does</div>
          <div className="glead">{f.does}</div>
          <div className="seclbl" style={{ marginTop: '18px' }}>What they get</div>
          <div className="glead">{f.gives}</div>
          <div className="seclbl" style={{ marginTop: '18px' }}>Touches</div>
          <div className="gmembers">
            {f.touches.map((t) => <span key={t} className="gmem static">{t}</span>)}
          </div>
          {f.gap && (<>
            <div className="seclbl" style={{ marginTop: '18px' }}>Gap today</div>
            <div className="jgap">{f.gap}</div>
          </>)}
        </div>
      </div>
    </div>
  );
}

const MODES = [
  { id: 'onboarding', ix: '1', name: 'Onboarding', hint: 'the finite part — getting the company modelled' },
  { id: 'oi', ix: '2', name: 'OI cycle', hint: 'the part that never ends — the loop the twin runs' }
];

/* Two halves of the same story, so they share a tab and a sub-nav rather than
   competing for a place in the top-level menu. */
export default function Journey({ onOpenModel, mode, onMode }) {
  const active = mode === 'oi' ? 'oi' : 'onboarding';
  const nav = (
    <div className="subseg">
      {MODES.map((m) => (
        <button key={m.id} className={'subsegbtn' + (active === m.id ? ' on' : '')}
          onClick={() => onMode(m.id)} title={m.hint}>
          <span className="ix">{m.ix}</span>{m.name}
        </button>
      ))}
    </div>
  );
  return active === 'oi' ? <OiCycle nav={nav} /> : <Onboarding onOpenModel={onOpenModel} nav={nav} />;
}
