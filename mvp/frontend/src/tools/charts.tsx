/* Chart primitives for the AI usage page.

   Hand-rolled SVG rather than a charting dependency: three shapes are needed,
   the app already carries three.js, and the marks have to obey Manju's own
   design tokens in both themes.

   The palette is Manju's accent hues snapped to steps that pass the six
   categorical checks (validate_palette.js, all-pairs, both modes):
     light  #0891b2 · #7c3aed · #d97706   → all PASS on the surface #f7f9fb
     dark   #189fbd · #8b5cf6 · #c47c22   → all PASS on the surface #1c2833
   Manju's raw dark tokens (#22b8d4/#a78bfa/#f0a04b) sit above the dark
   lightness band and collapse the violet↔cyan pair to ΔE 7.1 under deuteranopia,
   so the dark slots are darker steps of the same hues, not the UI tokens.

   Slot 4 (green) is a reserve for a fourth metered use case; it clears the
   adjacent-pair check in the 6–8 band, which is legal only because every chart
   here ships a legend, 2px surface gaps and a table view. A fifth use case
   folds into the neutral slot rather than minting a hue. */

import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { ManualResizeObserver } from '../three/manualResize';

const LIGHT_SLOTS = ['#0891b2', '#7c3aed', '#d97706', '#16a34a'];
const DARK_SLOTS = ['#189fbd', '#8b5cf6', '#c47c22', '#2f9e5b'];
const NEUTRAL = { light: '#64748b', dark: '#7d93a8' };

export function useIsDark(): boolean {
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === 'dark');
  useEffect(() => {
    const observer = new MutationObserver(() =>
      setDark(document.documentElement.dataset.theme === 'dark'));
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, []);
  return dark;
}

/* Colour follows the entity, never its rank: the slot is chosen by the use
   case's position in a stable order, so filtering or re-sorting never repaints
   a series the reader has already learned. */
export function seriesColor(order: string[], id: string, dark: boolean): string {
  const slots = dark ? DARK_SLOTS : LIGHT_SLOTS;
  const index = order.indexOf(id);
  if (index < 0 || index >= slots.length) return dark ? NEUTRAL.dark : NEUTRAL.light;
  return slots[index];
}

/* Measure the host so one SVG unit is one CSS pixel. A viewBox left to scale
   would stretch the plot to the container's width and blow the chart's height
   out with it — a 210-unit plot becomes 380px tall on a wide screen, and the
   bars grow with it.

   ManualResizeObserver rather than the native one: the embedded webviews this
   app already works around ship a ResizeObserver that never fires (see
   three/manualResize.ts), which would pin every chart at the fallback width. */
/* Page max-width, its horizontal padding, and the chart card's — enough to
   predict the plot width when the host cannot be measured. */
const PAGE_MAX = 1120;
const PAGE_PAD = 56;
const CARD_PAD = 36;

const predictedWidth = (): number =>
  Math.max(320, Math.min(PAGE_MAX, window.innerWidth || PAGE_MAX) - PAGE_PAD - CARD_PAD);

export function useMeasuredWidth(): [(node: HTMLDivElement | null) => void, number] {
  /* Start from a viewport-derived guess, not a magic constant: a hidden
     embedded pane reports zero-size rects, and a chart frozen at some unrelated
     default width would be wrong at every viewport instead of just this one. */
  const [width, setWidth] = useState(predictedWidth);
  const observer = useRef<ManualResizeObserver | null>(null);
  const ref = useCallback((node: HTMLDivElement | null) => {
    observer.current?.disconnect();
    observer.current = null;
    if (!node) return;
    const watcher = new ManualResizeObserver(([entry]) => {
      /* A zero rect means "not laid out / pane hidden", never "zero wide";
         the observer keeps polling, so the real width arrives later. */
      setWidth(entry.contentRect.width > 0 ? entry.contentRect.width : predictedWidth());
    });
    watcher.observe(node);
    observer.current = watcher;
  }, []);
  useEffect(() => () => observer.current?.disconnect(), []);
  return [ref, width];
}

export function usePrefersReducedMotion(): boolean {
  const [reduced] = useState(
    () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false
  );
  return reduced;
}

/* Grow-in on mount. Charts animate their marks from the baseline once; a
   reader who asked not to be animated gets the final frame immediately. */
export function useGrowIn(): boolean {
  const reduced = usePrefersReducedMotion();
  const [grown, setGrown] = useState(reduced);
  useEffect(() => {
    if (reduced) return;
    const id = requestAnimationFrame(() => setGrown(true));
    /* requestAnimationFrame is suspended in some embedded webviews (see
       three/devAdvance.ts); the timeout guarantees the marks appear anyway. */
    const fallback = setTimeout(() => setGrown(true), 120);
    return () => { cancelAnimationFrame(id); clearTimeout(fallback); };
  }, [reduced]);
  return grown;
}

/* Count-up that always lands on the true value: the rAF loop is a nicety, the
   timeout is the guarantee. A stalled frame clock must never leave a wrong
   number on a page about money. */
export function useCountUp(value: number, duration = 650): number {
  const reduced = usePrefersReducedMotion();
  const [shown, setShown] = useState(reduced ? value : 0);
  const from = useRef(0);
  useEffect(() => {
    if (reduced) { setShown(value); return; }
    const start = performance.now();
    const origin = from.current;
    let raf = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      const eased = 1 - (1 - t) ** 3;
      setShown(origin + (value - origin) * eased);
      if (t < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    const settle = setTimeout(() => { setShown(value); from.current = value; }, duration + 60);
    return () => { cancelAnimationFrame(raf); clearTimeout(settle); from.current = value; };
  }, [value, duration, reduced]);
  return shown;
}

/* ── tooltip ─────────────────────────────────────────────────────────────
   Values lead, labels follow. Series names key with a short stroke rather
   than a filled box, and are rendered as text nodes — a model or use-case
   name arrives from a ledger file and is never trusted as markup. */

export interface TooltipRow {
  color: string;
  label: string;
  value: string;
  muted?: string;
}

export function ChartTooltip({ x, y, title, rows, host }: {
  x: number; y: number; title: string; rows: TooltipRow[]; host: DOMRect | null;
}) {
  /* The host rect only decides which side to open on. Requiring it would hide
     the tooltip from keyboard users, who reach a mark by focus and never
     produce a pointer rect at all. */
  const flip = host !== null && host.width > 0 && x > host.width * 0.6;
  return (
    <div
      className="charttip"
      style={{ left: x, top: y, transform: `translate(${flip ? 'calc(-100% - 14px)' : '14px'}, -50%)` }}
      role="tooltip"
    >
      <div className="cttitle">{title}</div>
      {rows.map((row) => (
        <div className="ctrow" key={row.label}>
          <span className="ctkey" style={{ background: row.color }} />
          <span className="ctlabel">{row.label}</span>
          <b className="ctvalue">{row.value}</b>
          {row.muted && <span className="ctmuted">{row.muted}</span>}
        </div>
      ))}
    </div>
  );
}

/* Where a focused row's tooltip should open: its own box, not the pointer. */
const rowAnchor = (element: HTMLElement): { x: number; y: number } => ({
  x: element.offsetLeft + element.offsetWidth * 0.5,
  y: element.offsetTop + element.offsetHeight * 0.5
});

export function Legend({ items }: { items: { color: string; label: string }[] }) {
  return (
    <div className="chartlegend">
      {items.map((item) => (
        <span className="cli" key={item.label}>
          <span className="clswatch" style={{ background: item.color }} />
          {item.label}
        </span>
      ))}
    </div>
  );
}

export function ChartFrame({ title, hint, right, children }: {
  title: string; hint?: string; right?: ReactNode; children: ReactNode;
}) {
  return (
    <section className="chartcard">
      <header className="chhead">
        <div>
          <h3 className="chtitle">{title}</h3>
          {hint && <p className="chhint">{hint}</p>}
        </div>
        {right}
      </header>
      {children}
    </section>
  );
}

/* ── stacked columns ─────────────────────────────────────────────────────
   Part-to-whole over time. One column per bucket, one segment per series,
   2px surface gaps doing the separating (never a stroke), 4px rounded cap on
   the topmost segment only — the data end — and square at the baseline. */

export interface StackedPoint {
  bucket: string;
  label: string;
  values: { id: string; label: string; value: number; color: string }[];
}

const NICE_STEPS = [1, 2, 2.5, 5, 10];

/* The top tick must be at or above the peak: a scale that stops below its own
   maximum draws marks outside the plot and misstates every value under them. */
export function niceTicks(max: number, count = 4): number[] {
  if (!(max > 0) || !Number.isFinite(max)) return [0];
  const raw = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = (NICE_STEPS.find((s) => s * magnitude >= raw) ?? 10) * magnitude;
  const ticks: number[] = [];
  for (let index = 0; index <= count * 4; index++) {
    const value = step * index;
    ticks.push(value);
    if (value >= max - step * 1e-9) break;
  }
  return ticks;
}

export function StackedColumns({ points, height = 210, format, emptyNote }: {
  points: StackedPoint[];
  height?: number;
  format: (value: number) => string;
  emptyNote: string;
}) {
  const [hostRef, width] = useMeasuredWidth();
  const [hover, setHover] = useState<number | null>(null);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const grown = useGrowIn();

  const pad = { top: 12, right: 14, bottom: 26, left: 56 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const totals = points.map((p) => p.values.reduce((n, v) => n + v.value, 0));
  const peak = Math.max(...totals, 0);
  if (!peak) return <div ref={hostRef}><p className="chartempty">{emptyNote}</p></div>;

  const ticks = niceTicks(peak);
  const top = ticks[ticks.length - 1] || peak;
  const band = plotW / points.length;
  const barW = Math.min(24, band * 0.62);
  const yOf = (value: number) => pad.top + plotH - (value / top) * plotH;

  /* Label every bucket only when they fit; otherwise thin them out evenly so
     the axis never collides with itself. */
  const labelEvery = Math.max(1, Math.ceil(points.length / 8));

  return (
    <div
      className="chartplot"
      ref={hostRef}
      onPointerLeave={() => setHover(null)}
      onPointerMove={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        setRect(box);
        const index = Math.floor((e.clientX - box.left - pad.left) / band);
        setHover(index >= 0 && index < points.length ? index : null);
      }}
    >
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width={width}
        height={height}
        className="chartsvg"
        role="img"
      >
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="chgrid" x1={pad.left} x2={width - pad.right} y1={yOf(tick)} y2={yOf(tick)} />
            <text className="chtick" x={pad.left - 8} y={yOf(tick) + 3.5} textAnchor="end">
              {format(tick)}
            </text>
          </g>
        ))}

        {points.map((point, index) => {
          const x = pad.left + band * index + (band - barW) / 2;
          let cursor = 0;
          const segments = point.values.filter((v) => v.value > 0);
          return (
            <g key={point.bucket} className={'chcol' + (hover === index ? ' on' : '')}>
              {hover === index && (
                <rect className="chband" x={pad.left + band * index} y={pad.top} width={band} height={plotH} />
              )}
              {segments.map((segment, si) => {
                const y0 = yOf(cursor);
                cursor += segment.value;
                const y1 = yOf(cursor);
                /* 2px surface gap between touching segments — the separator is
                   white space, not a border. */
                const gap = si === segments.length - 1 ? 0 : 2;
                const h = Math.max(1, y0 - y1 - gap);
                const isTop = si === segments.length - 1;
                return (
                  <rect
                    key={segment.id}
                    x={x}
                    y={y1 + gap}
                    width={barW}
                    height={h}
                    rx={isTop ? 4 : 0}
                    fill={segment.color}
                    style={{
                      transform: `scaleY(${grown ? 1 : 0})`,
                      transformOrigin: `0px ${pad.top + plotH}px`,
                      transition: `transform .55s cubic-bezier(.22,1,.36,1) ${index * 28}ms`
                    }}
                  />
                );
              })}
              {index % labelEvery === 0 && (
                <text className="chtick" x={pad.left + band * index + band / 2} y={height - 8} textAnchor="middle">
                  {point.label}
                </text>
              )}
            </g>
          );
        })}
        <line className="chaxis" x1={pad.left} x2={width - pad.right} y1={pad.top + plotH} y2={pad.top + plotH} />
      </svg>

      {hover !== null && points[hover] && (
        <ChartTooltip
          host={rect}
          x={pad.left + band * hover + band / 2}
          y={(rect?.height ?? height) / 2}
          title={points[hover].label}
          rows={[
            ...points[hover].values
              .filter((v) => v.value > 0)
              .map((v) => ({ color: v.color, label: v.label, value: format(v.value) })),
            ...(totals[hover] === 0 ? [] : [{
              color: 'transparent', label: 'Total', value: format(totals[hover])
            }])
          ]}
        />
      )}
    </div>
  );
}

/* ── horizontal value bars ───────────────────────────────────────────────
   Magnitude, low→high, with the value direct-labelled at the tip. The label
   only rides inside the bar when it measurably fits; otherwise it sits past
   the end, so text is never clipped by its own mark. */

export interface ValueBar {
  id: string;
  label: string;
  sub: string;
  value: number;
  color: string;
  tooltip: TooltipRow[];
}

export function ValueBars({ bars, format, emptyNote }: {
  bars: ValueBar[]; format: (value: number) => string; emptyNote: string;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [point, setPoint] = useState({ x: 0, y: 0 });
  const grown = useGrowIn();
  const peak = Math.max(...bars.map((b) => b.value), 0);
  if (!bars.length || peak <= 0) return <p className="chartempty">{emptyNote}</p>;

  return (
    <div
      className="valuebars"
      onPointerLeave={() => setHover(null)}
      onPointerMove={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        setRect(box);
        setPoint({ x: e.clientX - box.left, y: e.clientY - box.top });
      }}
    >
      {bars.map((bar, index) => (
        <div
          className={'vbrow' + (hover === bar.id ? ' on' : '')}
          key={bar.id}
          onPointerEnter={() => setHover(bar.id)}
          tabIndex={0}
          onFocus={(e) => { setHover(bar.id); setPoint(rowAnchor(e.currentTarget)); }}
          onBlur={() => setHover(null)}
        >
          <div className="vblabel">
            <span className="vbname">{bar.label}</span>
            <span className="vbsub">{bar.sub}</span>
          </div>
          <div className="vbtrack">
            <div
              className="vbfill"
              style={{
                background: bar.color,
                width: grown ? `${Math.max(1.5, (bar.value / peak) * 100)}%` : '0%',
                transitionDelay: `${index * 45}ms`
              }}
            />
          </div>
          <span className="vbvalue">{format(bar.value)}</span>
        </div>
      ))}
      {/* No `rect` guard: a keyboard user reaches a row by focus and never
          produces one, and the tooltip is their only readout besides the table. */}
      {hover && (
        <ChartTooltip
          host={rect}
          x={point.x}
          y={point.y}
          title={bars.find((b) => b.id === hover)?.label ?? ''}
          rows={bars.find((b) => b.id === hover)?.tooltip ?? []}
        />
      )}
    </div>
  );
}

/* ── latency range bars ──────────────────────────────────────────────────
   p50 → p95 as a span with the max as a tick: one row per model, so a slow
   tail is visible as length rather than hidden inside an average. */

export interface RangeBar {
  id: string;
  label: string;
  sub: string;
  p50: number;
  p95: number;
  max: number;
  color: string;
}

export function RangeBars({ rows, format, emptyNote }: {
  rows: RangeBar[]; format: (ms: number) => string; emptyNote: string;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [point, setPoint] = useState({ x: 0, y: 0 });
  const grown = useGrowIn();
  const peak = Math.max(...rows.map((r) => r.max), 0);
  if (!rows.length || peak <= 0) return <p className="chartempty">{emptyNote}</p>;
  const pct = (value: number) => (value / peak) * 100;

  return (
    <div
      className="rangebars"
      onPointerLeave={() => setHover(null)}
      onPointerMove={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        setRect(box);
        setPoint({ x: e.clientX - box.left, y: e.clientY - box.top });
      }}
    >
      {rows.map((row, index) => (
        <div
          className={'rbrow' + (hover === row.id ? ' on' : '')}
          key={row.id}
          onPointerEnter={() => setHover(row.id)}
          tabIndex={0}
          onFocus={(e) => { setHover(row.id); setPoint(rowAnchor(e.currentTarget)); }}
          onBlur={() => setHover(null)}
        >
          <div className="vblabel">
            <span className="vbname">{row.label}</span>
            <span className="vbsub">{row.sub}</span>
          </div>
          <div className="rbtrack">
            <div
              className="rbspan"
              style={{
                background: row.color,
                left: `${pct(row.p50)}%`,
                width: grown ? `${Math.max(1.2, pct(row.p95) - pct(row.p50))}%` : '0%',
                transitionDelay: `${index * 45}ms`
              }}
            />
            <span className="rbdot" style={{ left: `${pct(row.p50)}%`, background: row.color }} />
            <span className="rbtickmark" style={{ left: `${pct(row.max)}%` }} title="slowest call" />
          </div>
          <span className="vbvalue">{format(row.p50)}<span className="rbsep">→</span>{format(row.p95)}</span>
        </div>
      ))}
      {hover && (() => {
        const row = rows.find((r) => r.id === hover);
        if (!row) return null;
        return (
          <ChartTooltip
            host={rect}
            x={point.x}
            y={point.y}
            title={row.label}
            rows={[
              { color: row.color, label: 'median (p50)', value: format(row.p50) },
              { color: row.color, label: 'p95', value: format(row.p95) },
              { color: 'transparent', label: 'slowest', value: format(row.max) }
            ]}
          />
        );
      })()}
    </div>
  );
}
