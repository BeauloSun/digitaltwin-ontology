import { useState } from 'react';

function Spinner() {
  return (
    <span
      style={{
        width: 14,
        height: 14,
        borderRadius: '50%',
        border: '2px solid rgba(5,6,11,.3)',
        borderTopColor: '#05060b',
        display: 'inline-block',
        animation: 'spin 0.7s linear infinite',
      }}
    />
  );
}

function AuthOrbs() {
  return (
    <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
      <style>{`
        @keyframes orbit { from { transform: rotate(0deg) translateX(180px) rotate(0deg); } to { transform: rotate(360deg) translateX(180px) rotate(-360deg); } }
        @keyframes orbit2 { from { transform: rotate(0deg) translateX(260px) rotate(0deg); } to { transform: rotate(-360deg) translateX(260px) rotate(360deg); } }
      `}</style>
      {[0, 1, 2, 3, 4, 5, 6].map((i) => (
        <div
          key={i}
          style={{
            position: 'absolute',
            left: '50%',
            top: '50%',
            width: 8 + (i % 3) * 4,
            height: 8 + (i % 3) * 4,
            borderRadius: '50%',
            background: i % 2 ? '#9a7bff' : '#6ef0ff',
            boxShadow: `0 0 20px ${i % 2 ? '#9a7bff' : '#6ef0ff'}`,
            animation: `${i % 2 ? 'orbit2' : 'orbit'} ${16 + i * 3}s linear infinite`,
            animationDelay: `-${i * 2}s`,
          }}
        />
      ))}
    </div>
  );
}

function Field({ label, value, onChange, err, type = 'text', placeholder }) {
  const [focused, setFocused] = useState(false);
  return (
    <div style={{ marginBottom: 18 }}>
      <label
        className="mono"
        style={{
          fontSize: 10,
          letterSpacing: '.14em',
          color: err ? '#ff6ecb' : focused ? 'var(--cyan)' : 'var(--text-faint)',
          display: 'block',
          marginBottom: 6,
        }}
      >
        {label.toUpperCase()}
        {err ? ` · ${err.toUpperCase()}` : ''}
      </label>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        placeholder={placeholder}
        style={{
          width: '100%',
          height: 44,
          padding: '0 14px',
          background: 'var(--surface)',
          border: `1px solid ${err ? '#ff6ecb66' : focused ? 'rgba(110,240,255,.5)' : 'var(--stroke-2)'}`,
          borderRadius: 10,
          color: 'var(--text)',
          font: "400 14px 'Space Grotesk', sans-serif",
          outline: 'none',
          boxShadow: focused ? '0 0 0 3px rgba(110,240,255,.1)' : 'none',
          transition: 'all .18s',
        }}
      />
    </div>
  );
}

export default function AuthPage({ mode: initialMode = 'login', onBack, onAuthed }) {
  const [mode, setMode] = useState(initialMode);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [org, setOrg] = useState('');
  const [err, setErr] = useState({});
  const [submitting, setSubmitting] = useState(false);

  const validate = () => {
    const e = {};
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) e.email = 'Enter a valid email';
    if (password.length < 6) e.password = 'Min 6 characters';
    if (mode === 'register') {
      if (name.trim().length < 2) e.name = 'Required';
      if (org.trim().length < 2) e.org = 'Required';
    }
    setErr(e);
    return Object.keys(e).length === 0;
  };

  const submit = (ev) => {
    ev.preventDefault();
    if (!validate()) return;
    setSubmitting(true);
    setTimeout(() => {
      setSubmitting(false);
      onAuthed({ email, name: name || email.split('@')[0], org: org || 'Manju Lab' });
    }, 900);
  };

  return (
    <div
      style={{
        position: 'relative',
        width: '100%',
        height: '100%',
        zIndex: 1,
        display: 'grid',
        gridTemplateColumns: '1.1fr 0.9fr',
      }}
    >
      <div className="topbar">
        <div className="brand" style={{ cursor: 'pointer' }} onClick={onBack}>
          <div className="brand-mark" />
          <span>Manju</span>
        </div>
        <div />
        <div className="topbar-actions">
          <span style={{ color: 'var(--text-dim)', fontSize: 13 }}>
            {mode === 'login' ? "Don't have an account?" : 'Already have one?'}
          </span>
          <button className="btn" onClick={() => setMode(mode === 'login' ? 'register' : 'login')}>
            {mode === 'login' ? 'Create account' : 'Sign in'}
          </button>
        </div>
      </div>

      <div style={{ position: 'relative', overflow: 'hidden', borderRight: '1px solid var(--stroke)' }}>
        <div
          style={{
            position: 'absolute',
            inset: 0,
            backgroundImage:
              'linear-gradient(rgba(140,170,255,.05) 1px, transparent 1px), linear-gradient(90deg, rgba(140,170,255,.05) 1px, transparent 1px)',
            backgroundSize: '48px 48px',
            maskImage: 'radial-gradient(ellipse at 30% 40%, black 0%, transparent 75%)',
            WebkitMaskImage: 'radial-gradient(ellipse at 30% 40%, black 0%, transparent 75%)',
          }}
        />
        <div
          style={{
            position: 'absolute',
            left: '50%',
            top: '50%',
            transform: 'translate(-50%,-50%)',
            width: 420,
            height: 420,
            borderRadius: '50%',
            background: 'conic-gradient(from 120deg, #6ef0ff, #9a7bff, #ff6ecb, #6ef0ff)',
            filter: 'blur(60px)',
            opacity: 0.35,
          }}
        />
        <AuthOrbs />
        <div style={{ position: 'absolute', left: 80, bottom: 80, maxWidth: 440, zIndex: 2 }}>
          <div
            className="mono"
            style={{ fontSize: 11, letterSpacing: '.2em', color: 'var(--text-dim)', marginBottom: 14 }}
          >
            ─── MANJU / ONTOLOGY ENGINE
          </div>
          <h2
            style={{
              fontSize: 34,
              fontWeight: 400,
              lineHeight: 1.15,
              margin: '0 0 16px',
              letterSpacing: '-0.02em',
            }}
          >
            Step into a workspace where
            <br />
            <span
              style={{
                background: 'var(--accent-grad)',
                WebkitBackgroundClip: 'text',
                backgroundClip: 'text',
                color: 'transparent',
              }}
            >
              data behaves like a living system.
            </span>
          </h2>
          <p style={{ color: 'var(--text-dim)', fontSize: 14, lineHeight: 1.55 }}>
            Wire sources, shape ontologies, let agents reason. Every change propagates through the twin in real time.
          </p>
        </div>
      </div>

      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 64 }}>
        <form onSubmit={submit} style={{ width: '100%', maxWidth: 380 }}>
          <div className="mono" style={{ fontSize: 11, letterSpacing: '.2em', color: 'var(--text-faint)' }}>
            {mode === 'login' ? '01 / AUTHENTICATE' : '01 / PROVISION WORKSPACE'}
          </div>
          <h1 style={{ fontSize: 32, fontWeight: 500, margin: '10px 0 8px', letterSpacing: '-0.02em' }}>
            {mode === 'login' ? 'Welcome back.' : 'Create your workspace.'}
          </h1>
          <p style={{ color: 'var(--text-dim)', margin: '0 0 32px', fontSize: 14 }}>
            {mode === 'login' ? 'Continue shaping your ontology.' : 'Spin up a clean environment in seconds.'}
          </p>

          {mode === 'register' && (
            <>
              <Field label="Full name" value={name} onChange={setName} err={err.name} placeholder="Ada Lovelace" />
              <Field
                label="Organization"
                value={org}
                onChange={setOrg}
                err={err.org}
                placeholder="Analytical Engines Inc."
              />
            </>
          )}
          <Field
            label="Work email"
            value={email}
            onChange={setEmail}
            err={err.email}
            type="email"
            placeholder="you@company.com"
          />
          <Field
            label="Password"
            value={password}
            onChange={setPassword}
            err={err.password}
            type="password"
            placeholder="••••••••"
          />

          {mode === 'login' && (
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                marginBottom: 20,
              }}
            >
              <label
                style={{ display: 'flex', gap: 8, alignItems: 'center', color: 'var(--text-dim)', fontSize: 13 }}
              >
                <input type="checkbox" defaultChecked style={{ accentColor: '#9a7bff' }} />
                Stay signed in
              </label>
              <a style={{ color: 'var(--cyan)', fontSize: 13, cursor: 'pointer' }}>Forgot password?</a>
            </div>
          )}

          <button
            type="submit"
            className="btn primary"
            disabled={submitting}
            style={{ width: '100%', height: 46, fontSize: 14, justifyContent: 'center' }}
          >
            {submitting ? (
              <>
                <Spinner /> <span className="mono">AUTHENTICATING…</span>
              </>
            ) : (
              <>{mode === 'login' ? 'Sign in' : 'Create account'} →</>
            )}
          </button>

          <div style={{ display: 'flex', alignItems: 'center', gap: 12, margin: '24px 0' }}>
            <div style={{ flex: 1, height: 1, background: 'var(--stroke)' }} />
            <span
              className="mono"
              style={{ fontSize: 10, color: 'var(--text-faint)', letterSpacing: '.14em' }}
            >
              OR CONTINUE WITH
            </span>
            <div style={{ flex: 1, height: 1, background: 'var(--stroke)' }} />
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <button type="button" className="btn" style={{ justifyContent: 'center' }}>
              Google
            </button>
            <button type="button" className="btn" style={{ justifyContent: 'center' }}>
              GitHub
            </button>
            <button type="button" className="btn" style={{ justifyContent: 'center' }}>
              SSO
            </button>
          </div>

          <p
            className="mono"
            style={{
              marginTop: 32,
              fontSize: 11,
              color: 'var(--text-faint)',
              textAlign: 'center',
              letterSpacing: '.06em',
            }}
          >
            By continuing you agree to Manju's Terms & Privacy.
          </p>
        </form>
      </div>
    </div>
  );
}
