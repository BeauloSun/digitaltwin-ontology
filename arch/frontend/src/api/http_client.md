# REST HTTP 客户端

> 对应未来文件：`frontend/src/api/http_client.ts`

## 职责

- 实现 REST-first 的 JSON 与受控 binary streaming 统一传输层。
- 注入 base URL、认证凭证、request id、Accept 和 Content-Type。
- 统一解析成功响应与 API 错误。
- 支持 AbortSignal；仅对安全、幂等请求采用受控重试。

## 数据结构 / Props

    interface HttpClientOptions {
      baseUrl: string;
      credentials?: RequestCredentials;
      getAccessToken?: () => Promise<string | undefined>;
    }

    interface RequestOptions {
      signal?: AbortSignal;
      headers?: Record<string, string>;
      idempotencyKey?: string;
      ifMatch?: string;
    }

    interface ApiError {
      code: string;
      title: string;
      detail?: string;
      status: number;
      requestId?: string;
      operationId?: string;
      retryable?: boolean;
      draftId?: string;
      reasonCode?: string;
      fieldErrors?: Array<{ pointer?: string; code: string; message: string }>;
    }

    interface ApiResponse<T> {
      data: T;
      status: number;
      headers: Headers;
      etag?: string;
      location?: string;
      retryAfter?: string;
      requestId?: string;
    }

    type BinaryRequestBody = Blob | ArrayBuffer | ReadableStream<Uint8Array>;

    interface BinaryResponse {
      body: ReadableStream<Uint8Array>;
      status: number;
      headers: Headers;
      contentLength?: number;
      contentRange?: string;
      etag?: string;
    }

## 公开接口

- createHttpClient(options): HttpClient
- HttpClient.requestJson<T>(method, path, body?, options?): Promise<ApiResponse<T>>
- HttpClient.upload<T>(path, body: BinaryRequestBody, options): Promise<ApiResponse<T>>
- HttpClient.download(path, options & { range?: string }): Promise<BinaryResponse>
- isApiError(value): value is ApiError
- ApiError

公开的 generic request 主要供生成 client 使用，不鼓励 UI 组件直接调用。

## 内部接口

- buildUrl()
- buildHeaders()
- parseResponse()
- normalizeApiError()
- shouldRetry()

## 依赖允许 / 禁止

允许：

- 浏览器 fetch、AbortController、Web Crypto 的 request id
- 认证 credential provider

禁止：

- 导入 React 或页面组件。
- 根据 Topic、Entity 或 Action 名修改请求。
- 自动重试非幂等 mutation。
- 吞掉 403、409、422 或治理阻止原因。
- 连接 MongoDB、MinIO 或任意数据库 SDK。

## 主要流程

1. 生成同源或受控 base URL。
2. 注入认证和 request id。
3. JSON endpoint 序列化 JSON body；upload endpoint 保留 binary/stream body 并设置 `application/octet-stream`，不得 JSON 化或完整缓冲。
4. 执行请求并尊重 AbortSignal。
5. 按状态和 Content-Type 解析；JSON response 保留 ETag、Location、Retry-After 与 request ID，binary response 返回 stream、Range headers 和 metadata。
6. 所有 `2xx`（包括 202）都返回 `ApiResponse`；非成功响应才转换成 ApiError。

## 错误 / 状态

- Abort 与网络失败必须区分。
- 401、403、404、409、422、429 和 5xx 保留状态码。
- 错误正文解析失败时返回安全的 fallback，不暴露 HTML 或堆栈。
- 正式 mutation 必须携带 OpenAPI 规定的 idempotency key；版本化 mutation 同时携带 `If-Match`。只有复用同一 key/body hash 时才允许网络级重试。
- `normalizeApiError` 白名单保留 ProblemDetails 的 `operation_id/retryable/draft_id/reason_code`，供 durable operation failure、approval manual-review 与 prior-operation conflict 展示；不接受任意 additional properties。若 schema 是 `OperationFailureProblemDetails`，operation ID 与 retryable 缺失属于 contract mismatch，不能退化成无上下文字符串。
- status-discriminated Graph client 必须从 `ApiResponse.location` 取得 202 polling URL，不自行拼接 operation route。
- OpenAPI 标记 Location 必需的 202 若缺失该 header，生成 client 报告 contract mismatch；transport 不猜测或补造 URL。

## 非目标

- 查询缓存。
- SSE 或 WebSocket。
- 业务错误翻译。
- 权限判断。
- 乐观更新。

## TODO

- 与 OpenAPI `ProblemDetails` 和 field error schema 保持生成/解析一致。
- 明确 CSRF、cookie 和 CORS 策略。
- 明确超时由 fetch 包装层还是调用方控制。
- 明确哪些非正式、无副作用 POST（例如 preview/validate）可以不携带 idempotency key。
