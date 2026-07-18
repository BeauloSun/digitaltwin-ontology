import { startTransition, useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

/* View-switch "materialize curtain": a particle front sweeps across the screen,
   veils it, the route swaps behind full cover, and the veil recedes revealing the
   new view.

   Heavy views load DURING the cover: navigation fires (inside startTransition) the
   moment the veil is opaque, and the unveil waits until the incoming view signals
   readiness via signalViewReady() — first rendered frame with no pending loads —
   capped at READY_CAP so nothing can strand the curtain. While waiting, a CSS-
   compositor loading cluster (floating particles) stays animated even if the main
   thread is blocked by scene construction. Cleanup is side-effect-free (StrictMode
   runs it once at mount); wall-clock fallbacks guarantee arrival if rAF stalls. */

const ORDER = ['/twin', '/sphere', '/explorer'];
const COVER = 380;
const HOLD = 90;
const UNCOVER = 420;
const READY_CAP = 2500;
const NAV_FALLBACK_MS = 700;
const END_FALLBACK_MS = 8000;

const easeInOut = (u: number) => (u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2);
const clamp01 = (v: number) => Math.max(0, Math.min(1, v));

/* Views call this once their first real frame is in (no pending loads).
   The curtain unveils as soon as it hears it. */
export function signalViewReady() {
  window.dispatchEvent(new Event('manju:view-ready'));
}

export interface CurtainJob { to: string; dir: 1 | -1 }

export function useViewCurtain() {
  const navigate = useNavigate();
  const location = useLocation();
  const [job, setJob] = useState<CurtainJob | null>(null);

  const go = (to: string) => {
    if (job) return;
    if (location.pathname.startsWith(to)) {
      navigate(to); /* same view (e.g. explorer subpage → explorer home): no effect */
      return;
    }
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      navigate(to);
      return;
    }
    const cur = ORDER.findIndex((p) => location.pathname.startsWith(p));
    const tgt = ORDER.findIndex((p) => to.startsWith(p));
    setJob({ to, dir: tgt >= cur ? 1 : -1 });
  };

  return { job, go, navigate, clear: () => setJob(null), pathname: location.pathname };
}

interface Particle { x: number; y: number; vx: number; vy: number; age: number; life: number; size: number; color: string }

export function Curtain({ job, navigate, onDone }: { job: CurtainJob; navigate: (to: string) => void; onDone: () => void }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const loaderRef = useRef<HTMLDivElement>(null);
  /* survives StrictMode's mount→cleanup→mount cycle without side effects */
  const run = useRef({
    tCover: 0, tUn: -1, last: 0,
    navigated: false, navAt: 0, ready: false, done: false
  });

  useEffect(() => {
    run.current = { tCover: 0, tUn: -1, last: 0, navigated: false, navAt: 0, ready: false, done: false };
    const canvas = canvasRef.current!;
    const ctx = canvas.getContext('2d')!;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = window.innerWidth;
    const H = window.innerHeight;
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const css = getComputedStyle(document.documentElement);
    const accent = css.getPropertyValue('--accent').trim() || '#22b8d4';
    const violet = css.getPropertyValue('--violet').trim() || '#7c3aed';
    const warn = css.getPropertyValue('--warn').trim() || '#d97706';
    const colors = [accent, accent, violet, warn, '#eaf6ff'];
    const particles: Particle[] = [];

    /* coverT: 0..COVER sweep-in; unT: -1 = holding, else 0..HOLD+UNCOVER sweep-out */
    const veilInterval = (coverT: number, unT: number): [number, number, number] => {
      const cover = easeInOut(clamp01(coverT / COVER));
      const un = unT < 0 ? 0 : easeInOut(clamp01((unT - HOLD) / UNCOVER));
      if (job.dir === 1) {
        const a = un * W;
        const b = cover * W;
        return [a, b, coverT < COVER ? b : a];
      }
      const a = W - cover * W;
      const b = W - un * W;
      return [a, b, coverT < COVER ? a : b];
    };

    const paint = (coverT: number, unT: number, dt: number) => {
      ctx.clearRect(0, 0, W, H);
      const drift = coverT + Math.max(0, unT);
      const [x0, x1, edge] = veilInterval(coverT, unT);
      const w = Math.max(0, x1 - x0);

      if (w > 0.5) {
        const g = ctx.createLinearGradient(0, 0, 0, H);
        g.addColorStop(0, '#0b141f');
        g.addColorStop(0.5, '#0d1826');
        g.addColorStop(1, '#0a121b');
        ctx.fillStyle = g;
        ctx.fillRect(x0, 0, w, H);
        ctx.fillStyle = 'rgba(122, 240, 230, 0.035)';
        for (let y = (drift * 0.02) % 4; y < H; y += 4) ctx.fillRect(x0, y, w, 1);
        ctx.fillStyle = 'rgba(34, 184, 212, 0.05)';
        for (let i = 0; i < 3; i++) {
          const cx = x0 + ((i * 0.37 + (drift * 0.00012 * (i + 1)) % 1) % 1) * w;
          ctx.fillRect(cx - 14, 0, 28, H);
        }
      }

      const bandW = 46;
      const bg = ctx.createLinearGradient(edge - bandW * job.dir, 0, edge + bandW * job.dir, 0);
      bg.addColorStop(0, 'rgba(34, 184, 212, 0)');
      bg.addColorStop(0.65, 'rgba(34, 184, 212, 0.28)');
      bg.addColorStop(1, 'rgba(122, 240, 230, 0)');
      ctx.fillStyle = bg;
      ctx.fillRect(Math.min(edge - bandW, edge + bandW), 0, bandW * 2, H);
      ctx.fillStyle = 'rgba(214, 248, 255, 0.9)';
      ctx.fillRect(edge - 1.2, 0, 2.4, H);

      /* particles: dense while the edge moves, a gentle drizzle while holding */
      const edgeMoving = coverT < COVER || (unT >= HOLD && unT < HOLD + UNCOVER);
      const spawn = edgeMoving ? 7 : 2;
      for (let i = 0; i < spawn; i++) {
        particles.push({
          x: edgeMoving ? edge + (Math.random() - 0.5) * 12 : x0 + Math.random() * w,
          y: Math.random() * H,
          vx: (0.12 + Math.random() * 0.5) * job.dir * (Math.random() < 0.25 ? -0.4 : 1) * (edgeMoving ? 1 : 0.25),
          vy: (Math.random() - 0.5) * (edgeMoving ? 0.06 : 0.03),
          age: 0,
          life: 260 + Math.random() * 340,
          size: 0.8 + Math.random() * 2.2,
          color: colors[(Math.random() * colors.length) | 0]
        });
      }
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i];
        p.age += dt;
        if (p.age > p.life) { particles.splice(i, 1); continue; }
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        const k = 1 - p.age / p.life;
        const streak = p.vx * dt * 3.2;
        ctx.strokeStyle = p.color;
        ctx.globalAlpha = 0.55 * k;
        ctx.lineWidth = p.size;
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(p.x - streak, p.y);
        ctx.stroke();
        ctx.globalAlpha = 0.9 * k;
        ctx.fillStyle = p.color;
        ctx.fillRect(p.x - p.size / 2, p.y - p.size / 2, p.size, p.size);
        ctx.globalAlpha = 1;
      }
    };

    const doNav = () => {
      const s = run.current;
      if (s.navigated) return;
      s.navigated = true;
      s.navAt = performance.now();
      /* time-sliced route render: the curtain keeps animating while React builds the view */
      startTransition(() => navigate(job.to));
    };
    const finish = () => {
      if (run.current.done) return;
      run.current.done = true;
      if (!run.current.navigated) { run.current.navigated = true; navigate(job.to); }
      onDone();
    };
    const onReady = () => {
      if (run.current.navigated) run.current.ready = true;
    };
    window.addEventListener('manju:view-ready', onReady);

    let raf = 0;
    const loop = (now: number) => {
      const s = run.current;
      const dt = s.last ? Math.min(48, now - s.last) : 16.7;
      s.last = now;

      if (s.tCover < COVER) {
        s.tCover = Math.min(COVER, s.tCover + dt);
        if (s.tCover >= COVER) doNav();
      } else if (s.tUn < 0) {
        /* fully covered: wait for the incoming view (or the cap) */
        doNav();
        const waited = s.navAt ? now - s.navAt : 0;
        if (s.ready || waited >= READY_CAP) {
          s.tUn = 0;
          loaderRef.current?.classList.add('gone');
        }
      } else {
        s.tUn += dt;
      }

      paint(s.tCover, s.tUn, dt);
      if (s.tUn >= HOLD + UNCOVER + 30) { finish(); return; }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);

    /* wall-clock guarantees for environments where rAF stalls or never runs */
    const tNavFallback = window.setTimeout(doNav, NAV_FALLBACK_MS);
    const tEndFallback = window.setTimeout(finish, END_FALLBACK_MS);

    /* dev hook: force-paint an arbitrary timeline moment (rAF-less tooling) */
    if (import.meta.env.DEV) {
      (window as unknown as { __vtPaint?: (ms: number) => void }).__vtPaint = (ms) =>
        paint(Math.min(ms, COVER), ms > COVER ? ms - COVER : -1, 16.7);
    }

    return () => {
      /* StrictMode runs this once right after mount — must stay side-effect-free */
      cancelAnimationFrame(raf);
      clearTimeout(tNavFallback);
      clearTimeout(tEndFallback);
      window.removeEventListener('manju:view-ready', onReady);
      if (import.meta.env.DEV) delete (window as unknown as { __vtPaint?: unknown }).__vtPaint;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job]);

  return (
    <>
      <canvas ref={canvasRef} className="vtcurtain" />
      {/* CSS-compositor loading cluster: keeps floating even while the main thread
          builds the incoming scene. Appears (via animation-delay) only if the hold
          outlasts the sweep; removed the moment the unveil starts. */}
      <div ref={loaderRef} className="vtload">
        <div className="vtring" />
        {[...Array(9)].map((_, i) => <i key={i} className={`vtdot d${i}`} />)}
        <div className="vtlabel">MATERIALIZING</div>
      </div>
    </>
  );
}
