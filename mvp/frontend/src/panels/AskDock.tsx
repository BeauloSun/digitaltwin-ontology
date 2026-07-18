import { useState } from 'react';
import { api } from '../api/client';
import { useOpenResource } from '../hooks';
import { useManju } from '../state/store';
import type { AskResponse } from '../api/types';

/* Ask the twin. Today the backend answers with mock lexical retrieval; the
   envelope (answer + citations + view_hint) is the real AI-loop contract, so
   swapping in the real engine changes nothing here. */
export function AskDock() {
  const projectScope = useManju((s) => s.projectScope);
  const open = useOpenResource();
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [resp, setResp] = useState<AskResponse | null>(null);
  const [show, setShow] = useState(false);

  const submit = async () => {
    const question = q.trim();
    if (!question || busy) return;
    setBusy(true);
    setShow(true);
    try {
      const r = await api.ask(question, projectScope);
      setResp(r);
    } catch (e) {
      setResp({ question, answer: 'Ask failed: ' + String((e as Error).message), citations: [], view_hint: null, engine: 'error' });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="askdock">
      {show && (
        <div className="askanswer">
          <button className="aclose" onClick={() => setShow(false)}>✕</button>
          <div className="alabel">
            ⌖ Cited answer · {resp?.engine || 'mock'}
            {busy && <span className="thinking"><i /><i /><i /></span>}
          </div>
          {!busy && resp && (
            <>
              <div className="atext">{resp.answer}</div>
              <div className="acites">
                {resp.citations.map((c) => (
                  <span key={c.resource_id} className="chip" onClick={() => open(c)}>
                    <span className={'typebadge ' + c.resource_type}>{c.resource_type}</span>
                    {c.name}
                  </span>
                ))}
              </div>
            </>
          )}
        </div>
      )}
      <div className="askbar">
        <span className="prompt">✦</span>
        <input
          placeholder={`Ask about the organization${projectScope !== 'all' ? ' (scoped to selected project)' : ''}… e.g. "what monitors kiln line 2"`}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') submit(); }}
        />
        <button className="send" disabled={busy || !q.trim()} onClick={submit}>Ask</button>
      </div>
    </div>
  );
}
