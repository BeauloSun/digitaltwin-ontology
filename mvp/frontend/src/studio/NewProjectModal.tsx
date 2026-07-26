import { useState } from 'react';
import { ApiError, v1 } from '../api/v1/client';
import { invalidateStore } from '../api/v1/graphStore';
import { api } from '../api/client';
import { useAsync } from '../hooks';
import { useManju } from '../state/store';

/* Create a Project (optionally nested under another Project via the system
   hierarchy connection the backend manages). Membership afterwards is just
   Connections — use "Connect" on any entity panel. */
export function NewProjectModal({ onClose }: { onClose: () => void }) {
  const bumpRefresh = useManju((s) => s.bumpRefresh);
  const { data: projects } = useAsync(() => api.projects(), []);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [parent, setParent] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    const trimmed = name.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    const resourceId = 'proj-' + trimmed.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    try {
      await v1.createProject({
        resource_id: resourceId,
        name: trimmed,
        description: description.trim() || `Project: ${trimmed}.`,
        ...(parent ? { parent_project_resource_id: parent } : {})
      });
      invalidateStore();
      bumpRefresh();
      onClose();
    } catch (e) {
      setError(e instanceof ApiError && e.code === 'resource_already_exists'
        ? 'A project with that id already exists — pick another name.'
        : String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="scrim" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 520 }} onClick={(e) => e.stopPropagation()}>
        <div className="mhead">
          <div>
            <div className="mtitle">New project</div>
            <div className="msub">A Project is a business context. Entities join it through ordinary Connections — connect them from any entity panel.</div>
          </div>
          <button className="rpclose" style={{ position: 'static' }} onClick={onClose}>✕</button>
        </div>
        <div className="mbody">
          <div className="field">
            <label>Name</label>
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Kiln 2 Rebuild" autoFocus />
          </div>
          <div className="field">
            <label>Description (optional)</label>
            <input type="text" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What is this project about?" />
          </div>
          <div className="field">
            <label>Parent project (optional)</label>
            <select value={parent} onChange={(e) => setParent(e.target.value)}>
              <option value="">— top level —</option>
              {(projects?.items || []).map((p) => (
                <option key={p.resource_id} value={p.resource_id}>{p.name}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="mfoot">
          {error && <span style={{ color: 'var(--danger)', fontSize: 12.5, fontWeight: 600 }}>{error}</span>}
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 10 }}>
            <button className="tbtn" onClick={onClose}>Cancel</button>
            <button className="tbtn primary" disabled={busy || !name.trim()} onClick={create}>
              {busy ? 'Creating…' : 'Create project'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
