export const CATALOG = [
  {
    group: 'Local files',
    items: [
      { id: 'loc_orders', name: 'orders_2026Q1.parquet', type: 'parquet-local', size: '412 MB', rows: '8.2M', icon: '▦' },
      { id: 'loc_skus', name: 'sku_master.parquet', type: 'parquet-local', size: '38 MB', rows: '214k', icon: '▦' },
    ],
  },
  {
    group: 'Cloud storage',
    items: [
      { id: 's3_ship', name: 's3://manju-eu/shipments/*.parquet', type: 'parquet-s3', size: '2.1 GB', rows: '41M', icon: '☁' },
      { id: 'gcs_rtn', name: 'gs://warehouse-ops/returns/', type: 'parquet-gcs', size: '680 MB', rows: '3.4M', icon: '☁' },
      { id: 'az_inv', name: 'abfss://inv@manju/blob/2026/', type: 'parquet-azure', size: '1.4 GB', rows: '22M', icon: '☁' },
    ],
  },
  {
    group: 'Lakehouse',
    items: [
      { id: 'snow_dim', name: 'SNOWFLAKE · MART.DIM_PRODUCT', type: 'snowflake', size: '120k rows', rows: '120k', icon: '❄' },
      { id: 'snow_fct', name: 'SNOWFLAKE · MART.FCT_WAREHOUSE_OPS', type: 'snowflake', size: '94M rows', rows: '94M', icon: '❄' },
    ],
  },
  {
    group: 'Streams',
    items: [
      { id: 'kafka_iot', name: 'kafka: iot.warehouse.sensors', type: 'kafka', size: '2.1k msg/s', rows: 'live', icon: '⟫' },
      { id: 'kafka_pos', name: 'kafka: retail.pos.events', type: 'kafka', size: '840 msg/s', rows: 'live', icon: '⟫' },
    ],
  },
  {
    group: 'APIs',
    items: [
      { id: 'api_shop', name: 'REST · shopify.orders.v2', type: 'rest', size: 'polled 5m', rows: 'webhook', icon: '↯' },
      { id: 'api_wms', name: 'Webhook · netsuite.wms', type: 'rest', size: 'on-event', rows: 'webhook', icon: '↯' },
    ],
  },
];

export const AGENTS = [
  {
    id: 'agent_fore',
    name: 'Forecasting Agent',
    kind: 'forecast',
    icon: '∿',
    tint: '#6ef0ff',
    desc: 'Time-series + covariates. Outputs demand, capacity & cost horizons.',
  },
  {
    id: 'agent_caus',
    name: 'Causal Inference Agent',
    kind: 'causal',
    icon: '⟐',
    tint: '#9a7bff',
    desc: 'Do-calculus on the twin. Quantifies counter-factuals.',
  },
  {
    id: 'agent_narr',
    name: 'Business Narrative Agent',
    kind: 'narrative',
    icon: '✎',
    tint: '#ff6ecb',
    desc: "Distills model state into executive-grade insights.",
  },
];

export const TYPE_META = {
  'parquet-local': { label: 'Parquet · Local', color: '#6ef0ff', glyph: '▦' },
  'parquet-s3': { label: 'Parquet · S3', color: '#6ef0ff', glyph: '☁' },
  'parquet-gcs': { label: 'Parquet · GCS', color: '#6ef0ff', glyph: '☁' },
  'parquet-azure': { label: 'Parquet · Azure Blob', color: '#6ef0ff', glyph: '☁' },
  snowflake: { label: 'Lakehouse · Snowflake', color: '#9a7bff', glyph: '❄' },
  kafka: { label: 'Stream · Kafka', color: '#7effc0', glyph: '⟫' },
  rest: { label: 'REST / Webhook', color: '#ffd37a', glyph: '↯' },
  model: { label: 'Digital Twin Model', color: '#ff6ecb', glyph: '◎' },
  agent: { label: 'AI Agent', color: '#9a7bff', glyph: '✦' },
  output: { label: 'Insight Output', color: '#7effc0', glyph: '⬢' },
};
