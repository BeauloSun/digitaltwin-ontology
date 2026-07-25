import { useMemo, useState } from 'react';
import { api } from '../api/client';
import { ApiError, v1 } from '../api/v1/client';
import {
  ConnectionTypeInfo, invalidateStore, rememberConnectionWrite, storeSnapshot
} from '../api/v1/graphStore';
import { useAsync, useDebounced } from '../hooks';
import { useManju } from '../state/store';
import { ConnectionTypeCreator } from './ConnectionTypeCreator';
import type { SearchHit } from '../api/types';

/* Inline connection composer for the entity panel: pick a peer through the
   real Resource Finder, pick a governed ConnectionType that structurally fits
   the two endpoints, and write the authoritative Connection. The write is
   optimistic — the graph projection catches up asynchronously. */
export function ConnectComposer({ entityId, onDone }: { entityId: string; onDone: () => void }) {
  const bumpRefresh = useManju((s) => s.bumpRefresh);
  const [peerQuery, setPeerQuery] = useState('');
  const [peer, setPeer] = useState<SearchHit | null>(null);
  const [typeId, setTypeId] = useState('');
  const [flip, setFlip] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showTypeCreator, setShowTypeCreator] = useState(false);
  const dq = useDebounced(peerQuery, 220);

  const { data: peers } = useAsync(
    async () => (dq.trim().length >= 2 && !peer ? api.search(dq, ['entity', 'project'], 6) : { items: [] }),
    [dq, peer]
  );

  /* Structurally valid, customer-selectable types for (entity, peer). */
  const candidateTypes = useMemo<{ info: ConnectionTypeInfo; flipped: boolean }[]>(() => {
    const data = storeSnapshot;
    if (!data || !peer) return [];
    const peerType = peer.resource_type === 'project' ? 'project' : 'entity';
    const out: { info: ConnectionTypeInfo; flipped: boolean }[] = [];
    for (const info of data.connectionTypes.values()) {
      if (!info.selectable) continue;
      if (info.allowed_source_types.includes('entity') && info.allowed_target_types.includes(peerType)) {
        out.push({ info, flipped: false });
      } else if (info.directionality === 'directed'
        && info.allowed_source_types.includes(peerType) && info.allowed_target_types.includes('entity')) {
        out.push({ info, flipped: true });
      }
    }
    return out.sort((a, b) => a.info.name.localeCompare(b.info.name));
  }, [peer, showTypeCreator]);

  const chosen = candidateTypes.find((c) => c.info.resource_id === typeId) ?? candidateTypes[0];

  const canFlip = !!chosen && chosen.info.directionality === 'directed'
    && peer?.resource_type === 'entity';

  const submit = async () => {
    if (!peer || !chosen || busy) return;
    setBusy(true);
    setError(null);
    /* chosen.flipped = the structure requires peer→entity; the user toggle
       only applies where both orders are structurally valid (entity↔entity) */
    const flipped = canFlip ? chosen.flipped !== flip : chosen.flipped;
    const key = flipped
      ? { source_resource_id: peer.resource_id, connection_type_resource_id: chosen.info.resource_id, target_resource_id: entityId }
      : { source_resource_id: entityId, connection_type_resource_id: chosen.info.resource_id, target_resource_id: peer.resource_id };
    try {
      const res = await v1.createConnection(key);
      rememberConnectionWrite(
        { source: key.source_resource_id, typeId: key.connection_type_resource_id, target: key.target_resource_id },
        true
      );
      invalidateStore();
      bumpRefresh();
      if (res.status === 'already_exists') setError('That connection already exists.');
      else onDone();
    } catch (e) {
      setError(e instanceof ApiError ? `${e.code}: ${e.message}` : String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="composer">
      {!peer ? (
        <div className="field">
          <label>Connect to…</label>
          <input
            type="search" autoFocus value={peerQuery}
            placeholder="Search entities and projects…"
            onChange={(e) => setPeerQuery(e.target.value)}
          />
          {(peers?.items || []).filter((h) => h.resource_id !== entityId).map((h) => (
            <div key={h.resource_id} className="gsrow" onClick={() => setPeer(h)}>
              <span className={'typebadge ' + h.resource_type}>{h.resource_type}</span>
              <div style={{ minWidth: 0 }}>
                <div className="nm">{h.name}</div>
                <div className="sn">{h.snippet}</div>
              </div>
            </div>
          ))}
        </div>
      ) : (
        <>
          <div className="chiprow" style={{ alignItems: 'center' }}>
            <span className="chip static">{flip && canFlip ? peer.name : 'this'}</span>
            <select
              value={chosen?.info.resource_id || ''}
              onChange={(e) => {
                if (e.target.value === '__new__') setShowTypeCreator(true);
                else setTypeId(e.target.value);
              }}
              style={{ maxWidth: 180 }}
            >
              {candidateTypes.map((c) => (
                <option key={c.info.resource_id} value={c.info.resource_id}>
                  {c.info.name}{c.info.directionality === 'symmetric' ? ' ⇌' : ''}
                </option>
              ))}
              <option value="__new__">＋ new type…</option>
            </select>
            <span className="chip static">{flip && canFlip ? 'this' : peer.name}</span>
            {canFlip && (
              <button className="tbtn icon" title="Flip direction" onClick={() => setFlip(!flip)}>⇄</button>
            )}
            <button className="tbtn icon" title="Pick another peer" onClick={() => { setPeer(null); setPeerQuery(''); }}>↩</button>
          </div>
          {!candidateTypes.length && (
            <div className="dim-note">No selectable connection type fits these endpoints — create one.</div>
          )}
          <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
            <button className="tbtn primary" disabled={busy || !chosen} onClick={submit}>
              {busy ? 'Writing…' : 'Connect'}
            </button>
            <button className="tbtn" onClick={onDone}>Cancel</button>
          </div>
        </>
      )}
      {error && <div style={{ color: 'var(--danger)', fontSize: 12, fontWeight: 600, marginTop: 6 }}>{error}</div>}
      {showTypeCreator && (
        <ConnectionTypeCreator
          onClose={() => setShowTypeCreator(false)}
          onCreated={(id) => setTypeId(id)}
        />
      )}
    </div>
  );
}
