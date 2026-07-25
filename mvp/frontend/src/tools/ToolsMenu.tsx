/* Topbar tools dropdown.

   The menu is a registry, not a hardcoded list: a new workspace tool is one
   entry in TOOL_PANELS plus its <Route> in App.tsx, and it appears in the
   dropdown with its section header. Panels are real routed pages rather than
   modals, so they are deep-linkable, back-button-able, and free to be as tall
   as their content needs. */

import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { AI_USAGE_ROUTE } from './AiUsagePage';

export interface ToolPanel {
  id: string;
  icon: string;
  label: string;
  /* One line in the dropdown. */
  hint: string;
  /* Grouping header in the dropdown. */
  section: string;
  route: string;
}

export const TOOL_PANELS: ToolPanel[] = [
  {
    id: 'ai-usage',
    icon: '📊',
    label: 'AI usage',
    hint: 'Requests, inference time and spend per use case and model',
    section: 'Observability',
    route: AI_USAGE_ROUTE
  }
];

export function ToolsMenu() {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { pathname } = useLocation();

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDoc);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDoc);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const sections = [...new Set(TOOL_PANELS.map((p) => p.section))];
  const active = TOOL_PANELS.some((p) => pathname.startsWith(p.route));

  return (
    <div className="toolsmenu" ref={box}>
      <button
        className={'tbtn' + (open || active ? ' on' : '')}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        title="Workspace tools"
      >
        ⚙ Tools <span className={'caret' + (open ? ' up' : '')}>▾</span>
      </button>
      {open && (
        <div className="toolsdrop" role="menu">
          {sections.map((section) => (
            <div key={section}>
              <div className="tdsection">{section}</div>
              {TOOL_PANELS.filter((p) => p.section === section).map((panel) => (
                <button
                  key={panel.id}
                  className={'tdrow' + (pathname.startsWith(panel.route) ? ' on' : '')}
                  role="menuitem"
                  onClick={() => { navigate(panel.route); setOpen(false); }}
                >
                  <span className="tdicon">{panel.icon}</span>
                  <span style={{ minWidth: 0 }}>
                    <span className="tdlabel">{panel.label}</span>
                    <span className="tdhint">{panel.hint}</span>
                  </span>
                </button>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
