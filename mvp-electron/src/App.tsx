import { useCallback, useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { TitleBar } from "./components/TitleBar";
import { Sidebar, type TransformKey } from "./components/Sidebar";
import { DataGrid } from "./components/DataGrid";
import { TransformPanel } from "./components/TransformPanel";
import { StatusBar } from "./components/StatusBar";
import { useBackendHealth } from "./hooks/useBackendHealth";
import {
  api,
  type ColumnSchema,
  type FileMeta,
  type TransformResponse,
} from "./services/api";

export default function App() {
  const status = useBackendHealth();
  const [files, setFiles] = useState<FileMeta[]>([]);
  const [activeFileId, setActiveFileId] = useState<string | null>(null);
  const [activeFile, setActiveFile] = useState<FileMeta | null>(null);
  const [rows, setRows] = useState<Array<Record<string, unknown>>>([]);
  const [schema, setSchema] = useState<ColumnSchema[]>([]);
  const [activeTransform, setActiveTransform] = useState<TransformKey | null>(null);
  const [highlightedColumn, setHighlightedColumn] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // ----- file list refresh -----
  const refreshFiles = useCallback(async () => {
    try {
      const r = await api.listFiles();
      setFiles(r.files);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    if (status === "ok") refreshFiles();
  }, [status, refreshFiles]);

  // ----- file selection -----
  const selectFile = useCallback(async (fileId: string) => {
    setActiveFileId(fileId);
    setActiveTransform(null);
    try {
      const r = await api.preview(fileId, 200);
      setRows(r.rows);
      setSchema(r.schema);
      setActiveFile({
        file_id: r.file_id,
        key: "",
        original_name: "",
        uploaded_at: "",
        row_count: r.row_count,
        column_count: r.column_count,
        size_bytes: 0,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  // sync activeFile metadata from list
  useEffect(() => {
    if (!activeFileId) return;
    const meta = files.find((f) => f.file_id === activeFileId);
    if (meta) setActiveFile(meta);
  }, [files, activeFileId]);

  // ----- upload -----
  const handleUpload = useCallback(
    async (file: File) => {
      try {
        setError(null);
        const r = await api.upload(file);
        await refreshFiles();
        setActiveFileId(r.file.file_id);
        setRows(r.preview);
        setSchema(r.schema);
        setActiveFile(r.file);
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    },
    [refreshFiles],
  );

  const onPickUpload = () => fileInputRef.current?.click();

  // ----- delete -----
  const onDeleteFile = async (id: string) => {
    try {
      await api.deleteFile(id);
      if (activeFileId === id) {
        setActiveFileId(null);
        setActiveFile(null);
        setRows([]);
        setSchema([]);
      }
      await refreshFiles();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  // ----- transform applied -----
  const onTransformApplied = useCallback((resp: TransformResponse) => {
    setRows(resp.preview);
    setSchema(resp.schema);
    setActiveFile(resp.file);
  }, []);

  // ----- drag & drop -----
  useEffect(() => {
    const onDragOver = (e: DragEvent) => {
      e.preventDefault();
      setDragOver(true);
    };
    const onDragLeave = (e: DragEvent) => {
      if ((e as DragEvent).relatedTarget === null) setDragOver(false);
    };
    const onDrop = (e: DragEvent) => {
      e.preventDefault();
      setDragOver(false);
      const f = e.dataTransfer?.files?.[0];
      if (f) handleUpload(f);
    };
    window.addEventListener("dragover", onDragOver);
    window.addEventListener("dragleave", onDragLeave);
    window.addEventListener("drop", onDrop);
    return () => {
      window.removeEventListener("dragover", onDragOver);
      window.removeEventListener("dragleave", onDragLeave);
      window.removeEventListener("drop", onDrop);
    };
  }, [handleUpload]);

  return (
    <div className="h-full flex flex-col bg-df-bg text-df-text">
      <TitleBar status={status} />

      <div className="flex flex-1 min-h-0">
        <Sidebar
          files={files}
          activeFileId={activeFileId}
          activeTransform={activeTransform}
          onSelectFile={selectFile}
          onDeleteFile={onDeleteFile}
          onPickUpload={onPickUpload}
          onSelectTransform={setActiveTransform}
        />

        <main
          className={clsx(
            "flex-1 flex flex-col min-w-0 relative",
            dragOver && "ring-2 ring-df-accent ring-inset",
          )}
        >
          {error && (
            <div className="bg-rose-900/40 border-b border-rose-500/40 text-rose-200 text-xs px-4 py-2 flex justify-between">
              <span>{error}</span>
              <button onClick={() => setError(null)}>✕</button>
            </div>
          )}

          {!activeFileId && (
            <div className="flex-1 flex flex-col items-center justify-center text-df-text-dim gap-3">
              <div className="text-5xl">▤</div>
              <div className="text-sm">
                {dragOver ? "Drop file to upload" : "Drag a CSV/Parquet/JSON/Excel file here"}
              </div>
              <button className="df-btn-primary mt-2" onClick={onPickUpload}>
                or click to browse
              </button>
            </div>
          )}

          {activeFileId && (
            <DataGrid
              rows={rows}
              schema={schema}
              highlightedColumn={highlightedColumn}
              onColumnHeaderClick={(c) =>
                setHighlightedColumn((prev) => (prev === c.name ? null : c.name))
              }
            />
          )}

          {activeFileId && activeTransform && (
            <TransformPanel
              fileId={activeFileId}
              schema={schema}
              transform={activeTransform}
              onApplied={onTransformApplied}
              onClose={() => setActiveTransform(null)}
            />
          )}

          <StatusBar file={activeFile} schema={schema} rowsShown={rows.length} />
        </main>
      </div>

      <input
        ref={fileInputRef}
        type="file"
        accept=".csv,.tsv,.parquet,.pq,.xlsx,.xls,.json,.ndjson"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) handleUpload(f);
          e.target.value = "";
        }}
      />
    </div>
  );
}
