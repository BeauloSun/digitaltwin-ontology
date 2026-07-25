import { useState } from 'react';
import { ApiError, v1 } from '../api/v1/client';
import { useManju } from '../state/store';
import type { EntityDetail } from '../api/types';
import type { PropertyScalar } from '../api/v1/types';

/* Optimistic-concurrency property editing: the PATCH carries the entity's
   expected_source_version; a concurrent change returns 409 version_conflict,
   which the editor surfaces honestly and reloads instead of overwriting. */
export function PropertyEditor({ entity, onDone }: { entity: EntityDetail; onDone: () => void }) {
  const bumpRefresh = useManju((s) => s.bumpRefresh);
  const initial: Record<string, string> = {};
  for (const p of entity.property_schema) {
    const current = entity.properties.find((x) => x.key === p.key);
    initial[p.key] = current == null ? '' : String(current.value);
  }
  const [values, setValues] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);

  const save = async () => {
    if (busy) return;
    setBusy(true);
    setError(null);
    const set_values: Record<string, PropertyScalar> = {};
    const unset_property_keys: string[] = [];
    for (const p of entity.property_schema) {
      const raw = values[p.key] ?? '';
      const before = initial[p.key] ?? '';
      if (raw === before) continue;
      if (raw === '') {
        unset_property_keys.push(p.key);
      } else if (p.kind === 'integer' || p.kind === 'decimal') {
        const n = Number(raw);
        if (!Number.isFinite(n)) {
          setError(`"${p.label}" must be a number.`);
          setBusy(false);
          return;
        }
        set_values[p.key] = p.kind === 'integer' ? Math.trunc(n) : n;
      } else if (p.kind === 'boolean') {
        set_values[p.key] = /^(true|yes|1)$/i.test(raw);
      } else {
        set_values[p.key] = raw;
      }
    }
    if (!Object.keys(set_values).length && !unset_property_keys.length) {
      onDone();
      return;
    }
    try {
      await v1.updateEntityProperties(entity.resource_id, {
        expected_source_version: entity.source_version,
        ...(Object.keys(set_values).length ? { set_values } : {}),
        ...(unset_property_keys.length ? { unset_property_keys } : {})
      });
      bumpRefresh();
      onDone();
    } catch (e) {
      if (e instanceof ApiError && e.code === 'version_conflict') {
        setConflict(true);
        setError('Someone changed this entity since it loaded (version conflict). Reload to edit the fresh values — nothing was overwritten.');
      } else {
        setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String((e as Error).message));
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="propedit">
      {entity.property_schema.map((p) => (
        <div className="proprow" key={p.key}>
          <div className="pk">{p.label}{p.required && ' *'}</div>
          <input
            className="pvedit"
            value={values[p.key] ?? ''}
            placeholder={p.kind}
            onChange={(e) => setValues({ ...values, [p.key]: e.target.value })}
          />
        </div>
      ))}
      {error && <div className={'conflictnote' + (conflict ? ' hot' : '')}>{error}</div>}
      <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
        {conflict ? (
          <button className="tbtn primary" onClick={() => { bumpRefresh(); onDone(); }}>Reload fresh values</button>
        ) : (
          <button className="tbtn primary" disabled={busy} onClick={save}>
            {busy ? 'Saving…' : `Save (v${entity.source_version})`}
          </button>
        )}
        <button className="tbtn" onClick={onDone}>Cancel</button>
      </div>
    </div>
  );
}
