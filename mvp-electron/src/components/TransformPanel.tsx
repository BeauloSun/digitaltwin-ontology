import { useState, useEffect } from "react";
import type { TransformKey } from "./Sidebar";
import type { ColumnSchema, TransformResponse } from "../services/api";
import { api } from "../services/api";

interface Props {
  fileId: string;
  schema: ColumnSchema[];
  transform: TransformKey;
  onApplied: (resp: TransformResponse) => void;
  onClose: () => void;
}

export function TransformPanel({ fileId, schema, transform, onApplied, onClose }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // shared state
  const [column, setColumn] = useState(schema[0]?.name ?? "");
  const [strategy, setStrategy] = useState("mean");
  const [constant, setConstant] = useState("");
  const [filterOp, setFilterOp] = useState("eq");
  const [filterValue, setFilterValue] = useState("");
  const [descending, setDescending] = useState(false);
  const [columnsList, setColumnsList] = useState<string[]>([]);
  const [renameFrom, setRenameFrom] = useState(schema[0]?.name ?? "");
  const [renameTo, setRenameTo] = useState("");
  const [castType, setCastType] = useState("string");
  const [caseStyle, setCaseStyle] = useState<"upper" | "lower" | "title">("upper");

  useEffect(() => {
    setError(null);
    if (!schema.find((s) => s.name === column)) setColumn(schema[0]?.name ?? "");
    if (!schema.find((s) => s.name === renameFrom)) setRenameFrom(schema[0]?.name ?? "");
  }, [schema, transform]); // eslint-disable-line react-hooks/exhaustive-deps

  const apply = async () => {
    setBusy(true);
    setError(null);
    try {
      let resp: TransformResponse;
      switch (transform) {
        case "fill-nulls":
          resp = await api.fillNulls(
            fileId,
            column,
            strategy,
            strategy === "constant" ? constant : undefined,
          );
          break;
        case "remove-duplicates":
          resp = await api.removeDuplicates(fileId, columnsList.length ? columnsList : undefined);
          break;
        case "drop-columns":
          if (columnsList.length === 0) throw new Error("Pick at least one column");
          resp = await api.dropColumns(fileId, columnsList);
          break;
        case "rename-columns":
          if (!renameTo) throw new Error("New name required");
          resp = await api.renameColumns(fileId, { [renameFrom]: renameTo });
          break;
        case "cast-types":
          resp = await api.castTypes(fileId, { [column]: castType });
          break;
        case "filter-rows":
          resp = await api.filterRows(fileId, column, filterOp, coerce(filterValue));
          break;
        case "sort":
          resp = await api.sort(fileId, columnsList.length ? columnsList : [column], descending);
          break;
        case "trim-whitespace":
          resp = await api.trimWhitespace(fileId, columnsList.length ? columnsList : undefined);
          break;
        case "standardize-case":
          if (columnsList.length === 0) throw new Error("Pick at least one column");
          resp = await api.standardizeCase(fileId, columnsList, caseStyle);
          break;
      }
      onApplied(resp);
      setColumnsList([]);
      setRenameTo("");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="border-t border-df-line bg-df-bg-2 px-4 py-3">
      <div className="flex items-center justify-between mb-3">
        <div className="text-xs uppercase tracking-widest text-df-text-dim">
          Configure: <span className="text-df-accent">{labelOf(transform)}</span>
        </div>
        <button className="text-df-text-dim hover:text-df-text text-sm" onClick={onClose}>
          ✕
        </button>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        {/* Single-column transforms */}
        {(["fill-nulls", "filter-rows", "cast-types"] as TransformKey[]).includes(transform) && (
          <Field label="Column">
            <select
              className="df-select"
              value={column}
              onChange={(e) => setColumn(e.target.value)}
            >
              {schema.map((s) => (
                <option key={s.name}>{s.name}</option>
              ))}
            </select>
          </Field>
        )}

        {transform === "fill-nulls" && (
          <>
            <Field label="Strategy">
              <select
                className="df-select"
                value={strategy}
                onChange={(e) => setStrategy(e.target.value)}
              >
                <option value="mean">mean</option>
                <option value="median">median</option>
                <option value="mode">mode</option>
                <option value="constant">constant</option>
                <option value="forward">forward fill</option>
                <option value="backward">backward fill</option>
              </select>
            </Field>
            {strategy === "constant" && (
              <Field label="Value">
                <input
                  className="df-input"
                  value={constant}
                  onChange={(e) => setConstant(e.target.value)}
                />
              </Field>
            )}
          </>
        )}

        {transform === "filter-rows" && (
          <>
            <Field label="Op">
              <select
                className="df-select"
                value={filterOp}
                onChange={(e) => setFilterOp(e.target.value)}
              >
                <option value="eq">=</option>
                <option value="ne">≠</option>
                <option value="gt">&gt;</option>
                <option value="gte">≥</option>
                <option value="lt">&lt;</option>
                <option value="lte">≤</option>
                <option value="contains">contains</option>
                <option value="is_null">is null</option>
                <option value="is_not_null">is not null</option>
              </select>
            </Field>
            {!["is_null", "is_not_null"].includes(filterOp) && (
              <Field label="Value">
                <input
                  className="df-input"
                  value={filterValue}
                  onChange={(e) => setFilterValue(e.target.value)}
                />
              </Field>
            )}
          </>
        )}

        {transform === "cast-types" && (
          <Field label="To">
            <select
              className="df-select"
              value={castType}
              onChange={(e) => setCastType(e.target.value)}
            >
              <option value="string">string</option>
              <option value="int">int</option>
              <option value="float">float</option>
              <option value="bool">bool</option>
              <option value="date">date</option>
              <option value="datetime">datetime</option>
            </select>
          </Field>
        )}

        {transform === "rename-columns" && (
          <>
            <Field label="From">
              <select
                className="df-select"
                value={renameFrom}
                onChange={(e) => setRenameFrom(e.target.value)}
              >
                {schema.map((s) => (
                  <option key={s.name}>{s.name}</option>
                ))}
              </select>
            </Field>
            <Field label="To">
              <input
                className="df-input"
                value={renameTo}
                onChange={(e) => setRenameTo(e.target.value)}
              />
            </Field>
          </>
        )}

        {(
          [
            "drop-columns",
            "remove-duplicates",
            "sort",
            "trim-whitespace",
            "standardize-case",
          ] as TransformKey[]
        ).includes(transform) && (
          <Field label={transform === "sort" ? "Sort by" : "Columns"}>
            <ColumnsMultiPicker
              schema={schema}
              value={columnsList}
              onChange={setColumnsList}
            />
          </Field>
        )}

        {transform === "sort" && (
          <Field label="Direction">
            <label className="text-xs text-df-text-dim flex items-center gap-2">
              <input
                type="checkbox"
                checked={descending}
                onChange={(e) => setDescending(e.target.checked)}
              />
              descending
            </label>
          </Field>
        )}

        {transform === "standardize-case" && (
          <Field label="Style">
            <select
              className="df-select"
              value={caseStyle}
              onChange={(e) => setCaseStyle(e.target.value as "upper" | "lower" | "title")}
            >
              <option value="upper">UPPER</option>
              <option value="lower">lower</option>
              <option value="title">Title</option>
            </select>
          </Field>
        )}

        <div className="flex items-center gap-2 ml-auto">
          {error && <span className="text-xs text-rose-400">{error}</span>}
          <button className="df-btn-primary" onClick={apply} disabled={busy}>
            {busy ? "Applying…" : "Apply"}
          </button>
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-[10px] uppercase tracking-widest text-df-text-dim">{label}</span>
      {children}
    </div>
  );
}

function ColumnsMultiPicker({
  schema,
  value,
  onChange,
}: {
  schema: ColumnSchema[];
  value: string[];
  onChange: (v: string[]) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1 max-w-md">
      {schema.map((s) => {
        const active = value.includes(s.name);
        return (
          <button
            key={s.name}
            onClick={() =>
              onChange(active ? value.filter((c) => c !== s.name) : [...value, s.name])
            }
            className={
              "px-2 py-0.5 text-[11px] rounded border " +
              (active
                ? "bg-df-accent/20 border-df-accent text-df-accent"
                : "bg-df-bg border-df-line text-df-text-dim hover:text-df-text")
            }
          >
            {s.name}
          </button>
        );
      })}
    </div>
  );
}

function labelOf(t: TransformKey): string {
  return t.replace(/-/g, " ");
}

function coerce(s: string): unknown {
  if (s === "") return null;
  if (s === "true") return true;
  if (s === "false") return false;
  const n = Number(s);
  return Number.isFinite(n) && s.trim() !== "" ? n : s;
}
