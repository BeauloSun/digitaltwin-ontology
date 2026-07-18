import { create } from 'zustand';

/* Shared app state: the selection is the spine of the whole UI — all three views
   read and write the same selected resource, so switching views keeps your place. */

export type Theme = 'light' | 'dark';

interface ManjuState {
  selectedId: string | null;
  select: (id: string | null) => void;

  /* UI theme; persisted, initialized from localStorage or the OS preference */
  theme: Theme;
  setTheme: (t: Theme) => void;

  /* project scope: 'all' or a project resource_id — drives twin overlays, sphere scope and ask scope */
  projectScope: string;
  setProjectScope: (id: string) => void;

  /* sphere: adjustable top-N constellation size */
  topN: number;
  setTopN: (n: number) => void;

  /* sphere: auto-rotation toggle */
  autoRotate: boolean;
  setAutoRotate: (v: boolean) => void;

  askOpen: boolean;
  setAskOpen: (v: boolean) => void;
  inboxOpen: boolean;
  setInboxOpen: (v: boolean) => void;
  wizardOpen: boolean;
  setWizardOpen: (v: boolean) => void;

  /* bumped after mutations (candidate confirm, dataset commit) so views refetch */
  refreshTick: number;
  bumpRefresh: () => void;
}

/* deep links: ?selected=<resource_id> is read once at store creation (avoids
   any mount-order races); App mirrors state → URL afterwards */
const initialSelected = typeof window !== 'undefined'
  ? new URLSearchParams(window.location.search).get('selected')
  : null;

const initialTheme: Theme = typeof window !== 'undefined'
  ? ((localStorage.getItem('manju-theme') as Theme | null)
      ?? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'))
  : 'light';

export const useManju = create<ManjuState>((set) => ({
  selectedId: initialSelected,
  select: (id) => set({ selectedId: id }),
  theme: initialTheme,
  setTheme: (t) => {
    try { localStorage.setItem('manju-theme', t); } catch { /* private mode */ }
    set({ theme: t });
  },
  projectScope: 'all',
  setProjectScope: (id) => set({ projectScope: id }),
  topN: 50,
  setTopN: (n) => set({ topN: n }),
  autoRotate: true,
  setAutoRotate: (v) => set({ autoRotate: v }),
  askOpen: false,
  setAskOpen: (v) => set({ askOpen: v }),
  inboxOpen: false,
  setInboxOpen: (v) => set({ inboxOpen: v }),
  wizardOpen: false,
  setWizardOpen: (v) => set({ wizardOpen: v }),
  refreshTick: 0,
  bumpRefresh: () => set((s) => ({ refreshTick: s.refreshTick + 1 }))
}));
