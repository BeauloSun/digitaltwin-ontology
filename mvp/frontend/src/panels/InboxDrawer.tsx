import { useState } from 'react';
import { api } from '../api/client';
import { useAsync, useOpenResource } from '../hooks';
import { useManju } from '../state/store';

/* AI-generated Connection Candidates → user confirms → the connection is written
   to the graph and every view refreshes (backend validation scenario 3). */
export function InboxDrawer({ onClose }: { onClose: () => void }) {
  const { bumpRefresh, refreshTick } = useManju();
  const open = useOpenResource();
  const [busyId, setBusyId] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const { data } = useAsync(() => api.candidates('pending'), [refreshTick]);

  const act = async (id: string, action: 'confirm' | 'reject') => {
    setBusyId(id);
    try {
      if (action === 'confirm') await api.confirmCandidate(id);
      else await api.rejectCandidate(id);
      setNote(action === 'confirm' ? 'Connection written to the graph.' : 'Candidate dismissed.');
      bumpRefresh();
    } catch (e) {
      setNote('Failed: ' + String((e as Error).message));
    } finally {
      setBusyId(null);
    }
  };

  const items = data?.items || [];
  return (
    <div className="scrim" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="dhead">
          <div>
            <div className="dtitle">✦ Connection candidates</div>
            <div className="dsub">AI-proposed connections. Confirming writes the connection to the graph; nothing changes without your approval.</div>
          </div>
          <button className="rpclose" style={{ position: 'static', marginLeft: 'auto' }} onClick={onClose}>✕</button>
        </div>
        <div className="dbody">
          {note && <div style={{ fontSize: 12, color: 'var(--accent-ink)', fontWeight: 700, marginBottom: 10 }}>{note}</div>}
          {items.map((c) => (
            <div className="candcard" key={c.candidate_id}>
              <div className="cline">
                <span className="chip" onClick={() => open(c.source_ref)}>{c.source_ref.name}</span>
                <span className="rel">{c.connection_type.replace(/_/g, ' ')}</span>
                <span className="chip" onClick={() => open(c.target_ref)}>{c.target_ref.name}</span>
                <span className="conf">{Math.round(c.confidence * 100)}%</span>
              </div>
              <div className="rationale">{c.rationale}</div>
              <div className="cactions">
                <button className="cbtn yes" disabled={busyId === c.candidate_id} onClick={() => act(c.candidate_id, 'confirm')}>
                  ✓ Confirm connection
                </button>
                <button className="cbtn no" disabled={busyId === c.candidate_id} onClick={() => act(c.candidate_id, 'reject')}>
                  Reject
                </button>
              </div>
            </div>
          ))}
          {items.length === 0 && (
            <div className="candempty">
              <div style={{ fontSize: 26, opacity: 0.4, marginBottom: 8 }}>✓</div>
              No pending candidates — the inbox is clear.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
