import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useManju } from './state/store';
import type { ResourceRef } from './api/types';

/* Small data-fetching hook: refetches when deps change; keeps last data during reloads. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const seq = useRef(0);
  useEffect(() => {
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    fn().then(
      (d) => { if (seq.current === id) { setData(d); setLoading(false); } },
      (e) => { if (seq.current === id) { setError(String(e?.message || e)); setLoading(false); } }
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, loading, error };
}

export function useDebounced<T>(value: T, ms = 250): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/* Open any resource consistently:
   - always select it (opens the right panel)
   - in the explorer, also navigate to topic/project pages for deep browsing */
export function useOpenResource() {
  const select = useManju((s) => s.select);
  const navigate = useNavigate();
  const location = useLocation();
  return (ref: Pick<ResourceRef, 'resource_id' | 'resource_type'>) => {
    select(ref.resource_id);
    if (location.pathname.startsWith('/explorer')) {
      if (ref.resource_type === 'topic') navigate(`/explorer/topic/${ref.resource_id}`);
      if (ref.resource_type === 'project') navigate(`/explorer/project/${ref.resource_id}`);
    }
  };
}

export const fmt = (n: number | undefined | null): string =>
  n == null ? '—' : n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e4 ? (n / 1e3).toFixed(0) + 'k' : String(n);
