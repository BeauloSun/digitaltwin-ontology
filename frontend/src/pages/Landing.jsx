import { useEffect, useRef } from 'react';

function ParticleSphere() {
  const canvasRef = useRef(null);
  const rafRef = useRef(0);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const DPR = Math.min(window.devicePixelRatio || 1, 2);
    let w = 0;
    let h = 0;

    const resize = () => {
      const r = canvas.parentElement.getBoundingClientRect();
      w = r.width;
      h = r.height;
      canvas.width = w * DPR;
      canvas.height = h * DPR;
      canvas.style.width = w + 'px';
      canvas.style.height = h + 'px';
      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    };
    resize();
    window.addEventListener('resize', resize);

    const N = 380;
    const radius = 220;
    const points = [];
    for (let i = 0; i < N; i++) {
      const phi = Math.acos(1 - (2 * (i + 0.5)) / N);
      const theta = Math.PI * (1 + Math.sqrt(5)) * i;
      points.push({
        x: Math.sin(phi) * Math.cos(theta),
        y: Math.sin(phi) * Math.sin(theta),
        z: Math.cos(phi),
        kind: Math.random() < 0.18 ? 'hub' : 'node',
      });
    }

    const edges = [];
    for (let i = 0; i < N; i++) {
      const dists = [];
      for (let j = 0; j < N; j++) {
        if (i === j) continue;
        const dx = points[i].x - points[j].x;
        const dy = points[i].y - points[j].y;
        const dz = points[i].z - points[j].z;
        dists.push({ j, d: dx * dx + dy * dy + dz * dz });
      }
      dists.sort((a, b) => a.d - b.d);
      for (let k = 0; k < 2; k++) edges.push([i, dists[k].j]);
    }

    function spawnStream(pts) {
      const target = pts[Math.floor(Math.random() * pts.length)];
      const side = Math.floor(Math.random() * 4);
      let ox;
      let oy;
      if (side === 0) {
        ox = -0.6 - Math.random() * 0.3;
        oy = (Math.random() - 0.5) * 1.2;
      } else if (side === 1) {
        ox = 0.6 + Math.random() * 0.3;
        oy = (Math.random() - 0.5) * 1.2;
      } else if (side === 2) {
        ox = (Math.random() - 0.5) * 1.4;
        oy = -0.6 - Math.random() * 0.3;
      } else {
        ox = (Math.random() - 0.5) * 1.4;
        oy = 0.6 + Math.random() * 0.3;
      }
      return {
        t: 0,
        speed: 0.003 + Math.random() * 0.006,
        ox,
        oy,
        target,
        hue: Math.random() < 0.5 ? 185 : Math.random() < 0.5 ? 265 : 320,
      };
    }

    const streams = [];
    for (let i = 0; i < 42; i++) streams.push(spawnStream(points));

    let rotY = 0;
    let rotX = -0.25;
    let mx = 0;
    let my = 0;
    const onMove = (e) => {
      const r = canvas.getBoundingClientRect();
      mx = (e.clientX - r.left - r.width / 2) / r.width;
      my = (e.clientY - r.top - r.height / 2) / r.height;
    };
    canvas.addEventListener('mousemove', onMove);

    function project(p, cx, cy) {
      const cosY = Math.cos(rotY);
      const sinY = Math.sin(rotY);
      const cosX = Math.cos(rotX);
      const sinX = Math.sin(rotX);
      const x = p.x;
      const y = p.y;
      const z = p.z;
      const x1 = x * cosY - z * sinY;
      const z1 = x * sinY + z * cosY;
      const y1 = y * cosX - z1 * sinX;
      const z2 = y * sinX + z1 * cosX;
      const persp = 600 / (600 + z2 * radius);
      return { sx: cx + x1 * radius * persp, sy: cy + y1 * radius * persp, depth: z2, scale: persp };
    }

    function frame() {
      ctx.clearRect(0, 0, w, h);
      const cx = w / 2;
      const cy = h / 2;
      rotY += 0.0018 + mx * 0.002;
      rotX += (-0.25 + my * 0.3 - rotX) * 0.02;

      ctx.lineWidth = 0.6;
      for (const [a, b] of edges) {
        const pa = project(points[a], cx, cy);
        const pb = project(points[b], cx, cy);
        const avg = (pa.depth + pb.depth) / 2;
        const alpha = Math.max(0, 0.08 + avg * 0.18);
        ctx.strokeStyle = `rgba(140,180,255,${alpha})`;
        ctx.beginPath();
        ctx.moveTo(pa.sx, pa.sy);
        ctx.lineTo(pb.sx, pb.sy);
        ctx.stroke();
      }

      for (const p of points) {
        const pp = project(p, cx, cy);
        const size = (p.kind === 'hub' ? 2.6 : 1.4) * pp.scale;
        const glow = p.kind === 'hub' ? 14 : 6;
        const alpha = 0.45 + pp.depth * 0.35;
        ctx.shadowBlur = glow;
        ctx.shadowColor = p.kind === 'hub' ? 'rgba(154,123,255,0.9)' : 'rgba(110,240,255,0.7)';
        ctx.fillStyle = p.kind === 'hub' ? `rgba(220,200,255,${alpha})` : `rgba(200,230,255,${alpha})`;
        ctx.beginPath();
        ctx.arc(pp.sx, pp.sy, size, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.shadowBlur = 0;

      for (let i = 0; i < streams.length; i++) {
        const s = streams[i];
        s.t += s.speed;
        if (s.t >= 1) {
          streams[i] = spawnStream(points);
          continue;
        }
        const tgt = project(s.target, cx, cy);
        const sx0 = cx + s.ox * w;
        const sy0 = cy + s.oy * h;
        const t = s.t;
        const cxp = (sx0 + tgt.sx) / 2 + (tgt.sx - sx0) * 0.15;
        const cyp = (sy0 + tgt.sy) / 2 + (tgt.sy - sy0) * 0.15;
        const bx = (1 - t) * (1 - t) * sx0 + 2 * (1 - t) * t * cxp + t * t * tgt.sx;
        const by = (1 - t) * (1 - t) * sy0 + 2 * (1 - t) * t * cyp + t * t * tgt.sy;
        const trail = 12;
        for (let k = 0; k < trail; k++) {
          const tt = Math.max(0, t - k * 0.012);
          const tx = (1 - tt) * (1 - tt) * sx0 + 2 * (1 - tt) * tt * cxp + tt * tt * tgt.sx;
          const ty = (1 - tt) * (1 - tt) * sy0 + 2 * (1 - tt) * tt * cyp + tt * tt * tgt.sy;
          const a = (1 - k / trail) * (0.08 + tt * 0.5);
          ctx.fillStyle = `hsla(${s.hue}, 90%, 70%, ${a})`;
          ctx.beginPath();
          ctx.arc(tx, ty, 1.6 - k * 0.1, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.shadowBlur = 10;
        ctx.shadowColor = `hsla(${s.hue}, 95%, 70%, 0.9)`;
        ctx.fillStyle = `hsla(${s.hue}, 95%, 80%, 0.95)`;
        ctx.beginPath();
        ctx.arc(bx, by, 1.8, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
      }

      rafRef.current = requestAnimationFrame(frame);
    }
    frame();

    return () => {
      cancelAnimationFrame(rafRef.current);
      window.removeEventListener('resize', resize);
      canvas.removeEventListener('mousemove', onMove);
    };
  }, []);

  return <canvas ref={canvasRef} style={{ width: '100%', height: '100%', display: 'block' }} />;
}

export default function LandingPage({ onLaunch, onAuth }) {
  return (
    <div style={{ position: 'relative', width: '100%', height: '100%', overflow: 'hidden', zIndex: 1 }}>
      <div className="topbar">
        <div className="brand">
          <div className="brand-mark" />
          <span>
            Manju <small className="mono">ONTOLOGY ENGINE</small>
          </span>
        </div>
        <div className="nav-links">
          <a className="active">Product</a>
          <a>Platform</a>
          <a>Research</a>
          <a>Docs</a>
          <a>Pricing</a>
        </div>
        <div className="topbar-actions">
          <button className="btn ghost" onClick={onAuth}>
            Sign in
          </button>
          <button className="btn primary" onClick={onLaunch}>
            Launch workspace →
          </button>
        </div>
      </div>

      <div style={{ position: 'absolute', inset: 0, zIndex: 0 }}>
        <ParticleSphere />
      </div>

      <div
        style={{
          position: 'absolute',
          inset: 0,
          pointerEvents: 'none',
          backgroundImage:
            'linear-gradient(rgba(140,170,255,.035) 1px, transparent 1px), linear-gradient(90deg, rgba(140,170,255,.035) 1px, transparent 1px)',
          backgroundSize: '64px 64px',
          maskImage: 'radial-gradient(ellipse at center, black 20%, transparent 75%)',
          WebkitMaskImage: 'radial-gradient(ellipse at center, black 20%, transparent 75%)',
        }}
      />

      <div
        style={{
          position: 'relative',
          zIndex: 2,
          height: '100%',
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          alignItems: 'center',
          padding: '80px 64px 40px',
        }}
      >
        <div style={{ maxWidth: 560 }}>
          <div className="chip" style={{ marginBottom: 24 }}>
            <span className="dot" />
            <span className="mono">v4.2 · DIGITAL TWIN RUNTIME</span>
          </div>
          <h1
            style={{
              fontSize: 'clamp(44px, 5.2vw, 76px)',
              lineHeight: 1.02,
              fontWeight: 500,
              letterSpacing: '-0.03em',
              margin: '0 0 20px',
            }}
          >
            The ontology layer
            <br />
            for the{' '}
            <em
              style={{
                fontStyle: 'normal',
                background: 'var(--accent-grad)',
                WebkitBackgroundClip: 'text',
                backgroundClip: 'text',
                color: 'transparent',
              }}
            >
              living enterprise.
            </em>
          </h1>
          <p
            style={{
              color: 'var(--text-dim)',
              fontSize: 17,
              lineHeight: 1.55,
              maxWidth: 520,
              margin: '0 0 32px',
            }}
          >
            Manju unifies your warehouses, lakehouses, streams and files into a single semantic model — a digital twin
            your agents can reason on. Drag data in. Wire intelligence across it. Ship decisions.
          </p>
          <div style={{ display: 'flex', gap: 12, marginBottom: 40 }}>
            <button className="btn primary" onClick={onAuth} style={{ height: 44, padding: '0 22px', fontSize: 14 }}>
              Create workspace
            </button>
            <button className="btn" onClick={onLaunch} style={{ height: 44, padding: '0 22px', fontSize: 14 }}>
              <span className="mono">▶</span> See it live
            </button>
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(3, 1fr)',
              gap: 14,
              padding: 16,
              borderRadius: 14,
              background: 'var(--surface)',
              border: '1px solid var(--stroke)',
              backdropFilter: 'blur(12px)',
            }}
          >
            {[
              { k: 'NODES', v: '18,402', s: '+214/s' },
              { k: 'LATENCY', v: '9.3ms', s: 'p99' },
              { k: 'AGENTS', v: '37', s: 'active' },
            ].map((m) => (
              <div key={m.k}>
                <div
                  className="mono"
                  style={{ fontSize: 10, color: 'var(--text-faint)', letterSpacing: '.14em' }}
                >
                  {m.k}
                </div>
                <div style={{ fontSize: 22, fontWeight: 500, marginTop: 4 }}>{m.v}</div>
                <div className="mono" style={{ fontSize: 11, color: 'var(--cyan)' }}>
                  {m.s}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div
          style={{
            position: 'relative',
            height: '100%',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <FloatingSchematic />
        </div>
      </div>

      <div
        className="mono"
        style={{
          position: 'absolute',
          bottom: 0,
          left: 0,
          right: 0,
          zIndex: 2,
          padding: '18px 64px',
          display: 'flex',
          justifyContent: 'space-between',
          borderTop: '1px solid var(--stroke)',
          background: 'linear-gradient(180deg, transparent, rgba(5,6,11,.7))',
        }}
      >
        <span style={{ color: 'var(--text-faint)', fontSize: 11, letterSpacing: '.14em' }}>
          TRUSTED BY ENGINEERS AT
        </span>
        <div style={{ display: 'flex', gap: 32, color: 'var(--text-dim)', fontSize: 12, letterSpacing: '.1em' }}>
          <span>◈ NORTHWIND</span>
          <span>✦ HELIOTROPE</span>
          <span>◉ VECTORWORKS</span>
          <span>▲ KAIROS</span>
          <span>◇ OBSIDIAN LABS</span>
        </div>
        <span style={{ color: 'var(--text-faint)', fontSize: 11, letterSpacing: '.14em' }}>
          SOC2 · ISO 27001 · HIPAA
        </span>
      </div>
    </div>
  );
}

function FloatingSchematic() {
  return (
    <div
      style={{
        position: 'relative',
        width: 420,
        height: 340,
        transform: 'perspective(1400px) rotateY(-14deg) rotateX(6deg)',
      }}
    >
      <div style={cardStyle(40, 16, 240, 120, 0.75)}>
        <CardHeader label="SOURCE · PARQUET" tint="#6ef0ff" />
        <MiniGraph color="#6ef0ff" />
      </div>
      <div style={cardStyle(0, 140, 220, 110, 0.85)}>
        <CardHeader label="SOURCE · SNOWFLAKE" tint="#9a7bff" />
        <MiniGraph color="#9a7bff" variant="bars" />
      </div>
      <div style={cardStyle(190, 210, 230, 120, 0.92)}>
        <CardHeader label="MODEL · WAREHOUSE_OPS" tint="#ff6ecb" />
        <div className="mono" style={{ fontSize: 10, color: 'var(--text-dim)', marginTop: 8, lineHeight: 1.6 }}>
          entities: 14
          <br />
          relations: 38
          <br />
          <span style={{ color: 'var(--mint)' }}>● coherent</span>
        </div>
      </div>
      <svg style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}>
        <defs>
          <linearGradient id="beam1" x1="0" x2="1">
            <stop offset="0" stopColor="#6ef0ff" stopOpacity="0" />
            <stop offset=".5" stopColor="#6ef0ff" stopOpacity=".8" />
            <stop offset="1" stopColor="#6ef0ff" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="beam2" x1="0" x2="1">
            <stop offset="0" stopColor="#9a7bff" stopOpacity="0" />
            <stop offset=".5" stopColor="#9a7bff" stopOpacity=".8" />
            <stop offset="1" stopColor="#9a7bff" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path d="M 160 80 C 230 120 240 180 260 230" stroke="url(#beam1)" strokeWidth="1.5" fill="none" />
        <path d="M 110 200 C 170 220 200 230 230 240" stroke="url(#beam2)" strokeWidth="1.5" fill="none" />
      </svg>
    </div>
  );
}

function cardStyle(x, y, w, h, opacity) {
  return {
    position: 'absolute',
    left: x,
    top: y,
    width: w,
    height: h,
    background: 'rgba(20,24,48,0.75)',
    backdropFilter: 'blur(14px)',
    border: '1px solid rgba(140,170,255,0.18)',
    borderRadius: 12,
    padding: 12,
    opacity,
    boxShadow: '0 30px 60px rgba(0,0,0,.5), 0 0 0 1px rgba(255,255,255,.03) inset',
  };
}

function CardHeader({ label, tint }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
      <div style={{ width: 6, height: 6, borderRadius: 2, background: tint, boxShadow: `0 0 8px ${tint}` }} />
      <span className="mono" style={{ fontSize: 10, letterSpacing: '.14em', color: 'var(--text-dim)' }}>
        {label}
      </span>
    </div>
  );
}

function MiniGraph({ color, variant = 'line' }) {
  if (variant === 'bars') {
    return (
      <div style={{ display: 'flex', alignItems: 'end', gap: 3, height: 64, marginTop: 10 }}>
        {Array.from({ length: 18 }).map((_, i) => (
          <div
            key={i}
            style={{
              flex: 1,
              height: `${20 + Math.abs(Math.sin(i * 0.8)) * 70}%`,
              background: `linear-gradient(180deg, ${color}, ${color}33)`,
              borderRadius: 2,
            }}
          />
        ))}
      </div>
    );
  }
  return (
    <svg viewBox="0 0 200 70" style={{ width: '100%', height: 70, marginTop: 10 }}>
      <path
        d="M 0 50 C 30 20 50 60 80 30 S 130 10 160 40 S 200 20 200 30"
        stroke={color}
        strokeWidth="1.8"
        fill="none"
      />
      <path
        d="M 0 50 C 30 20 50 60 80 30 S 130 10 160 40 S 200 20 200 30 L 200 70 L 0 70 Z"
        fill={color}
        opacity="0.15"
      />
    </svg>
  );
}
