import React from 'react';
import { MODEL } from '../data/model.js';

/* ── Graph 1 · The Semantic Twin ───────────────────────────────────────────
   The diagram is the shape everyone has already seen on the whiteboard —
   Resource wrapping Domain and Definition, Connection running between Domains,
   Binding running across the middle — with every box clickable so the rules
   behind it are one click away instead of one document away. */

/* geometry (viewBox units) */
const G = {
  w: 980, h: 520,
  res: { x: 18, y: 16, w: 944, h: 486 },
  dom: { x: 58, y: 76, w: 392, h: 396 },
  def: { x: 530, y: 76, w: 392, h: 396 },
  domItems: [
    { id: 'project', x: 88, y: 130, w: 228, h: 84 },
    { id: 'topic', x: 88, y: 236, w: 228, h: 84 },
    { id: 'entity', x: 88, y: 342, w: 228, h: 84 }
  ],
  defItems: [
    { id: 'topictemplate', x: 556, y: 132, w: 244, h: 62 },
    { id: 'connectiontype', x: 556, y: 200, w: 244, h: 62 },
    { id: 'view', x: 556, y: 268, w: 244, h: 62 },
    { id: 'action', x: 556, y: 336, w: 244, h: 62 },
    { id: 'calculation', x: 556, y: 404, w: 244, h: 62 }
  ]
};

const stClass = (st) => 'gbox st-' + st;

/* a double-headed arrow, vertical or horizontal */
function DoubleArrow({ x1, y1, x2, y2, color, dim }) {
  const head = 9;
  const vert = x1 === x2;
  const d = vert
    ? `M ${x1} ${y1 + head} L ${x1} ${y2 - head}`
    : `M ${x1 + head} ${y1} L ${x2 - head} ${y1}`;
  const tri = (px, py, dir) => vert
    ? `${px},${py} ${px - head * 0.7},${py + dir * head} ${px + head * 0.7},${py + dir * head}`
    : `${px},${py} ${px + dir * head},${py - head * 0.7} ${px + dir * head},${py + head * 0.7}`;
  return (
    <g className={'garrow' + (dim ? ' dim' : '')} style={{ '--ac': color }}>
      <path d={d} />
      <polygon points={vert ? tri(x1, y1, 1) : tri(x1, y1, 1)} />
      <polygon points={vert ? tri(x2, y2, -1) : tri(x2, y2, -1)} />
    </g>
  );
}

export default function CoreModel() {
  const [sel, setSel] = React.useState('resource');
  const d = detailFor(sel);

  const box = (item, block, big) => (
    <g key={item.id} onClick={() => setSel(item.id)} className={'ghit' + (sel === item.id ? ' on' : '')}>
      <rect x={item.x} y={item.y} width={item.w} height={item.h} rx={big ? 13 : 11}
        className={stClass(block.status)} style={{ '--ac': block.color }} />
      <text x={item.x + item.w / 2} y={item.y + (big ? item.h / 2 - 6 : item.h / 2 - 3)}
        className={big ? 'gname' : 'gname sm'} textAnchor="middle">{block.name}</text>
      <text x={item.x + item.w / 2} y={item.y + (big ? item.h / 2 + 16 : item.h / 2 + 14)}
        className="gsub" textAnchor="middle">{block.example ? shortExample(block) : ''}</text>
      {block.status === 'post' && (
        <text x={item.x + item.w - 12} y={item.y + 17} className="gpost" textAnchor="end">post-MVP</text>
      )}
    </g>
  );

  return (
    <div className="gsplit">
      <div className="gwrap">
        <div className="ghead">
          <div className="btitle">{MODEL.title}</div>
          <div className="bsub">{md(MODEL.lead)}</div>
          <div className="glegend">
            {MODEL.legend.map((l) => (
              <span key={l.st} className={'gleg st-' + l.st}><i /> {l.label}</span>
            ))}
          </div>
        </div>

        <svg viewBox={`0 0 ${G.w} ${G.h}`} className="gsvg" preserveAspectRatio="xMidYMin meet">
          {/* Resource — the addressing root */}
          <g onClick={() => setSel('resource')} className={'ghit' + (sel === 'resource' ? ' on' : '')}>
            <rect x={G.res.x} y={G.res.y} width={G.res.w} height={G.res.h} rx={26}
              className="gbox root" style={{ '--ac': MODEL.root.color }} />
            <text x={G.w / 2} y={G.res.y + 30} className="ggroup" textAnchor="middle">Resource</text>
            <text x={G.w / 2} y={G.res.y + 48} className="gsub" textAnchor="middle">{MODEL.root.tag}</text>
          </g>

          {/* Domain */}
          <g onClick={() => setSel('domain')} className={'ghit' + (sel === 'domain' ? ' on' : '')}>
            <rect x={G.dom.x} y={G.dom.y} width={G.dom.w} height={G.dom.h} rx={20}
              className="gbox group" style={{ '--ac': MODEL.groups[0].color }} />
            <text x={G.dom.x + G.dom.w / 2} y={G.dom.y + 28} className="ggroup" textAnchor="middle">Domain</text>
            <text x={G.dom.x + G.dom.w / 2} y={G.dom.y + 45} className="gsub" textAnchor="middle">
              {MODEL.groups[0].q}
            </text>
          </g>
          {G.domItems.map((it) => box(it, MODEL.blocks[it.id], true))}

          {/* Connection — Domain ↕ Domain */}
          <g onClick={() => setSel('connection')} className={'ghit' + (sel === 'connection' ? ' on' : '')}>
            <DoubleArrow x1={372} y1={140} x2={372} y2={420} color="#3fe3d6" />
            <rect x={352} y={238} width={40} height={86} rx={7} className="glabelbg" />
            <text x={372} y={281} className="glabel vert" textAnchor="middle"
              transform="rotate(-90 372 281)">Connection</text>
          </g>

          {/* Binding — Domain ↔ Definition */}
          <g onClick={() => setSel('binding')} className={'ghit' + (sel === 'binding' ? ' on' : '')}>
            <DoubleArrow x1={452} y1={274} x2={528} y2={274} color="#e7b24d" />
            <rect x={456} y={286} width={68} height={20} rx={6} className="glabelbg" />
            <text x={490} y={300} className="glabel" textAnchor="middle">Binding</text>
          </g>

          {/* Definition */}
          <g onClick={() => setSel('definition')} className={'ghit' + (sel === 'definition' ? ' on' : '')}>
            <rect x={G.def.x} y={G.def.y} width={G.def.w} height={G.def.h} rx={20}
              className="gbox group" style={{ '--ac': MODEL.groups[1].color }} />
            <text x={G.def.x + G.def.w / 2} y={G.def.y + 28} className="ggroup" textAnchor="middle">Definition</text>
            <text x={G.def.x + G.def.w / 2} y={G.def.y + 45} className="gsub" textAnchor="middle">
              {MODEL.groups[1].q}
            </text>
          </g>
          {G.defItems.map((it) => box(it, MODEL.blocks[it.id], false))}

          {/* Dependency — Definition ↺ Definition */}
          <g onClick={() => setSel('dependency')} className={'ghit' + (sel === 'dependency' ? ' on' : '')}>
            <path className="garrow dim" style={{ '--ac': '#a78bfa' }}
              d="M 804 156 C 872 156 872 274 810 274" markerEnd="url(#gdep)" />
            <rect x={846} y={192} width={40} height={50} rx={7} className="glabelbg" />
            <text x={866} y={217} className="glabel vert" textAnchor="middle"
              transform="rotate(-90 866 217)">Dependency</text>
          </g>

          <defs>
            <marker id="gdep" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 Z" fill="#a78bfa" opacity=".7" />
            </marker>
          </defs>
        </svg>

        {/* the table from the whiteboard, restated */}
        <div className="gmatrix">
          <div className="seclbl">Projects × Topics — and where an Entity sits</div>
          <table className="mtx">
            <thead>
              <tr>
                <th className="corner"><span className="cx">Topic →</span><span className="cy">Project ↓</span></th>
                {MODEL.matrix.cols.map((c) => <th key={c.id}>{c.name}</th>)}
              </tr>
            </thead>
            <tbody>
              {MODEL.matrix.rows.map((r) => (
                <tr key={r.id}>
                  <th>{r.name}</th>
                  {r.cells.map((c, i) => (
                    <td key={i} className={(c.empty ? 'empty' : '') + (c.shared ? ' shared' : '')}>
                      {c.name}{c.shared && <span className="mshare">⟡</span>}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <div className="gcap">{MODEL.matrix.caption}</div>
          <div className="gnote">⟡ {MODEL.matrix.note}</div>
        </div>

        {/* who may produce which class of information */}
        <div className="gfacts">
          <div className="seclbl">Three classes of information — and who is allowed to write each</div>
          <div className="factrow">
            {MODEL.facts.map((f) => (
              <div key={f.k} className="factcard" style={{ '--ac': f.color }}>
                <div className="fk">{f.k}</div>
                <div className="fby">produced by {f.by}</div>
                <div className="fv">{f.v}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="grules">
          <div className="seclbl">The six rules that keep the model honest</div>
          {MODEL.rules.map((r) => (
            <div key={r.k} className="rulerow"><span className="rk">{r.k}</span><span className="rv">{r.v}</span></div>
          ))}
        </div>
      </div>

      <div className="gpanel">
        <div className="gpanhd" style={{ '--ac': d.color }}>
          <div className="gpanname">{d.name}</div>
          <div className="gpanmeta">
            <span className={'stchip st-' + d.status}>{stLabel(d.status)}</span>
            {d.ends && <span className="chip2">{d.ends}</span>}
            {d.axis && <span className="chip2">{d.axis === 'horizontal' ? 'composes horizontally' : d.axis === 'vertical' ? 'organizes vertically' : 'sits at the intersection'}</span>}
          </div>
        </div>
        <div className="gpanbody">
          <div className="glead">{d.lead}</div>
          {d.bullets && d.bullets.map((b, i) => (
            <div key={i} className="gbullet"><span className="bdot" />{md(b)}</div>
          ))}
          {d.example && (<><div className="seclbl" style={{ marginTop: '18px' }}>In the cement demo</div>
            <div className="gexample">{d.example}</div></>)}
          {d.members && (<><div className="seclbl" style={{ marginTop: '18px' }}>Concrete types</div>
            <div className="gmembers">
              {d.members.map((m) => (
                <button key={m} className="gmem" onClick={() => setSel(m)}>{MODEL.blocks[m].name}</button>
              ))}
            </div></>)}
          {sel === 'resource' && (<>
            <div className="seclbl" style={{ marginTop: '18px' }}>Not a Resource</div>
            <div className="gexample">Property · Connection · Binding · Version · Run · Evidence · Document Chunk — they have identities, but none of them is addressed, authorized or versioned on its own.</div>
          </>)}
        </div>
      </div>
    </div>
  );
}

/* resolve a selection id to a panel record */
function detailFor(id) {
  if (id === 'resource') return { ...MODEL.root };
  if (id === 'domain') return { ...MODEL.groups[0] };
  if (id === 'definition') return { ...MODEL.groups[1] };
  if (id === 'property') return { ...MODEL.property };
  const link = MODEL.links.find((l) => l.id === id);
  if (link) return link;
  return MODEL.blocks[id] || MODEL.root;
}

const stLabel = (st) => (st === 'live' ? 'built in the MVP' : st === 'partial' ? 'partly built' : 'post-MVP');

/* first clause of the example line, trimmed to a whole word for the diagram box */
function shortExample(block) {
  const first = (block.example || '').split('·')[0].trim();
  if (first.length <= 26) return first;
  const cut = first.slice(0, 26);
  return cut.slice(0, cut.lastIndexOf(' ')).replace(/[—,–]$/, '').trim() + '…';
}

/* **bold** → <b> — the only markup the copy uses */
function md(text) {
  return text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <b key={i}>{part}</b> : <React.Fragment key={i}>{part}</React.Fragment>));
}
