import { useEffect, useState } from 'react';
import LandingPage from './pages/Landing.jsx';
import AuthPage from './pages/Auth.jsx';
import Workspace from './pages/Workspace.jsx';

const TWEAK_DEFAULTS = { theme: 'dark' };

export default function App() {
  const [route, setRoute] = useState(() => localStorage.getItem('manju.route') || 'landing');
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('manju.user') || 'null');
    } catch {
      return null;
    }
  });
  const [authMode, setAuthMode] = useState('login');
  const [theme, setTheme] = useState(TWEAK_DEFAULTS.theme);
  const [tweaksOpen, setTweaksOpen] = useState(false);

  useEffect(() => {
    localStorage.setItem('manju.route', route);
  }, [route]);

  useEffect(() => {
    if (user) localStorage.setItem('manju.user', JSON.stringify(user));
    else localStorage.removeItem('manju.user');
  }, [user]);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  useEffect(() => {
    const onMsg = (e) => {
      if (!e.data || typeof e.data !== 'object') return;
      if (e.data.type === '__activate_edit_mode') setTweaksOpen(true);
      if (e.data.type === '__deactivate_edit_mode') setTweaksOpen(false);
    };
    window.addEventListener('message', onMsg);
    window.parent.postMessage({ type: '__edit_mode_available' }, '*');
    return () => window.removeEventListener('message', onMsg);
  }, []);

  const setThemeTracked = (t) => {
    setTheme(t);
    window.parent.postMessage({ type: '__edit_mode_set_keys', edits: { theme: t } }, '*');
  };

  const goAuth = (m = 'login') => {
    setAuthMode(m);
    setRoute('auth');
  };
  const goLanding = () => setRoute('landing');
  const goWorkspace = () => setRoute('workspace');
  const onAuthed = (u) => {
    setUser(u);
    setRoute('workspace');
  };
  const logout = () => {
    setUser(null);
    setRoute('landing');
  };

  return (
    <>
      {route === 'landing' && (
        <LandingPage onLaunch={user ? goWorkspace : () => goAuth('register')} onAuth={() => goAuth('login')} />
      )}
      {route === 'auth' && <AuthPage mode={authMode} onBack={goLanding} onAuthed={onAuthed} />}
      {route === 'workspace' && (
        <Workspace user={user || { name: 'Guest', email: 'guest@manju.ai', org: 'Manju Lab' }} onLogout={logout} />
      )}

      {tweaksOpen && (
        <div className="tweaks-panel open">
          <h4>Tweaks</h4>
          <div className="tweak-row">
            <span>Dark mode</span>
            <div
              className={'switch ' + (theme === 'dark' ? 'on' : '')}
              onClick={() => setThemeTracked(theme === 'dark' ? 'light' : 'dark')}
            />
          </div>
          <div style={{ height: 8 }} />
          <div className="tweak-row">
            <span style={{ fontSize: 12, color: 'var(--text-dim)' }}>Route</span>
            <div style={{ display: 'flex', gap: 4 }}>
              {['landing', 'auth', 'workspace'].map((r) => (
                <button
                  key={r}
                  className="btn sm"
                  onClick={() => setRoute(r)}
                  style={{
                    background: route === r ? 'var(--surface-2)' : 'transparent',
                    fontSize: 10,
                    padding: '0 6px',
                    height: 22,
                  }}
                >
                  {r}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
