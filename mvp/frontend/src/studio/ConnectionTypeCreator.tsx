import { useState } from 'react';
import { ApiError, v1 } from '../api/v1/client';
import { invalidateStore } from '../api/v1/graphStore';
import { useAsync } from '../hooks';
import { useManju } from '../state/store';

/* Create a governed ConnectionType: the platform controls the endpoint
   signature — a new type only selects one structure_key from the catalog
   (backend_api.md §5, Connection identity). */
export function ConnectionTypeCreator({ onClose, onCreated }: {
  onClose: () => void;
  onCreated?: (typeId: string) => void;
}) {
  const bumpRefresh = useManju((s) => s.bumpRefresh);
  const { data: structures } = useAsync(() => v1.connectionTypeStructures(), []);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [structureKey, setStructureKey] = useState('directed_entity_to_entity');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    const trimmed = name.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    const resourceId = 'ct-' + trimmed.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
    try {
      const created = await v1.createConnectionType({
        resource_id: resourceId,
        name: trimmed,
        description: description.trim() || `Business connection: ${trimmed}.`,
        structure_key: structureKey
      });
      invalidateStore();
      bumpRefresh();
      onCreated?.(created.definition.resource.resource_id);
      onClose();
    } catch (e) {
      setError(e instanceof ApiError && e.code === 'resource_already_exists'
        ? 'A connection type with that id already exists — pick another name.'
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
            <div className="mtitle">New connection type</div>
            <div className="msub">Names a business relationship. The endpoint signature is one platform-governed structure — types cannot invent arbitrary shapes.</div>
          </div>
          <button className="rpclose" style={{ position: 'static' }} onClick={onClose}>✕</button>
        </div>
        <div className="mbody">
          <div className="fieldrow">
            <div className="field">
              <label>Name</label>
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. maintains" autoFocus />
            </div>
          </div>
          <div className="field">
            <label>Description (optional)</label>
            <input type="text" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What does this relationship mean?" />
          </div>
          <div className="field">
            <label>Structure (platform-governed endpoint signature)</label>
            <select value={structureKey} onChange={(e) => setStructureKey(e.target.value)}>
              {(structures?.items || []).map((s) => (
                <option key={s.structure_key} value={s.structure_key}>
                  {s.structure_key.replace(/_/g, ' ')}{s.directionality === 'symmetric' ? ' · symmetric' : ''}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="mfoot">
          {error && <span style={{ color: 'var(--danger)', fontSize: 12.5, fontWeight: 600 }}>{error}</span>}
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 10 }}>
            <button className="tbtn" onClick={onClose}>Cancel</button>
            <button className="tbtn primary" disabled={busy || !name.trim()} onClick={create}>
              {busy ? 'Creating…' : 'Create type'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
