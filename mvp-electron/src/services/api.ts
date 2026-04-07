/**
 * Thin typed client for the DataForge backend.
 *
 * In Electron, the backend URL is provided by the preload bridge. When the
 * page is loaded in a normal browser (e.g. `vite dev`) we fall back to the
 * documented default at http://localhost:8787.
 */

export interface FileMeta {
  file_id: string;
  key: string;
  original_name: string;
  uploaded_at: string;
  row_count: number;
  column_count: number;
  size_bytes: number;
  modified_at?: string;
}

export interface ColumnSchema {
  name: string;
  dtype: string;
  null_count: number;
  n_unique: number | null;
  sample: Array<string | number | boolean | null>;
}

export interface PreviewResponse {
  file_id: string;
  row_count: number;
  column_count: number;
  rows: Array<Record<string, unknown>>;
  schema: ColumnSchema[];
}

export interface UploadResponse {
  file: FileMeta;
  preview: Array<Record<string, unknown>>;
  schema: ColumnSchema[];
}

export interface TransformResponse {
  file: FileMeta;
  preview: Array<Record<string, unknown>>;
  schema: ColumnSchema[];
  stats: {
    rows_before: number;
    rows_after: number;
    columns_before: string[];
    columns_after: string[];
  };
}

const FALLBACK_URL = "http://localhost:8787";

let cachedBaseUrl: string | null = null;

async function baseUrl(): Promise<string> {
  if (cachedBaseUrl) return cachedBaseUrl;
  let resolved = FALLBACK_URL;
  if (typeof window !== "undefined" && window.dataforge?.backendUrl) {
    resolved = await window.dataforge.backendUrl();
  }
  cachedBaseUrl = resolved;
  return resolved;
}

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const root = await baseUrl();
  const res = await fetch(`${root}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    let detail: unknown = null;
    try {
      detail = await res.json();
    } catch {
      /* ignore */
    }
    throw new Error(
      `${res.status} ${res.statusText}: ${JSON.stringify(detail) || "(no body)"}`,
    );
  }
  return (await res.json()) as T;
}

export const api = {
  async health(): Promise<{ status: string }> {
    return jsonFetch("/health");
  },

  async listFiles(): Promise<{ files: FileMeta[] }> {
    return jsonFetch("/api/files");
  },

  async upload(file: File): Promise<UploadResponse> {
    const root = await baseUrl();
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${root}/api/files/upload`, { method: "POST", body: fd });
    if (!res.ok) throw new Error(`Upload failed: ${res.status}`);
    return (await res.json()) as UploadResponse;
  },

  async preview(fileId: string, limit = 100, offset = 0): Promise<PreviewResponse> {
    return jsonFetch(`/api/files/${fileId}/preview?limit=${limit}&offset=${offset}`);
  },

  async deleteFile(fileId: string): Promise<{ deleted: string }> {
    return jsonFetch(`/api/files/${fileId}`, { method: "DELETE" });
  },

  // -------- transforms --------
  async fillNulls(
    fileId: string,
    column: string,
    strategy: string,
    constant?: unknown,
  ): Promise<TransformResponse> {
    return jsonFetch("/api/transform/fill-nulls", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, column, strategy, constant }),
    });
  },
  async removeDuplicates(fileId: string, subset?: string[]): Promise<TransformResponse> {
    return jsonFetch("/api/transform/remove-duplicates", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, subset: subset ?? null }),
    });
  },
  async dropColumns(fileId: string, columns: string[]): Promise<TransformResponse> {
    return jsonFetch("/api/transform/drop-columns", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, columns }),
    });
  },
  async renameColumns(fileId: string, mapping: Record<string, string>): Promise<TransformResponse> {
    return jsonFetch("/api/transform/rename-columns", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, mapping }),
    });
  },
  async castTypes(fileId: string, casts: Record<string, string>): Promise<TransformResponse> {
    return jsonFetch("/api/transform/cast-types", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, casts }),
    });
  },
  async filterRows(
    fileId: string,
    column: string,
    op: string,
    value: unknown,
  ): Promise<TransformResponse> {
    return jsonFetch("/api/transform/filter-rows", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, column, op, value }),
    });
  },
  async sort(fileId: string, by: string[], descending: boolean): Promise<TransformResponse> {
    return jsonFetch("/api/transform/sort", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, by, descending }),
    });
  },
  async trimWhitespace(fileId: string, columns?: string[]): Promise<TransformResponse> {
    return jsonFetch("/api/transform/trim-whitespace", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, columns: columns ?? null }),
    });
  },
  async standardizeCase(
    fileId: string,
    columns: string[],
    style: "upper" | "lower" | "title",
  ): Promise<TransformResponse> {
    return jsonFetch("/api/transform/standardize-case", {
      method: "POST",
      body: JSON.stringify({ file_id: fileId, columns, style }),
    });
  },
};
