import { useMemo } from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
  type ColumnDef,
} from "@tanstack/react-table";
import clsx from "clsx";
import type { ColumnSchema } from "../services/api";

interface Props {
  rows: Array<Record<string, unknown>>;
  schema: ColumnSchema[];
  onColumnHeaderClick?: (col: ColumnSchema) => void;
  highlightedColumn?: string | null;
}

export function DataGrid({ rows, schema, onColumnHeaderClick, highlightedColumn }: Props) {
  const columns = useMemo<ColumnDef<Record<string, unknown>>[]>(
    () =>
      schema.map((col) => ({
        accessorKey: col.name,
        header: () => (
          <button
            className="text-left w-full"
            onClick={() => onColumnHeaderClick?.(col)}
            title={`${col.dtype} · ${col.null_count} nulls · ${col.n_unique ?? "?"} unique`}
          >
            <div className="text-xs font-semibold text-df-text">{col.name}</div>
            <div className="text-[10px] text-df-text-dim font-mono">
              {col.dtype}
              {col.null_count > 0 && (
                <span className="ml-1 text-df-warn">· {col.null_count} null</span>
              )}
            </div>
          </button>
        ),
        cell: (info) => {
          const v = info.getValue();
          if (v === null || v === undefined || v === "") {
            return <span className="df-cell-null">NULL</span>;
          }
          return <span className="font-mono text-xs">{String(v)}</span>;
        },
      })),
    [schema, onColumnHeaderClick],
  );

  const table = useReactTable({
    data: rows,
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  if (rows.length === 0) {
    return (
      <div className="flex-1 flex items-center justify-center text-df-text-dim text-sm">
        No data to preview
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-auto df-scroll">
      <table className="min-w-full border-separate border-spacing-0">
        <thead className="sticky top-0 z-10 bg-df-bg-2">
          {table.getHeaderGroups().map((hg) => (
            <tr key={hg.id}>
              {hg.headers.map((h) => (
                <th
                  key={h.id}
                  className={clsx(
                    "border-b border-df-line px-3 py-2 text-left",
                    highlightedColumn === h.column.id && "bg-df-accent/10",
                  )}
                >
                  {flexRender(h.column.columnDef.header, h.getContext())}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row, i) => (
            <tr
              key={row.id}
              className={clsx(i % 2 === 0 ? "bg-df-bg" : "bg-df-bg-2/40", "hover:bg-df-bg-3")}
            >
              {row.getVisibleCells().map((cell) => (
                <td
                  key={cell.id}
                  className={clsx(
                    "border-b border-df-line/40 px-3 py-1.5 whitespace-nowrap",
                    highlightedColumn === cell.column.id && "bg-df-accent/5",
                  )}
                >
                  {flexRender(cell.column.columnDef.cell, cell.getContext())}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
