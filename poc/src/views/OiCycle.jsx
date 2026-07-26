import React from 'react';
import { OI_RING, OI_STAGES, OI_EDGES, OI_CENTRE, OI_LEAD, OI_VERDICT, OI_NOTE } from '../data/journey.js';

/* ── Graph 3b · The operational-intelligence cycle ─────────────────────────
   Five stages on a ring, each arrow labelled with what crosses it. Drawn as a
   real circle rather than a left-to-right chain, because the point of the
   diagram is that it has no end: the twin is a link, not the destination. */

const { cx, cy, r, bw, bh, w, h, top } = OI_RING;
const D2R = Math.PI / 180;
const N = OI_STAGES.length;

/* stage i sits at 12 o'clock + i steps clockwise */
const angleOf = (i) => (-90 + i * (360 / N)) * D2R;
const pointAt = (a, radius) => [cx + radius * Math.cos(a), cy + radius * Math.sin(a)];
/* clearance either side of a box, so the arc starts and ends in the gap */
const GAP = 25 * D2R;

function md(text) {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (
    i % 2 ? <b key={i}>{part}</b> : <React.Fragment key={i}>{part}</React.Fragment>
  ));
}

export default function OiCycle({ nav }) {
  const [sel, setSel] = React.useState('bau');
  const s = OI_STAGES.find((x) => x.id === sel) || OI_STAGES[0];

  return (
    <div className="gsplit">
      <div className="gwrap">
        <div className="ghead">
          {nav}
          <div className="btitle">The operational-intelligence cycle</div>
          <div className="bsub">{md(OI_LEAD)}</div>
          <div className="bsub" style={{ marginTop: '8px', color: 'var(--amber)' }}>{OI_VERDICT}</div>
        </div>

        <svg viewBox={`0 ${top} ${w} ${h}`} className="gsvg tall" preserveAspectRatio="xMidYMin meet">
          <defs>
            <marker id="oiarr" markerWidth="9" markerHeight="9" refX="7.5" refY="4.5" orient="auto">
              <path d="M0,0 L9,4.5 L0,9 Z" fill="#3fe3d6" />
            </marker>
          </defs>

          {/* the ring itself, so the loop reads as continuous under the arrows */}
          <circle cx={cx} cy={cy} r={r} className="oiring" />

          {/* one arc per hop, ending just short of the next box */}
          {OI_EDGES.map((e, i) => {
            const a0 = angleOf(i) + GAP;
            const a1 = angleOf(i + 1) - GAP;
            const [x0, y0] = pointAt(a0, r);
            const [x1, y1] = pointAt(a1, r);
            const mid = (angleOf(i) + angleOf(i + 1)) / 2;
            /* labels ride just inside the ring: outside, the long one collides
               with the box at 12 o'clock; inside, every gap is open space */
            const [lx, ly] = pointAt(mid, r - 62);
            const lines = e.label;
            return (
              <g key={i} className="oiedge">
                <path d={`M ${x0} ${y0} A ${r} ${r} 0 0 1 ${x1} ${y1}`} markerEnd="url(#oiarr)" />
                <rect x={lx - Math.max(...lines.map((t) => t.length)) * 3.3 - 8} y={ly - 11 - (lines.length - 1) * 7}
                  width={Math.max(...lines.map((t) => t.length)) * 6.6 + 16} height={lines.length * 15 + 6}
                  rx={6} className="oilabelbg" />
                <text x={lx} y={ly - (lines.length - 1) * 7} className="oilabel" textAnchor="middle">
                  {lines.map((t, j) => <tspan key={j} x={lx} dy={j ? 15 : 0}>{t}</tspan>)}
                </text>
              </g>
            );
          })}

          {/* what the loop is, in the middle it circles */}
          <text x={cx} y={cy - 12} className="oicentrek" textAnchor="middle">{OI_CENTRE.k}</text>
          <text x={cx} y={cy + 12} className="oicentrev" textAnchor="middle">{OI_CENTRE.v}</text>
          <text x={cx} y={cy + 30} className="oicentrev" textAnchor="middle">{OI_CENTRE.v2}</text>

          {OI_STAGES.map((stage, i) => {
            const [px, py] = pointAt(angleOf(i), r);
            const x = px - bw / 2;
            const y = py - bh / 2;
            return (
              <g key={stage.id} className={'jhit' + (sel === stage.id ? ' on' : '')} onClick={() => setSel(stage.id)}>
                <rect x={x} y={y} width={bw} height={bh} rx={12} className={'jbox st-' + stage.st} />
                <circle cx={x + 26} cy={y + 30} r={14} className="jnum" />
                <text x={x + 26} y={y + 34} className="jnumtxt" textAnchor="middle">{stage.n}</text>
                <text x={x + 50} y={y + 30} className="jname">{stage.icon} {stage.name}</text>
                <text x={x + 50} y={y + 52} className="jwhere">{stage.sub}</text>
                <circle cx={x + bw - 16} cy={y + 16} r={4.5} className={'jpip st-' + stage.st} />
              </g>
            );
          })}
        </svg>

        <div className="jloop"><span className="jloopico">↺</span>{OI_NOTE}</div>
      </div>

      <div className="gpanel">
        <div className="gpanhd" style={{ '--ac': s.st === 'live' ? '#3fd99b' : s.st === 'partial' ? '#e7b24d' : '#7e8c98' }}>
          <div className="gpanname">{s.icon} {s.name}</div>
          <div className="gpanmeta">
            <span className={'stchip st-' + (s.st === 'planned' ? 'post' : s.st)}>
              {s.st === 'live' ? 'built' : s.st === 'partial' ? 'partly built' : 'not built'}
            </span>
            <span className="chip2">step {s.n} of {N}</span>
            {s.where && s.where !== '—' && <span className="chip2">{s.where}</span>}
          </div>
        </div>
        <div className="gpanbody">
          <div className="seclbl">What happens here</div>
          <div className="glead">{s.does}</div>
          <div className="seclbl" style={{ marginTop: '18px' }}>What it produces</div>
          <div className="glead">{s.gives}</div>
          <div className="seclbl" style={{ marginTop: '18px' }}>Carried by</div>
          <div className="gmembers">
            {s.touches.map((t) => <span key={t} className="gmem static">{t}</span>)}
          </div>
          {s.gap && (<>
            <div className="seclbl" style={{ marginTop: '18px' }}>Gap today</div>
            <div className="jgap">{s.gap}</div>
          </>)}
        </div>
      </div>
    </div>
  );
}
