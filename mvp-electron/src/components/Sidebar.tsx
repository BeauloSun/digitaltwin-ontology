import clsx from "clsx";
import type { FileMeta } from "../services/api";

export type TransformKey =
  | "fill-nulls"
  | "remove-duplicates"
  | "drop-columns"
  | "rename-columns"
  | "cast-types"
  | "filter-rows"
  | "sort"
  | "trim-whitespace"
  | "standardize-case";

interface Props {
  files: FileMeta[];
  activeFileId: string | null;
  activeTransform: TransformKey | null;
  onSelectFile: (id: string) => void;
  onDeleteFile: (id: string) => void;
  onPickUpload: () => void;
  onSelectTransform: (key: TransformKey) => void;
}

const TRANSFORMS: { key: TransformKey; label: string }[] = [
  { key: "fill-nulls", label: "Fill Nulls" },
  { key: "remove-duplicates", label: "Remove Duplicates" },
  { key: "drop-columns", label: "Drop Columns" },
  { key: "rename-columns", label: "Rename Columns" },
  { key: "cast-types", label: "Cast Types" },
  { key: "filter-rows", label: "Filter Rows" },
  { key: "sort", label: "Sort" },
  { key: "trim-whitespace", label: "Trim Whitespace" },
  { key: "standardize-case", label: "Standardize Case" },
];

export function Sidebar({
  files,
  activeFileId,
  activeTransform,
  onSelectFile,
  onDeleteFile,
  onPickUpload,
  onSelectTransform,
}: Props) {
  return (
    <aside className="w-60 shrink-0 border-r border-df-line bg-df-bg flex flex-col">
      <div className="px-4 py-3 border-b border-df-line">
        <div className="text-[10px] uppercase tracking-widest text-df-text-dim mb-2">Files</div>
        <button className="df-btn-primary w-full" onClick={onPickUpload}>
          + Upload File
        </button>
      </div>

      <div className="flex-1 overflow-y-auto df-scroll">
        {files.length === 0 && (
          <div className="px-4 py-3 text-xs text-df-text-dim">No files yet. Drag a CSV here.</div>
        )}
        {files.map((f) => (
          <div
            key={f.file_id}
            className={clsx(
              "group px-3 py-2 mx-2 my-1 rounded cursor-pointer flex items-start gap-2",
              activeFileId === f.file_id
                ? "bg-df-bg-3 border border-df-accent/40"
                : "hover:bg-df-bg-2 border border-transparent",
            )}
            onClick={() => onSelectFile(f.file_id)}
          >
            <span className="text-df-accent mt-0.5">▤</span>
            <div className="flex-1 min-w-0">
              <div className="text-xs truncate">{f.original_name}</div>
              <div className="text-[10px] text-df-text-dim">
                {f.row_count.toLocaleString()} × {f.column_count}
              </div>
            </div>
            <button
              className="opacity-0 group-hover:opacity-100 text-df-text-dim hover:text-rose-400 text-xs"
              onClick={(e) => {
                e.stopPropagation();
                onDeleteFile(f.file_id);
              }}
              title="Delete"
            >
              ✕
            </button>
          </div>
        ))}
      </div>

      <div className="border-t border-df-line">
        <div className="px-4 pt-3 pb-1 text-[10px] uppercase tracking-widest text-df-text-dim">
          Transforms
        </div>
        <div className="pb-3 max-h-[40vh] overflow-y-auto df-scroll">
          {TRANSFORMS.map((t) => (
            <button
              key={t.key}
              disabled={!activeFileId}
              onClick={() => onSelectTransform(t.key)}
              className={clsx(
                "w-full text-left px-4 py-1.5 text-xs",
                "disabled:opacity-30 disabled:cursor-not-allowed",
                activeTransform === t.key
                  ? "bg-df-accent/10 text-df-accent border-l-2 border-df-accent"
                  : "hover:bg-df-bg-2 text-df-text border-l-2 border-transparent",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>
    </aside>
  );
}
