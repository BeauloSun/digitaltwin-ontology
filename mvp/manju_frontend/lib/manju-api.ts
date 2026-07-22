import type {
  ApiErrorResponse,
  CreateEntityInput,
  CreateConnectionInput,
  CreateConnectionTypeInput,
  CreateProjectInput,
  CreateTopicInput,
  CreateTopicTemplateInput,
  DefinitionDetailResponse,
  ConnectionWriteResponse,
  ConnectionTypeListOptions,
  ConnectionTypePageResponse,
  ConnectionTypeStructureCatalogResponse,
  DeleteConnectionResponse,
  DomainResponse,
  EntityDetailResponse,
  FindViewBindingsOptions,
  HealthResponse,
  ResourceListOptions,
  ResourcePageResponse,
  ResourceResponse,
  ResourceSearchResponse,
  ReplaceConnectionInput,
  ReplaceConnectionResponse,
  TopicEntityPageResponse,
  TopicDetailResponse,
  UpdateEntityPropertiesInput,
  ViewBindingPageResponse,
  DomainGraphResponse,
} from "./manju-types";

const API_BASE = "/api/manju";

export interface ManjuRequestOptions {
  signal?: AbortSignal;
}

export class ManjuApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, error: ApiErrorResponse["error"]) {
    super(error.message);
    this.name = "ManjuApiError";
    this.status = status;
    this.code = error.code;
    this.details = error.details;
  }
}

export const manjuApi = {
  health(options?: ManjuRequestOptions): Promise<HealthResponse> {
    return requestJson("/health", { signal: options?.signal });
  },

  listResources(
    filters: ResourceListOptions = {},
    options?: ManjuRequestOptions,
  ): Promise<ResourcePageResponse> {
    const query = new URLSearchParams();
    for (const resourceType of filters.resourceTypes ?? []) {
      query.append("resource_type", resourceType);
    }
    for (const status of filters.status ?? []) {
      query.append("status", status);
    }
    if (filters.cursor !== undefined) query.set("cursor", filters.cursor);
    if (filters.limit !== undefined) query.set("limit", String(filters.limit));
    return requestJson(withQuery("/resources", query), {
      signal: options?.signal,
    });
  },

  getResource(
    resourceId: string,
    options?: ManjuRequestOptions,
  ): Promise<ResourceResponse> {
    return requestJson(`/resources/${segment(resourceId)}`, {
      signal: options?.signal,
    });
  },

  searchResources(
    queryText: string,
    filters: {
      resourceTypes?: ResourceResponse["resource_type"][];
      scopeResourceId?: string;
      limit?: number;
    } = {},
    options?: ManjuRequestOptions,
  ): Promise<ResourceSearchResponse> {
    const query = new URLSearchParams({ q: queryText });
    for (const resourceType of filters.resourceTypes ?? []) {
      query.append("resource_type", resourceType);
    }
    if (filters.scopeResourceId !== undefined) {
      query.set("scope_resource_id", filters.scopeResourceId);
    }
    if (filters.limit !== undefined) query.set("limit", String(filters.limit));
    return requestJson(withQuery("/search/resources", query), {
      signal: options?.signal,
    });
  },

  createTopicTemplate(
    input: CreateTopicTemplateInput,
    options?: ManjuRequestOptions,
  ): Promise<DefinitionDetailResponse> {
    return requestJson("/topic-templates", mutation("POST", input, options));
  },

  createConnectionType(
    input: CreateConnectionTypeInput,
    options?: ManjuRequestOptions,
  ): Promise<DefinitionDetailResponse> {
    return requestJson("/connection-types", mutation("POST", input, options));
  },

  listConnectionTypes(
    filters: ConnectionTypeListOptions = {},
    options?: ManjuRequestOptions,
  ): Promise<ConnectionTypePageResponse> {
    const query = new URLSearchParams();
    if (filters.cursor !== undefined) query.set("cursor", filters.cursor);
    if (filters.limit !== undefined) query.set("limit", String(filters.limit));
    return requestJson(withQuery("/connection-types", query), {
      signal: options?.signal,
    });
  },

  listConnectionTypeStructures(
    options?: ManjuRequestOptions,
  ): Promise<ConnectionTypeStructureCatalogResponse> {
    return requestJson("/connection-type-structures", {
      signal: options?.signal,
    });
  },

  createConnection(
    input: CreateConnectionInput,
    options?: ManjuRequestOptions,
  ): Promise<ConnectionWriteResponse> {
    return requestJson("/connections", mutation("POST", input, options));
  },

  deleteConnection(
    input: CreateConnectionInput,
    options?: ManjuRequestOptions,
  ): Promise<DeleteConnectionResponse> {
    return requestJson("/connections", mutation("DELETE", input, options));
  },

  replaceConnection(
    input: ReplaceConnectionInput,
    options?: ManjuRequestOptions,
  ): Promise<ReplaceConnectionResponse> {
    return requestJson("/connections", mutation("PUT", input, options));
  },

  createProject(
    input: CreateProjectInput,
    options?: ManjuRequestOptions,
  ): Promise<DomainResponse> {
    return requestJson("/projects", mutation("POST", input, options));
  },

  createTopic(
    input: CreateTopicInput,
    options?: ManjuRequestOptions,
  ): Promise<TopicDetailResponse> {
    return requestJson("/topics", mutation("POST", input, options));
  },

  getTopicDetail(
    resourceId: string,
    options?: ManjuRequestOptions,
  ): Promise<TopicDetailResponse> {
    return requestJson(`/topics/${segment(resourceId)}`, {
      signal: options?.signal,
    });
  },

  listTopicEntities(
    resourceId: string,
    filters: { cursor?: string; limit?: number } = {},
    options?: ManjuRequestOptions,
  ): Promise<TopicEntityPageResponse> {
    const query = new URLSearchParams();
    if (filters.cursor !== undefined) query.set("cursor", filters.cursor);
    if (filters.limit !== undefined) query.set("limit", String(filters.limit));
    return requestJson(withQuery(`/topics/${segment(resourceId)}/entities`, query), {
      signal: options?.signal,
    });
  },

  getDomainGraph(
    resourceId: string,
    filters: { limit?: number } = {},
    options?: ManjuRequestOptions,
  ): Promise<DomainGraphResponse> {
    const query = new URLSearchParams();
    if (filters.limit !== undefined) query.set("limit", String(filters.limit));
    return requestJson(withQuery(`/domains/${segment(resourceId)}/graph`, query), {
      signal: options?.signal,
    });
  },

  createEntity(
    input: CreateEntityInput,
    options?: ManjuRequestOptions,
  ): Promise<DomainResponse> {
    return requestJson("/entities", mutation("POST", input, options));
  },

  getEntityDetail(
    resourceId: string,
    options?: ManjuRequestOptions,
  ): Promise<EntityDetailResponse> {
    return requestJson(`/entities/${segment(resourceId)}`, {
      signal: options?.signal,
    });
  },

  updateEntityProperties(
    resourceId: string,
    input: UpdateEntityPropertiesInput,
    options?: ManjuRequestOptions,
  ): Promise<DomainResponse> {
    return requestJson(
      `/entities/${segment(resourceId)}/properties`,
      mutation("PATCH", input, options),
    );
  },

  getDefinition(
    resourceId: string,
    version?: number,
    options?: ManjuRequestOptions,
  ): Promise<DefinitionDetailResponse> {
    const query = new URLSearchParams();
    if (version !== undefined) query.set("version", String(version));
    return requestJson(
      withQuery(`/definitions/${segment(resourceId)}`, query),
      { signal: options?.signal },
    );
  },

  findViewBindings(
    filters: FindViewBindingsOptions,
    options?: ManjuRequestOptions,
  ): Promise<ViewBindingPageResponse> {
    if (filters.targetResourceIds.length === 0) {
      throw new TypeError("targetResourceIds must contain at least one Resource ID");
    }
    const query = new URLSearchParams();
    for (const resourceId of filters.targetResourceIds) {
      query.append("target_resource_id", resourceId);
    }
    if (filters.surface !== undefined) query.set("surface", filters.surface);
    return requestJson(withQuery("/view-bindings", query), {
      signal: options?.signal,
    });
  },
} as const;

interface JsonRequestInit extends RequestInit {
  body?: string;
}

function mutation(
  method: "POST" | "PATCH" | "PUT" | "DELETE",
  body: unknown,
  options?: ManjuRequestOptions,
): JsonRequestInit {
  return {
    method,
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal: options?.signal,
  };
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      accept: "application/json",
      ...headersToObject(init.headers),
    },
  });
  const payload = await parseJson(response);
  if (!response.ok) {
    throw new ManjuApiError(response.status, toApiError(payload, response.status));
  }
  return payload as T;
}

async function parseJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    if (response.ok) {
      throw new ManjuApiError(response.status, {
        code: "invalid_response",
        message: "The Manju API returned an invalid JSON response.",
        details: {},
      });
    }
    return null;
  }
}

function toApiError(payload: unknown, status: number): ApiErrorResponse["error"] {
  if (isRecord(payload) && isRecord(payload.error)) {
    const { error } = payload;
    if (typeof error.code === "string" && typeof error.message === "string") {
      return {
        code: error.code,
        message: error.message,
        details: isRecord(error.details) ? error.details : {},
      };
    }
  }
  return {
    code: "http_error",
    message: `The Manju API request failed with status ${status}.`,
    details: {},
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function headersToObject(headers: HeadersInit | undefined): Record<string, string> {
  return Object.fromEntries(new Headers(headers).entries());
}

function withQuery(path: string, query: URLSearchParams): string {
  const encoded = query.toString();
  return encoded ? `${path}?${encoded}` : path;
}

function segment(value: string): string {
  return encodeURIComponent(value);
}
