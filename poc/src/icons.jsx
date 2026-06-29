import React from 'react';
import {
  siAirbyte, siApacheairflow, siPrefect, siTemporal, siApachekafka,
  siDatabricks, siSnowflake, siMongodb, siNeo4j, siArangodb, siPostgresql,
  siPulumi, siTerraform, siAuth0, siClerk, siVault, siKubernetes, siApacheflink,
} from 'simple-icons';

/* Real brand logos (simple-icons) keyed by the tech-option id (or node id). */
const BRAND = {
  airbyte: siAirbyte, airflow: siApacheairflow, prefect: siPrefect, temporal: siTemporal,
  confluent: siApachekafka, snowflake: siSnowflake, databricks: siDatabricks, delta: siDatabricks,
  mongo: siMongodb, mongoatlas: siMongodb, neo4j: siNeo4j, arango: siArangodb, standalone: siPostgresql,
  pulumi: siPulumi, terraform: siTerraform, auth0: siAuth0, clerk: siClerk, vault: siVault,
  kubernetes: siKubernetes, flink: siApacheflink,
};

/* Fixed-node ids that map onto a brand logo. */
const ALIAS = { 'dp-flink': 'flink', 'dp-reconciler': 'kubernetes' };

/* Non-brand keys -> a hand-drawn glyph (consistent line style). */
const GEN = {
  fivetran: 'plug', estuary: 'flow', dagster: 'flow', restate: 'workflow', redpanda: 'broker',
  iceberg: 'iceberg', falkor: 'graph', ingraph: 'graph', consolidated: 'graph', crossplane: 'loop',
  workos: 'shielduser', managed: 'shield', serverless: 'cloud',
  'cp-app': 'browser', 'cp-desktop': 'monitor', 'cp-api': 'server', 'cp-agent': 'robot', 'dp-ocr': 'scan',
  'dp-parse': 'ai', 'dp-review': 'usercheck', 'dp-landing': 'bucket', 'dp-iot': 'antenna',
  'dp-router': 'branch', 'dp-lineage': 'flow', 'dp-catalog': 'book', 'dp-vector': 'dots',
  'dp-insight': 'ai', 'dp-statebackend': 'db',
};

const GLYPHS = {
  robot: (<><rect x="5" y="8" width="14" height="11" rx="2.5" /><path d="M12 4.5v3.5" /><circle cx="12" cy="3.4" r="1.4" /><circle cx="9.6" cy="13" r="1.25" /><circle cx="14.4" cy="13" r="1.25" /><path d="M3.5 12.5v1.5M20.5 12.5v1.5" /></>),
  browser: (<><rect x="3" y="5" width="18" height="14" rx="2" /><path d="M3 9h18" /><path d="M6 7h.01M8 7h.01" /></>),
  monitor: (<><rect x="3" y="4.5" width="18" height="12" rx="2" /><path d="M9 20.5h6" /><path d="M12 16.5v4" /></>),
  server: (<><rect x="4" y="4.5" width="16" height="6" rx="1.5" /><rect x="4" y="13.5" width="16" height="6" rx="1.5" /><path d="M7 7.5h.01M7 16.5h.01" /></>),
  db: (<><ellipse cx="12" cy="6" rx="7" ry="2.7" /><path d="M5 6v12c0 1.5 3.1 2.7 7 2.7s7-1.2 7-2.7V6" /><path d="M5 12c0 1.5 3.1 2.7 7 2.7s7-1.2 7-2.7" /></>),
  scan: (<><path d="M4 8V6a2 2 0 0 1 2-2h2" /><path d="M16 4h2a2 2 0 0 1 2 2v2" /><path d="M20 16v2a2 2 0 0 1-2 2h-2" /><path d="M8 20H6a2 2 0 0 1-2-2v-2" /><path d="M4 12h16" /></>),
  ai: (<><path d="M12 3l1.7 4.1L18 9l-4.3 1.9L12 15l-1.7-4.1L6 9l4.3-1.9z" /><path d="M18.5 14l.7 1.7 1.8.8-1.8.8-.7 1.7-.7-1.7-1.8-.8 1.8-.8z" /></>),
  usercheck: (<><circle cx="9.5" cy="8" r="3.2" /><path d="M3.5 20c0-3.3 2.7-5.8 6-5.8 1.2 0 2.3.3 3.2.85" /><path d="M14.5 18l2 2 4-4" /></>),
  bucket: (<><path d="M5.5 7.5l1.4 11.2A2 2 0 0 0 8.9 20.5h6.2a2 2 0 0 0 2-1.8L18.5 7.5" /><ellipse cx="12" cy="7" rx="6.8" ry="2.3" /></>),
  antenna: (<><circle cx="12" cy="13" r="2" /><path d="M8.8 9.8a4.5 4.5 0 0 0 0 6.4" /><path d="M15.2 9.8a4.5 4.5 0 0 1 0 6.4" /><path d="M6.4 7.4a8 8 0 0 0 0 11.2" /><path d="M17.6 7.4a8 8 0 0 1 0 11.2" /></>),
  branch: (<><circle cx="6" cy="6" r="2" /><circle cx="6" cy="18" r="2" /><circle cx="18" cy="12" r="2" /><path d="M6 8v8" /><path d="M6 9h6a6 6 0 0 1 4 2" /></>),
  book: (<><path d="M5 4.5h10a2 2 0 0 1 2 2v13H7a2 2 0 0 1-2-2z" /><path d="M5 17.5a2 2 0 0 1 2-2h10" /></>),
  dots: (<><circle cx="7" cy="7" r="1.3" /><circle cx="12" cy="7" r="1.3" /><circle cx="17" cy="7" r="1.3" /><circle cx="7" cy="12" r="1.3" /><circle cx="12" cy="12" r="1.3" /><circle cx="17" cy="12" r="1.3" /><circle cx="7" cy="17" r="1.3" /><circle cx="12" cy="17" r="1.3" /><circle cx="17" cy="17" r="1.3" /></>),
  graph: (<><circle cx="6" cy="7" r="2" /><circle cx="18" cy="7" r="2" /><circle cx="12" cy="17" r="2" /><path d="M7.6 8.4l3 7M16.4 8.4l-3 7M8 7h8" /></>),
  iceberg: (<><path d="M12 5l4 6H8z" /><path d="M3 11h18" /><path d="M8 11l-1 8h10l-1-8" /></>),
  delta: (<><path d="M12 5l7 14H5z" /></>),
  plug: (<><path d="M9 3v4M15 3v4" /><path d="M7 7h10v3a5 5 0 0 1-10 0z" /><path d="M12 15v6" /></>),
  flow: (<><circle cx="5" cy="12" r="1.8" /><circle cx="12" cy="6.5" r="1.8" /><circle cx="12" cy="17.5" r="1.8" /><circle cx="19" cy="12" r="1.8" /><path d="M6.6 11L10.4 7.6M6.6 13l3.8 3.4M13.6 7.6L17.4 11M13.6 16.4l3.8-3.4" /></>),
  workflow: (<><path d="M20 12a8 8 0 1 1-2.6-5.9" /><path d="M20.5 4.5v4h-4" /><circle cx="12" cy="12" r="1.4" /></>),
  broker: (<><rect x="3" y="6" width="6" height="4" rx="1" /><rect x="3" y="14" width="6" height="4" rx="1" /><rect x="15" y="10" width="6" height="4" rx="1" /><path d="M9 8h3a2 2 0 0 1 2 2v1" /><path d="M9 16h3a2 2 0 0 0 2-2v-1" /></>),
  loop: (<><path d="M4.5 12a7.5 7.5 0 0 1 12.7-5.4L20 9" /><path d="M20 4v5h-5" /><path d="M19.5 12a7.5 7.5 0 0 1-12.7 5.4L4 15" /><path d="M4 20v-5h5" /></>),
  shielduser: (<><path d="M12 3.5l7 2.8v4.7c0 4.3-3 7.2-7 8.5-4-1.3-7-4.2-7-8.5V6.3z" /><circle cx="12" cy="10" r="1.9" /><path d="M8.6 15.5c.5-1.7 1.8-2.7 3.4-2.7s2.9 1 3.4 2.7" /></>),
  shield: (<><path d="M12 3.5l7 2.8v4.7c0 4.3-3 7.2-7 8.5-4-1.3-7-4.2-7-8.5V6.3z" /><circle cx="12" cy="10" r="1.5" /><path d="M12 11.4v3" /></>),
  cloud: (<><path d="M7 18a4 4 0 0 1-.2-8A5.2 5.2 0 0 1 16.8 9 3.6 3.6 0 0 1 17.5 18z" /></>),
  cube: (<><path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" /><path d="M4 7.5l8 4.5 8-4.5M12 12v9" /></>),
};

/* Brand colors can be near-black; lighten those so they read on the dark card. */
function brandFill(hex) {
  const r = parseInt(hex.slice(0, 2), 16), g = parseInt(hex.slice(2, 4), 16), b = parseInt(hex.slice(4, 6), 16);
  const lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return lum < 0.32 ? '#e6edf2' : '#' + hex;
}

export function NodeIcon({ iconKey, size = 22 }) {
  const key = ALIAS[iconKey] || iconKey;
  const b = BRAND[key];
  if (b) {
    return (
      <svg role="img" viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
        <path d={b.path} fill={brandFill(b.hex)} />
      </svg>
    );
  }
  const glyph = GLYPHS[GEN[key]] || GLYPHS.cube;
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor"
      strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {glyph}
    </svg>
  );
}
