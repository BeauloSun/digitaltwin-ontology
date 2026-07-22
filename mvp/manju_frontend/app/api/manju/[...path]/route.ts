const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";
const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "authorization",
  "content-type",
  "if-match",
  "x-request-id",
] as const;
const FORWARDED_RESPONSE_HEADERS = [
  "cache-control",
  "content-language",
  "content-type",
  "etag",
  "last-modified",
  "retry-after",
  "x-request-id",
] as const;

type SupportedMethod = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
type RouteContext = { params: Promise<{ path: string[] }> };

export async function GET(request: Request, context: RouteContext) {
  return proxyToManju(request, context, "GET");
}

export async function POST(request: Request, context: RouteContext) {
  return proxyToManju(request, context, "POST");
}

export async function PATCH(request: Request, context: RouteContext) {
  return proxyToManju(request, context, "PATCH");
}

export async function PUT(request: Request, context: RouteContext) {
  return proxyToManju(request, context, "PUT");
}

export async function DELETE(request: Request, context: RouteContext) {
  return proxyToManju(request, context, "DELETE");
}

async function proxyToManju(
  request: Request,
  context: RouteContext,
  method: SupportedMethod,
): Promise<Response> {
  const { path } = await context.params;
  if (!isAllowedRoute(method, path) || !hasSafeSegments(path)) {
    return proxyError(404, "route_not_found", "The Manju API route was not found.");
  }

  let upstreamUrl: URL;
  try {
    upstreamUrl = buildUpstreamUrl(path, new URL(request.url).search);
  } catch {
    return backendUnavailable();
  }

  const headers = selectHeaders(request.headers, FORWARDED_REQUEST_HEADERS);
  let body: ArrayBuffer | undefined;
  if (method !== "GET") {
    const requestBody = await request.arrayBuffer();
    body = requestBody.byteLength > 0 ? requestBody : undefined;
  }

  try {
    const upstream = await fetch(upstreamUrl, {
      method,
      headers,
      body,
      signal: request.signal,
      cache: "no-store",
      redirect: "manual",
    });
    const responseHeaders = selectHeaders(
      upstream.headers,
      FORWARDED_RESPONSE_HEADERS,
    );
    responseHeaders.set("x-content-type-options", "nosniff");
    return new Response(upstream.body, {
      status: upstream.status,
      statusText: upstream.statusText,
      headers: responseHeaders,
    });
  } catch {
    return backendUnavailable();
  }
}

function buildUpstreamUrl(path: string[], search: string): URL {
  const configured = process.env.MANJU_BACKEND_URL?.trim() || DEFAULT_BACKEND_URL;
  const upstream = new URL(configured);
  if (upstream.protocol !== "http:" && upstream.protocol !== "https:") {
    throw new Error("MANJU_BACKEND_URL must use HTTP or HTTPS");
  }

  const basePath = upstream.pathname.replace(/\/+$/, "");
  const apiPath =
    path.length === 1 && path[0] === "health"
      ? "/health"
      : `/api/v1/${path.map(encodeURIComponent).join("/")}`;
  upstream.pathname = `${basePath}${apiPath}`;
  upstream.search = search;
  upstream.hash = "";
  return upstream;
}

function isAllowedRoute(method: SupportedMethod, path: string[]): boolean {
  if (method === "GET") {
    return (
      matches(path, "health") ||
      matches(path, "resources") ||
      matches(path, "resources", "*") ||
      matches(path, "search", "resources") ||
      matches(path, "connection-types") ||
      matches(path, "connection-type-structures") ||
      matches(path, "definitions", "*") ||
      matches(path, "entities", "*") ||
      matches(path, "topics", "*") ||
      matches(path, "topics", "*", "entities") ||
      matches(path, "domains", "*", "graph") ||
      matches(path, "view-bindings")
    );
  }
  if (method === "POST") {
    return [
      "topic-templates",
      "connection-types",
      "connections",
      "projects",
      "topics",
      "entities",
    ].some(
      (resource) => matches(path, resource),
    );
  }
  if (method === "PATCH") {
    return matches(path, "entities", "*", "properties");
  }
  if (method === "DELETE") return matches(path, "connections");
  return matches(path, "connections");
}

function matches(path: string[], ...pattern: string[]): boolean {
  return (
    path.length === pattern.length &&
    pattern.every((segment, index) => segment === "*" || segment === path[index])
  );
}

function hasSafeSegments(path: string[]): boolean {
  return path.every(
    (segment) => segment.length > 0 && segment !== "." && segment !== "..",
  );
}

function selectHeaders(
  source: Headers,
  names: readonly string[],
): Headers {
  const selected = new Headers();
  for (const name of names) {
    const value = source.get(name);
    if (value !== null) selected.set(name, value);
  }
  return selected;
}

function backendUnavailable(): Response {
  return proxyError(
    503,
    "backend_unavailable",
    "The Manju backend is unavailable.",
  );
}

function proxyError(status: number, code: string, message: string): Response {
  return Response.json(
    { error: { code, message, details: {} } },
    {
      status,
      headers: {
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
      },
    },
  );
}
