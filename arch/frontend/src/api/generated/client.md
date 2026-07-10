# OpenAPI 生成客户端

> 对应未来文件：`frontend/src/api/generated/client.ts`

## 职责

- 从后端 OpenAPI / JSON Schema 自动生成 REST client 和 wire DTO。
- 为 Display、Search、Resource、Action、AI session 提供类型安全 endpoint。
- 保证 TypeScript 合约不与 Rust DTO 手工漂移。

## 数据结构 / Props

预期公开分组：

    interface ManjuApiClient {
      session: SessionApi;
      topics: TopicApi;
      entities: EntityApi;
      graph: GraphApi;
      contexts: ContextApi;
      uploads: UploadApi;
      resources: ResourceApi;
      display: DisplayApi;
      actions: ActionApi;
      operations: OperationApi;
      search: SearchApi;
      ai: AiApi;
    }

关键 DTO 至少包括：

- DisplayViewResponse
- PresentedActionDto
- ActionExecutionRequest / ActionExecutionResponse
- EntityResourceItemDto / EntityResourcePageDto
- UploadSessionDto / CreateUploadSessionRequest / CompleteUploadResult（complete request 无 JSON body，使用 path + headers）
- TopicSummary / TopicDetail / EntitySummary / EntityDetail
- ConnectionDto / ConnectionDraftDto / ContextScopeDto / ContextMembershipDto / GraphContextDto
- CreateConnectionRequestDto / CreateConnectionDraftRequestDto / ApproveConnectionDraftRequestDto / CreateContextScopeRequestDto / AddContextMembershipRequestDto
- ConnectionMutationResultDto / ConnectionDraftMutationResultDto / ContextScopeMutationResultDto / ContextMembershipMutationResultDto / ContextMembershipAcceptedDto
- ConnectionPageDto / ContextMembershipPageDto / ContextProjectionState / ApprovalManualReviewReasonDto
- ResourceDto / ResourceBindingDto / OperationReceiptDto / OperationStatusDto
- ResourceMutationResultDto / ResourceBindingMutationResultDto / UploadState
- SearchRequest / SearchResponse
- AiSessionDto / AiStreamDescriptorDto
- ProblemDetails / OperationFailureProblemDetails

wire DTO 的最终字段由后端合约决定，不在前端手写第二份定义。

## 公开接口

- createManjuApiClient(httpClient): ManjuApiClient
- 生成的 endpoint interfaces 和 DTO types
- `UploadApi.create/get/putContent` 必须保留 `ApiResponse<T>.etag`；`ResourceApi.openBindingContent` 返回 BinaryResponse，不把 bytes 当 JSON。
- `ResourceApi.listEntityResources` 生成 `(entityId, {cursor?, limit?}) -> ApiResponse<EntityResourcePageDto>`；每个 `EntityResourceItemDto` 同时包含 `binding` 与 `resource`，客户端不得按 ResourceId 生成隐式 N+1 查询。
- `UploadApi.complete` 生成 status-discriminated result，并保留 transport metadata 与 202 `Location`：

```typescript
type CompleteUploadResult =
  | (ApiResponse<ResourceMutationResultDto> & { status: 200 })
  | (ApiResponse<OperationStatusDto> & {
      status: 202;
      location: string;
    });

type MutationHttpResult<T, S extends 200 | 201> =
  | (ApiResponse<T> & { status: S })
  | (ApiResponse<OperationStatusDto> & {
      status: 202;
      location: string;
    });

type ApproveConnectionDraftResult =
  | (ApiResponse<ConnectionMutationResultDto> & { status: 200 })
  | (ApiResponse<OperationStatusDto> & {
      status: 202;
      location: string;
    });

type ContextMembershipMutationHttpResult =
  | (ApiResponse<ContextMembershipMutationResultDto> & { status: 200 })
  | (ApiResponse<ContextMembershipAcceptedDto> & {
      status: 202;
      location: string;
    });

interface GraphApi {
  listEntityConnections(
    entityId: string,
    query?: { direction?: "outgoing" | "incoming" | "both"; typeId?: string; cursor?: string; limit?: number },
    options?: { signal?: AbortSignal },
  ): Promise<ApiResponse<ConnectionPageDto>>;
  createConnection(
    body: CreateConnectionRequestDto,
    headers: { idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<MutationHttpResult<ConnectionMutationResultDto, 201>>;
  deleteConnection(
    connectionId: string,
    headers: { ifMatch: string; idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<MutationHttpResult<ConnectionMutationResultDto, 200>>;
  createDraft(
    body: CreateConnectionDraftRequestDto,
    headers: { idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<MutationHttpResult<ConnectionDraftMutationResultDto, 201>>;
  approveDraft(
    draftId: string,
    body: ApproveConnectionDraftRequestDto,
    headers: { ifMatch: string; idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<ApproveConnectionDraftResult>;
}

interface ContextApi {
  getEntityContext(
    entityId: string,
    query?: { maxDepth?: number; maxNodes?: number; maxEdges?: number; includeDrafts?: boolean },
    options?: { signal?: AbortSignal },
  ): Promise<ApiResponse<GraphContextDto>>;
  createScope(
    body: CreateContextScopeRequestDto,
    headers: { idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<MutationHttpResult<ContextScopeMutationResultDto, 201>>;
  getScope(
    scopeId: string,
    options?: { signal?: AbortSignal },
  ): Promise<ApiResponse<ContextScopeDto>>;
  listMembers(
    scopeId: string,
    query?: { topicId?: string[]; cursor?: string; limit?: number },
    options?: { signal?: AbortSignal },
  ): Promise<ApiResponse<ContextMembershipPageDto>>;
  addMembership(
    scopeId: string,
    body: AddContextMembershipRequestDto,
    headers: { idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<ContextMembershipMutationHttpResult>;
  removeMembership(
    scopeId: string,
    entityId: string,
    headers: { ifMatch: string; idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<ContextMembershipMutationHttpResult>;
}

interface OperationApi {
  get(
    operationId: string,
    options?: { signal?: AbortSignal },
  ): Promise<ApiResponse<OperationStatusDto>>;
}

interface UploadApi {
  complete(
    uploadId: string,
    headers: { ifMatch: string; idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<CompleteUploadResult>;
}

interface ResourceApi {
  listEntityResources(
    entityId: string,
    query?: { cursor?: string; limit?: number },
    options?: { signal?: AbortSignal },
  ): Promise<ApiResponse<EntityResourcePageDto>>;
  bindToEntity(
    entityId: string,
    body: BindResourceRequest,
    headers: { idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<MutationHttpResult<ResourceBindingMutationResultDto, 201>>;
  revokeBinding(
    bindingId: string,
    headers: { ifMatch: string; idempotencyKey: string },
    options?: { signal?: AbortSignal },
  ): Promise<MutationHttpResult<ResourceBindingMutationResultDto, 200>>;
}
```

`202` 是正常结果，不能映射为 `ApiError`。`CompleteUploadResult` 是生成客户端的 HTTP response union，不是 Rust core 的同名领域结果。

所有正式 mutation（包括随后补入 executable YAML 的 Topic、Entity 与 Action）统一生成 `MutationHttpResult<CompletedDto, 200|201>` 或同等的专用 union；不得只因为常见路径很快完成就生成单一成功类型。202 分支没有业务 ETag，只依赖必需的 Location 轮询。

Graph approval 的 409 manual-review 仍由 HttpClient 映射为 `ApiError`，并保留 `operationId/draftId/reasonCode`。Context mutation 的 202 body 是生成的 `ContextMembershipAcceptedDto = ContextMembershipMutationResultDto | OperationStatusDto`：以 `"connection_id" in result.data` 做结构化收窄；前者表示 source Edge 已 committed 但 projection pending，后者表示 operation 尚未产生可返回的 Edge。两者都轮询 `result.location`，只在 operation state 为 `completed` 后刷新 members/entity-context query。生成客户端不暴露 projection stream/sequence、membership generation 写入参数；MVP 没有 manual-repair endpoint 或方法。

## 内部接口

- URL/path 参数编码。
- query 和 body 序列化。
- response schema 到 TypeScript 类型的生成映射。

所有生成细节均可被覆盖重建，禁止放手写业务逻辑。

## 依赖允许 / 禁止

允许：

- api/http_client 提供的 transport adapter
- OpenAPI generator 运行时

禁止：

- React、页面、query cache。
- 手写 Customer、Task、Project 等 DTO。
- 暴露 StoragePointer、Mongo collection 或 MinIO object key 给 UI。
- 在生成目录中手工修补长期逻辑。

## 主要流程

1. 后端发布版本化 OpenAPI。
2. 构建步骤生成 client.ts。
3. App 使用 HttpClient 创建 ManjuApiClient。
4. feature 通过 endpoint 分组读取或提交请求。
5. CI 检查生成结果与合约一致。

## 错误 / 状态

- 传输错误统一由 HttpClient 转为 ApiError。
- 合约无法生成或出现 breaking change 时构建失败。
- 运行时响应不符合 schema 时应报告 contract mismatch。

## 非目标

- UI view model。
- 查询缓存。
- 权限和治理判断。
- SSE 帧解析。
- 数据库 adapter。

## TODO

- 确定 OpenAPI 文件路径、版本策略和 generator。
- 确定生成文件是否提交仓库。
- 为 Rust 与 TypeScript 增加 contract compatibility 测试。
- 定稿 DisplayView、operation status 和分页 cursor。
