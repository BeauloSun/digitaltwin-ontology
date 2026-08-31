/* Frontend-owned presentation metadata. The real backend stays free of styling
   concerns (integration_analysis.md §7.5): org branding is deployment config,
   and resource colors/icons are a deterministic hash with local overrides so a
   dataset's look stays exactly as designed.

   The experiment runs two scenarios (decision F-Q4), so branding and overrides
   are keyed by dataset rather than hard-coded to the cement demo. The active
   dataset is chosen on the intro screen and remembered per browser. */

export type DatasetId = 'cement' | 'bank';

export interface DatasetConfig {
  id: DatasetId;
  name: string;
  tagline: string;
  blurb: string;
  emoji: string;
  accent: string;
  /** Views this scenario supports. The 3D twin binds named plant objects, so it is
      cement-only; the bank has no equivalent model set. */
  views: Array<'twin' | 'sphere' | 'explorer'>;
  /** Resources belonging to this scenario. Both datasets live in one database, so the
      workspace store scopes reads to these ids. */
  projectIds: string[];
  topicIds: string[];
  /** Example question shown in the Ask box; scenario-specific so it reads as a real prompt. */
  askExample: string;
  colorOverrides: Record<string, string>;
  iconOverrides: Record<string, string>;
}

export const DATASETS: Record<DatasetId, DatasetConfig> = {
  cement: {
    id: 'cement',
    name: 'Mock Cement Factory',
    tagline: 'Integrated clinker + grinding plant · 1.4 Mt/yr · 2 kiln lines',
    blurb: 'Plant operations, telemetry, fleet and deliveries. Heavy on free text: shift handovers, technician notes and scanned certificates.',
    emoji: '🏭',
    accent: '#d97706',
    views: ['twin', 'sphere', 'explorer'],
    askExample: 'what monitors kiln line 2',
    projectIds: ['proj-ops', 'proj-iot', 'proj-energy', 'proj-logistics', 'proj-commercial'],
    topicIds: [
      'top-logistics', 'top-machinery', 'top-buildings', 'top-vehicles', 'top-sensors',
      'top-employees', 'top-suppliers', 'top-batches', 'top-scale', 'top-client', 'top-site',
      'top-delivery', 'top-maintenance', 'top-driver-shift', 'top-costcentre'
    ],
    colorOverrides: {
      'proj-ops': '#0891b2',
      'proj-iot': '#7c3aed',
      'proj-energy': '#d97706',
      'proj-logistics': '#2563eb',
      'proj-commercial': '#16a34a',
      'top-machinery': '#d97706',
      'top-buildings': '#64748b',
      'top-vehicles': '#2563eb',
      'top-sensors': '#0d9488',
      'top-employees': '#dc2626',
      'top-suppliers': '#7c3aed',
      'top-batches': '#16a34a',
      'top-scale': '#0d9488',
      'top-client': '#c026d3',
      'top-site': '#2563eb',
      'top-delivery': '#0891b2',
      'top-maintenance': '#ca8a04'
    },
    iconOverrides: {
      'proj-ops': '⚙️',
      'proj-iot': '📡',
      'proj-energy': '⚡',
      'proj-logistics': '🚚',
      'proj-commercial': '💷'
    }
  },
  bank: {
    id: 'bank',
    name: 'Meridian Global Bank',
    tagline: 'Universal bank · retail, corporate, markets, treasury and private wealth',
    blurb: 'Nineteen source systems with no shared customer key. Entity resolution across CRM, core banking, payments and a stale warehouse mart.',
    emoji: '🏦',
    accent: '#2563eb',
    views: ['sphere', 'explorer'],
    askExample: 'which counterparties does the markets desk face',
    projectIds: ['proj-retail', 'proj-corporate', 'proj-markets', 'proj-treasury', 'proj-wealth'],
    topicIds: [
      'top-customer', 'top-trading', 'top-cust-retail', 'top-cust-corp', 'top-account',
      'top-loan', 'top-property', 'top-instrument', 'top-counterparty', 'top-employee',
      'top-branch', 'top-portfolio', 'top-derivative', 'top-repo', 'top-icloan', 'top-deposit'
    ],
    colorOverrides: {
      'proj-retail': '#0891b2',
      'proj-corporate': '#2563eb',
      'proj-markets': '#7c3aed',
      'proj-treasury': '#d97706',
      'proj-wealth': '#16a34a',
      'top-cust-retail': '#0891b2',
      'top-cust-corp': '#2563eb',
      'top-account': '#0d9488',
      'top-loan': '#d97706',
      'top-property': '#64748b',
      'top-instrument': '#7c3aed',
      'top-counterparty': '#dc2626',
      'top-employee': '#c026d3',
      'top-branch': '#64748b',
      'top-portfolio': '#16a34a',
      'top-derivative': '#ca8a04',
      'top-repo': '#0891b2',
      'top-icloan': '#7c3aed',
      'top-deposit': '#0d9488'
    },
    iconOverrides: {
      'proj-retail': '🏧',
      'proj-corporate': '🏢',
      'proj-markets': '📈',
      'proj-treasury': '🏛️',
      'proj-wealth': '💎'
    }
  }
};

const STORAGE_KEY = 'manju-experiment-dataset';

let active: DatasetId | null = readStoredDataset();

function readStoredDataset(): DatasetId | null {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored === 'cement' || stored === 'bank' ? stored : null;
  } catch {
    /* private windows and blocked site data throw on access */
    return null;
  }
}

/** The chosen scenario, or null when the intro screen still has to run. */
export const activeDatasetId = (): DatasetId | null => active;

export const activeDataset = (): DatasetConfig => DATASETS[active ?? 'cement'];

export function setActiveDataset(id: DatasetId): void {
  active = id;
  try {
    window.localStorage.setItem(STORAGE_KEY, id);
  } catch {
    /* remembering the choice is a convenience, not a requirement */
  }
}

export function clearActiveDataset(): void {
  active = null;
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* ignore */
  }
}

/** Branding for the active dataset. Kept as `ORG` so existing callers are unchanged. */
export const ORG = {
  get name() {
    return activeDataset().name;
  },
  get tagline() {
    return activeDataset().tagline;
  }
};

/* Curated palette (matches the token accents used across styles.css). */
const PALETTE = [
  '#0891b2', '#7c3aed', '#d97706', '#16a34a', '#dc2626',
  '#2563eb', '#0d9488', '#64748b', '#c026d3', '#ca8a04'
];

function hash(id: string): number {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return h;
}

export const colorFor = (resourceId: string): string =>
  activeDataset().colorOverrides[resourceId] ?? PALETTE[hash(resourceId) % PALETTE.length];

export const iconFor = (resourceId: string): string =>
  activeDataset().iconOverrides[resourceId] ?? '◆';

/** Project ids belonging to the active scenario. */
export const activeProjectIds = (): Set<string> => new Set(activeDataset().projectIds);

/** Topic ids belonging to the active scenario. */
export const activeTopicIds = (): Set<string> => new Set(activeDataset().topicIds);

/** Whether the active scenario offers a given view. */
export const hasView = (view: 'twin' | 'sphere' | 'explorer'): boolean =>
  activeDataset().views.includes(view);
