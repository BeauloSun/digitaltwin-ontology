import { useMemo, useRef, useState } from 'react';
import { api } from '../api/client';
import { useAsync } from '../hooks';
import { useManju } from '../state/store';
import type { DatasetSubmission, StorageKind } from '../api/types';

/* Dataset onboarding through the REAL modeling API: a new topic becomes a
   version-one SQL TopicTemplate + Topic, and sampled CSV rows become real
   Entities. Document/Object storage kinds are honestly gated — the backend's
   MongoDB/S3 topics are a deferred track (backend_api.md §2). */

const KINDS: { kind: StorageKind; icon: string; name: string; sys: string; desc: string; deferred?: boolean }[] = [
  { kind: 'sql', icon: '🗄️', name: 'SQL dataset', sys: 'PostgreSQL property store', desc: 'Tables with a fixed schema — define columns or infer them from a CSV. Rows become real Entities.' },
  { kind: 'document', icon: '📄', name: 'Document dataset', sys: 'MongoDB-style document store', desc: 'JSON / semi-structured documents.', deferred: true },
  { kind: 'object', icon: '🪣', name: 'Object dataset', sys: 'S3-style object storage', desc: 'Any files — scans, PDFs, images, binaries.', deferred: true }
];

interface FileMeta { name: string; size: number; type: string }
interface BatchRow {
  file: FileMeta;
  kind: StorageKind;
  name: string;
  topicChoice: string;
  inferred?: { schema: [string, string][]; record_count: number; sample: string[][] };
}

const guessKind = (fileName: string): StorageKind => {
  const ext = fileName.split('.').pop()?.toLowerCase() || '';
  if (['csv', 'tsv', 'xlsx', 'xls', 'parquet'].includes(ext)) return 'sql';
  if (['json', 'jsonl', 'md', 'txt', 'docx', 'xml'].includes(ext)) return 'document';
  return 'object';
};
const guessType = (v: string): string => (/^\d{4}-\d{2}-\d{2}/.test(v) ? 'date' : v !== '' && !isNaN(Number(v)) ? 'num' : 'str');
const cleanName = (fileName: string) =>
  fileName.replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase());

/* Rows become real Entities on commit, so the sample keeps every parsed row
   (bounded — onboarding thousands of rows is the future ingestion track). */
const MAX_ONBOARD_ROWS = 300;

async function inferFromCsv(file: File): Promise<{ schema: [string, string][]; record_count: number; sample: string[][] }> {
  const text = await file.text();
  const lines = text.split(/\r?\n/).filter((l) => l.trim() !== '');
  if (!lines.length) return { schema: [], record_count: 0, sample: [] };
  const sep = lines[0].includes('\t') ? '\t' : lines[0].includes(';') && !lines[0].includes(',') ? ';' : ',';
  const cells = (l: string) => l.split(sep).map((c) => c.trim().replace(/^"|"$/g, ''));
  const header = cells(lines[0]);
  const second = lines[1] ? cells(lines[1]) : [];
  const schema = header.map((h, i) => [h || `col_${i + 1}`, guessType(second[i] ?? '')] as [string, string]);
  return { schema, record_count: lines.length - 1, sample: lines.slice(1, 1 + MAX_ONBOARD_ROWS).map(cells) };
}

function TopicPicker({ value, onChange, topics }: {
  value: string; onChange: (v: string) => void;
  topics: { resource_id: string; name: string }[];
}) {
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">— choose a topic —</option>
      {topics.map((t) => <option key={t.resource_id} value={t.resource_id}>{t.name}</option>)}
      <option value="__new__">＋ Create a new topic…</option>
    </select>
  );
}

export function Wizard({ onClose }: { onClose: () => void }) {
  const bumpRefresh = useManju((s) => s.bumpRefresh);
  const { data: topicsData } = useAsync(() => api.topics(), []);
  const topics = topicsData?.items || [];

  const [mode, setMode] = useState<'single' | 'batch' | null>(null);
  const [kind, setKind] = useState<StorageKind | null>(null);
  const [step, setStep] = useState(0); // 0 pick, 1 details, 2 done

  /* single */
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');
  const [schemaText, setSchemaText] = useState('');
  const [recordCount, setRecordCount] = useState('');
  const [files, setFiles] = useState<FileMeta[]>([]);
  const [inferred, setInferred] = useState<{ schema: [string, string][]; record_count: number; sample: string[][] } | null>(null);
  const [topicChoice, setTopicChoice] = useState('');
  const [newTopicName, setNewTopicName] = useState('');
  const [newTopicKey, setNewTopicKey] = useState('');

  /* batch */
  const [rows, setRows] = useState<BatchRow[]>([]);

  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ topic_name: string; source_name: string; entity_count: number }[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [batchNote, setBatchNote] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const batchInput = useRef<HTMLInputElement>(null);
  const [dragHot, setDragHot] = useState(false);

  const schema = useMemo<[string, string][]>(() => {
    if (inferred?.schema.length) return inferred.schema;
    return schemaText.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
      const [c, t] = l.split(/[:\s]+/);
      return [c, t || 'str'] as [string, string];
    });
  }, [schemaText, inferred]);

  const onPickFiles = async (list: FileList | null, forBatch: boolean) => {
    if (!list?.length) return;
    const metas = Array.from(list).map((f) => ({ name: f.name, size: f.size, type: f.type || 'application/octet-stream' }));
    if (forBatch) {
      /* Only CSV/TSV batch rows can be onboarded for real (rows → Entities);
         other kinds wait for the Document/Object ingestion track. */
      const parsed: BatchRow[] = [];
      const skipped: string[] = [];
      for (const f of Array.from(list)) {
        if (/\.(csv|tsv)$/i.test(f.name)) {
          parsed.push({
            file: { name: f.name, size: f.size, type: f.type || 'text/csv' },
            kind: 'sql', name: cleanName(f.name), topicChoice: '',
            inferred: await inferFromCsv(f)
          });
        } else {
          skipped.push(f.name);
        }
      }
      setBatchNote(skipped.length
        ? `Skipped ${skipped.join(', ')} — only CSV/TSV onboarding is connected in this milestone (Document/Object ingestion is a later backend track).`
        : null);
      if (parsed.length) {
        setMode('batch');
        setRows((prev) => [...prev, ...parsed]);
        setStep(1);
      }
      return;
    }
    setFiles((prev) => [...prev, ...metas]);
    const first = Array.from(list)[0];
    if (kind === 'sql' && first && /\.(csv|tsv)$/i.test(first.name)) {
      const inf = await inferFromCsv(first);
      setInferred(inf);
      if (!name) setName(cleanName(first.name));
    } else if (!name && first) {
      setName(cleanName(first.name));
    }
  };

  const buildTopicPart = (choice: string, defaultKind: StorageKind): Partial<DatasetSubmission> =>
    choice === '__new__'
      ? { new_topic: { name: newTopicName || 'New Topic', template_kind: defaultKind, identity_key: newTopicKey || undefined } }
      : { topic_id: choice };

  const canCommitSingle = !!kind && !!name.trim() && (topicChoice !== '' && (topicChoice !== '__new__' || !!newTopicName.trim()));
  const canCommitBatch = rows.length > 0 && rows.every((r) => r.name.trim() && r.topicChoice && r.topicChoice !== '__new__');

  const commit = async () => {
    setBusy(true);
    setError(null);
    try {
      let items: DatasetSubmission[];
      if (mode === 'single' && kind) {
        items = [{
          kind, name: name.trim(), description: desc.trim() || undefined,
          schema: kind === 'sql' && schema.length ? schema : undefined,
          record_count: inferred?.record_count ?? (recordCount ? parseInt(recordCount) : undefined),
          sample: inferred?.sample,
          files: files.length ? files : undefined,
          ...buildTopicPart(topicChoice, kind)
        }];
      } else {
        items = rows.map((r) => ({
          kind: r.kind, name: r.name.trim(),
          files: [r.file],
          schema: r.inferred?.schema,
          sample: r.inferred?.sample,
          record_count: r.inferred?.record_count,
          ...buildTopicPart(r.topicChoice, r.kind)
        }));
      }
      const res = await api.submitDatasets(items);
      setResult(res.created.map((c) => ({
        topic_name: c.topic_name, source_name: c.source.name, entity_count: c.entity_count
      })));
      setStep(2);
      bumpRefresh();
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="scrim" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="mhead">
          <div>
            <div className="mtitle">Add data</div>
            <div className="msub">Onboard datasets into the semantic twin — a new Topic gets a real SQL template, and sampled rows become real Entities.</div>
          </div>
          <div className="steps">
            {[0, 1, 2].map((s) => <span key={s} className={'stepdot' + (s <= step ? ' on' : '')} />)}
          </div>
          <button className="rpclose" style={{ position: 'static' }} onClick={onClose}>✕</button>
        </div>

        <div className="mbody">
          {step === 0 && (
            <>
              <div className="seclabel" style={{ marginTop: 0 }}>1 · What kind of dataset?</div>
              <div className="kindgrid">
                {KINDS.map((k) => (
                  <button key={k.kind} className={'kindcard' + (kind === k.kind && mode === 'single' ? ' on' : '') + (k.deferred ? ' deferred' : '')}
                    disabled={k.deferred}
                    title={k.deferred ? 'Deferred: this storage kind is a later backend track (backend_api.md §2) — no mock output.' : undefined}
                    onClick={() => { if (!k.deferred) { setKind(k.kind); setMode('single'); } }}>
                    <div className="kicon">{k.icon}</div>
                    <div className="kname">{k.name}{k.deferred && <span className="soontag">not connected</span>}</div>
                    <div className="ksys">{k.sys}</div>
                    <div className="kdesc">{k.desc}</div>
                  </button>
                ))}
              </div>
              {batchNote && <div className="dim-note" style={{ marginTop: 8 }}>{batchNote}</div>}
              <div className="seclabel">or onboard many at once</div>
              <div
                className={'droptarget' + (dragHot ? ' hot' : '')}
                onClick={() => batchInput.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setDragHot(true); }}
                onDragLeave={() => setDragHot(false)}
                onDrop={(e) => { e.preventDefault(); setDragHot(false); onPickFiles(e.dataTransfer.files, true); }}
              >
                Drop multiple files here (CSV → SQL, JSON → Document, anything else → Object) or click to browse.
                <input ref={batchInput} type="file" multiple hidden onChange={(e) => onPickFiles(e.target.files, true)} />
              </div>
            </>
          )}

          {step === 1 && mode === 'single' && kind && (
            <>
              <div className="fieldrow">
                <div className="field">
                  <label>Dataset name</label>
                  <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Overtime Table" />
                </div>
                <div className="field" style={{ maxWidth: 180 }}>
                  <label>Kind</label>
                  <input type="text" value={kind} disabled />
                </div>
              </div>
              <div className="field">
                <label>Description (optional)</label>
                <input type="text" value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="What does this dataset contain?" />
              </div>

              {kind === 'sql' && (
                <>
                  <div className="field">
                    <label>Upload a CSV to infer the schema (optional)</label>
                    <div className="droptarget" onClick={() => fileInput.current?.click()}
                      onDragOver={(e) => e.preventDefault()}
                      onDrop={(e) => { e.preventDefault(); onPickFiles(e.dataTransfer.files, false); }}>
                      {inferred ? `Schema inferred: ${inferred.schema.length} columns · ${inferred.record_count} records` : 'Drop a .csv here or click to browse'}
                      <input ref={fileInput} type="file" accept=".csv,.tsv" hidden onChange={(e) => onPickFiles(e.target.files, false)} />
                    </div>
                  </div>
                  <div className="fieldrow">
                    <div className="field">
                      <label>Columns — one per line as “name: type” {inferred ? '(from CSV)' : ''}</label>
                      <textarea rows={5} value={inferred ? inferred.schema.map(([c, t]) => `${c}: ${t}`).join('\n') : schemaText}
                        onChange={(e) => { setInferred(null); setSchemaText(e.target.value); }}
                        placeholder={'employee_id: str\novertime_h: num'} style={{ fontFamily: 'var(--mono)', fontSize: 12 }} />
                    </div>
                    <div className="field" style={{ maxWidth: 170 }}>
                      <label>Record count</label>
                      <input type="text" value={inferred ? String(inferred.record_count) : recordCount}
                        onChange={(e) => setRecordCount(e.target.value.replace(/\D/g, ''))} placeholder="~rows" disabled={!!inferred} />
                    </div>
                  </div>
                </>
              )}

              {kind !== 'sql' && (
                <div className="field">
                  <label>{kind === 'document' ? 'Documents (JSON, MD, DOCX…)' : 'Files of any type'}</label>
                  <div className="droptarget" onClick={() => fileInput.current?.click()}
                    onDragOver={(e) => e.preventDefault()}
                    onDrop={(e) => { e.preventDefault(); onPickFiles(e.dataTransfer.files, false); }}>
                    Drop files here or click to browse
                    <input ref={fileInput} type="file" multiple hidden onChange={(e) => onPickFiles(e.target.files, false)} />
                  </div>
                  {files.map((f, i) => (
                    <div className="filerow" key={i}>
                      <span className={'kindtag ' + kind}>{kind}</span>
                      <span className="fname">{f.name}</span>
                      <span className="fsize">{(f.size / 1024).toFixed(1)} KB</span>
                      <button className="fdel" onClick={() => setFiles(files.filter((_, j) => j !== i))}>✕</button>
                    </div>
                  ))}
                </div>
              )}

              <div className="fieldrow">
                <div className="field">
                  <label>Attach to Topic</label>
                  <TopicPicker value={topicChoice} onChange={setTopicChoice} topics={topics} />
                </div>
                {topicChoice === '__new__' && (
                  <>
                    <div className="field">
                      <label>New topic name</label>
                      <input type="text" value={newTopicName} onChange={(e) => setNewTopicName(e.target.value)} placeholder="e.g. Contracts" />
                    </div>
                    <div className="field" style={{ maxWidth: 170 }}>
                      <label>Identity key (optional)</label>
                      <input type="text" value={newTopicKey} onChange={(e) => setNewTopicKey(e.target.value)} placeholder="e.g. contract_id" />
                    </div>
                  </>
                )}
              </div>
            </>
          )}

          {step === 1 && mode === 'batch' && (
            <>
              <div className="seclabel" style={{ marginTop: 0 }}>Batch onboarding · {rows.length} file{rows.length === 1 ? '' : 's'}</div>
              <div className="tablewrap">
                <table className="data batchtable">
                  <thead><tr><th>File</th><th style={{ width: 120 }}>Kind</th><th>Dataset name</th><th style={{ width: 200 }}>Topic</th><th /></tr></thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={i} style={{ cursor: 'default' }}>
                        <td className="mono" style={{ fontSize: 11.5 }}>{r.file.name}</td>
                        <td>
                          <span className="kindtag sql">sql</span>
                          <span style={{ marginLeft: 6, fontSize: 11, color: 'var(--muted)' }}>{r.inferred?.record_count ?? 0} rows</span>
                        </td>
                        <td><input value={r.name} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} /></td>
                        <td>
                          <select value={r.topicChoice} onChange={(e) => setRows(rows.map((x, j) => j === i ? { ...x, topicChoice: e.target.value } : x))}>
                            <option value="">— topic —</option>
                            {topics.map((t) => <option key={t.resource_id} value={t.resource_id}>{t.name}</option>)}
                          </select>
                        </td>
                        <td><button className="fdel" onClick={() => setRows(rows.filter((_, j) => j !== i))}>✕</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
                <button className="tbtn" onClick={() => batchInput.current?.click()}>+ Add more files</button>
                <input ref={batchInput} type="file" multiple hidden onChange={(e) => onPickFiles(e.target.files, true)} />
                {rows.length > 1 && rows[0].topicChoice && (
                  <button className="tbtn" onClick={() => setRows(rows.map((r) => ({ ...r, topicChoice: rows[0].topicChoice })))}>
                    Apply first topic to all
                  </button>
                )}
                <span className="dim-note">Batch rows attach to existing topics; use the single flow to create a new topic.</span>
              </div>
            </>
          )}

          {step === 2 && result && (
            <div style={{ textAlign: 'center', padding: '26px 10px' }}>
              <div style={{ fontSize: 34, color: 'var(--ok)' }}>✓</div>
              <div style={{ fontWeight: 700, fontSize: 15, margin: '10px 0 14px' }}>
                {result.length} dataset{result.length === 1 ? '' : 's'} onboarded
              </div>
              <div className="chiprow" style={{ justifyContent: 'center' }}>
                {result.map((r, i) => (
                  <span key={i} className="chip static">
                    {r.source_name} → <b>{r.topic_name}</b>{r.entity_count > 0 && <> · {r.entity_count} entities</>}
                  </span>
                ))}
              </div>
              <div className="dim-note" style={{ marginTop: 16 }}>
                Written through the real modeling API — templates, topics and entities are authoritative in PostgreSQL,
                and the graph views refresh as the Neo4j projection catches up.
              </div>
            </div>
          )}
        </div>

        <div className="mfoot">
          {error && <span style={{ color: 'var(--danger)', fontSize: 12.5, fontWeight: 600 }}>{error}</span>}
          <div style={{ marginLeft: 'auto', display: 'flex', gap: 10 }}>
            {step === 0 && <button className="tbtn primary" disabled={!mode || (mode === 'single' && !kind)} onClick={() => setStep(1)}>Continue →</button>}
            {step === 1 && (
              <>
                <button className="tbtn" onClick={() => { setStep(0); }}>← Back</button>
                <button className="tbtn primary" disabled={busy || (mode === 'single' ? !canCommitSingle : !canCommitBatch)} onClick={commit}>
                  {busy ? 'Committing…' : mode === 'batch' ? `Commit ${rows.length} datasets` : 'Commit dataset'}
                </button>
              </>
            )}
            {step === 2 && <button className="tbtn primary" onClick={onClose}>Done</button>}
          </div>
        </div>
      </div>
    </div>
  );
}
