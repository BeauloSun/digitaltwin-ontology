import type { ColumnSchema, FileMeta } from "../services/api";

interface Props {
  file: FileMeta | null;
  schema: ColumnSchema[];
  rowsShown: number;
}

export function StatusBar({ file, schema, rowsShown }: Props) {
  if (!file) {
    return (
      <div className="h-7 px-4 flex items-center text-[11px] text-df-text-dim border-t border-df-line bg-df-bg">
        ready
      </div>
    );
  }
  const totalNulls = schema.reduce((acc, c) => acc + c.null_count, 0);
  return (
    <div className="h-7 px-4 flex items-center justify-between text-[11px] text-df-text-dim border-t border-df-line bg-df-bg font-mono">
      <span>
        <span className="text-df-text">{file.original_name}</span> ·{" "}
        {file.row_count.toLocaleString()} rows × {file.column_count} cols
      </span>
      <span>
        showing {rowsShown} · {totalNulls.toLocaleString()} nulls ·{" "}
        {(file.size_bytes / 1024).toFixed(1)} KB
      </span>
    </div>
  );
}
