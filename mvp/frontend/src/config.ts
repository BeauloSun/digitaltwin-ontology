/* Frontend-owned presentation metadata. The real backend stays free of styling
   concerns (integration_analysis.md §7.5): org branding is deployment config,
   and resource colors/icons are a deterministic hash with local overrides for
   the demo dataset so the cement-factory look stays exactly as designed. */

export const ORG = {
  name: 'Mock Cement Factory',
  tagline: 'Integrated clinker + grinding plant · 1.4 Mt/yr · 2 kiln lines'
};

/* Curated palette (matches the token accents used across styles.css). */
const PALETTE = [
  '#0891b2', '#7c3aed', '#d97706', '#16a34a', '#dc2626',
  '#2563eb', '#0d9488', '#64748b', '#c026d3', '#ca8a04'
];

const COLOR_OVERRIDES: Record<string, string> = {
  'proj-ops': '#0891b2',
  'proj-iot': '#7c3aed',
  'proj-energy': '#d97706',
  'top-machinery': '#d97706',
  'top-buildings': '#64748b',
  'top-vehicles': '#2563eb',
  'top-sensors': '#0d9488',
  'top-employees': '#dc2626',
  'top-suppliers': '#7c3aed',
  'top-batches': '#16a34a'
};

const ICON_OVERRIDES: Record<string, string> = {
  'proj-ops': '⚙️',
  'proj-iot': '📡',
  'proj-energy': '⚡'
};

function hash(id: string): number {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return h;
}

export const colorFor = (resourceId: string): string =>
  COLOR_OVERRIDES[resourceId] ?? PALETTE[hash(resourceId) % PALETTE.length];

export const iconFor = (resourceId: string): string =>
  ICON_OVERRIDES[resourceId] ?? '◆';
