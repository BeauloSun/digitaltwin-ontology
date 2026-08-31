import { useEffect, useState } from 'react';
import { ORG } from '../config';

/* Boot animation shown on every fresh load / refresh:
   glowing ring → the ring docks left as "Manju" letters materialize from the M →
   satellite nodes orbit in → subtitle rises with a gradient shimmer → fade to app.
   Pure CSS/SVG keyframes (compositor-driven, 60fps); click anywhere to skip. */

const LETTERS = ['M', 'a', 'n', 'j', 'u'];

/* ?intro=hold keeps the animation on screen (design review / demo); click still skips */
const HOLD = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('intro') === 'hold';

export function StartupOverlay() {
  const [phase, setPhase] = useState<'play' | 'fade' | 'gone'>('play');

  useEffect(() => {
    if (phase !== 'play' || HOLD) return;
    const t = setTimeout(() => setPhase('fade'), 5100);
    return () => clearTimeout(t);
  }, [phase]);

  useEffect(() => {
    if (phase !== 'fade') return;
    const t = setTimeout(() => setPhase('gone'), 750);
    return () => clearTimeout(t);
  }, [phase]);

  if (phase === 'gone') return null;

  return (
    <div className={'startup' + (phase === 'fade' ? ' fade' : '')} onClick={() => setPhase('fade')} role="presentation">
      <div className="startup-stage">
        <div className="startup-row">
          <svg className="startup-ring" viewBox="0 0 120 120" width="86" height="86" aria-hidden>
            <circle className="ring-core" cx="60" cy="60" r="34" fill="none" stroke="#ffffff" strokeWidth="9" />
            <circle className="ring-halo" cx="60" cy="60" r="34" fill="none" stroke="#22b8d4" strokeWidth="2" />
            <g className="ring-sats">
              <line x1="60" y1="60" x2="60" y2="12" stroke="#22b8d4" strokeWidth="2" pathLength="1" />
              <line x1="60" y1="60" x2="102" y2="84" stroke="#7c3aed" strokeWidth="2" pathLength="1" />
              <line x1="60" y1="60" x2="20" y2="88" stroke="#d97706" strokeWidth="2" pathLength="1" />
              <circle className="sat s1" cx="60" cy="12" r="6" fill="#22b8d4" />
              <circle className="sat s2" cx="102" cy="84" r="6" fill="#7c3aed" />
              <circle className="sat s3" cx="20" cy="88" r="6" fill="#d97706" />
            </g>
          </svg>
          <div className="startup-word" aria-label="Manju">
            {LETTERS.map((ch, i) => (
              <span key={i} className="startup-letter" style={{ animationDelay: `${1.95 + i * 0.09}s` }}>{ch}</span>
            ))}
          </div>
        </div>
        <div className="startup-sub">
          Welcome to <span className="startup-org">{ORG.name}</span>'s management portal
        </div>
        <div className="startup-skip">click to skip</div>
      </div>
    </div>
  );
}
