/* Topbar tools dropdown.

   The menu is a registry, not a hardcoded list: adding a workspace tool means
   appending one entry to TOOL_PANELS with a `render`, and it appears in the
   dropdown and opens in the shared modal shell. Sections keep the list
   scannable once there are more than a handful. */

import { useEffect, useRef, useState, type ReactNode } from 'react';
import { AiUsageDashboard } from './AiUsageDashboard';

export interface ToolPanel {
  id: string;
  icon: string;
  label: string;
  /* One line in the dropdown; also the modal subtitle. */
  hint: string;
  /* Grouping header in the dropdown. */
  section: string;
  /* Widen the modal for table-heavy panels. */
  wide?: boolean;
  render: () => ReactNode;
}

export const TOOL_PANELS: ToolPanel[] = [
  {
    id: 'ai-usage',
    icon: '📊',
    label: 'AI usage',
    hint: 'Requests, inference time and spend per use case and model',
    section: 'Observability',
    wide: true,
    render: () => <AiUsageDashboard />
  }
];

function ToolModal({ panel, onClose }: { panel: ToolPanel; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={'modal' + (panel.wide ? ' wide' : '')}>
        <div className="mhead">
          <span style={{ fontSize: 20 }}>{panel.icon}</span>
          <div>
            <div className="mtitle">{panel.label}</div>
            <div className="msub">{panel.hint}</div>
          </div>
          <button className="tbtn icon" style={{ marginLeft: 'auto' }} onClick={onClose} title="Close (Esc)">✕</button>
        </div>
        <div className="mbody">{panel.render()}</div>
      </div>
    </div>
  );
}

export function ToolsMenu() {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState<ToolPanel | null>(null);
  const box = useRef<HTMLDivElement>(null);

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

  return (
    <>
      <div className="toolsmenu" ref={box}>
        <button
          className={'tbtn' + (open ? ' on' : '')}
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
                    className="tdrow"
                    role="menuitem"
                    onClick={() => { setActive(panel); setOpen(false); }}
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
      {active && <ToolModal panel={active} onClose={() => setActive(null)} />}
    </>
  );
}
