# `contracts/openapi.yaml`

> 对应未来文件：`contracts/openapi.yaml`
> 状态：架构草案；这是 Web、Rust API 与 Python MCP 共同使用的 wire contract。

## 职责

- 定义 REST-first 的 HTTP 路径、请求、响应、错误和鉴权方式。
- 作为 TypeScript client/DTO 与 Python client model 的生成源。
- 隔离领域模型、数据库 document 和前端 view model。
- 明确版本并发、幂等、分页和字段过滤语义。

## 不负责 / 非目标

- 不定义 Rust 领域对象的私有字段或 mutation 方法。
- 不暴露 BSON、Mongo `_id`、bucket、object key 或 `StoragePointer`。
- 不把权限判断结果当成客户端可伪造输入。
- 不承载 SSE event schema；SSE payload 见 `runtime_events.schema.json`。

## API 基线

```text
base path: /api/v1
default content type: application/json
upload content type: application/octet-stream
contract style: OpenAPI 3.1 + JSON Schema 2020-12
resource ids: opaque string
timestamps: RFC 3339 UTC
field naming: snake_case on wire
```

API major version只用于不兼容 wire 变化。领域 `schema_version`、Entity `version` 与 API version 是三个不同概念。

## 身份与请求头

| Header | 方向 | 语义 |
|---|---|---|
| `Authorization` 或同源 session cookie | request | 最终二选一；客户端不能发送 AuthorizationProof |
| `X-Tenant-Id` | request | 仅当身份允许切换 tenant 时接受；否则从 session 推导 |
| `X-Request-Id` | both | 缺失时服务端生成 |
| `Idempotency-Key` | mutation | 正式写操作必需；同 key + 不同 body 返回冲突 |
| `If-Match` | mutation | 携带上次读取的 ETag，承担 optimistic concurrency |
| `ETag` | response | Topic/Entity/Connection 等当前版本 |
| `Last-Event-ID` | SSE request | 原样回传由服务端生成、绑定 `stream_epoch + event_id` 的不透明 resume token；客户端不得自行拼接或只发送裸 event ID |

## 成功与错误

成功响应直接返回资源 DTO，不统一套一层 `{ data: ... }`。列表使用：

```json
{
  "items": [],
  "next_cursor": null
}
```

错误使用稳定 code 的 Problem Details 形状：

```json
{
  "type": "https://manju.dev/problems/version-conflict",
  "title": "Version conflict",
  "status": 409,
  "code": "VERSION_CONFLICT",
  "detail": "The entity changed after it was read.",
  "request_id": "req_...",
  "field_errors": []
}
```

必须稳定定义的错误 code：

```text
UNAUTHENTICATED
FORBIDDEN
NOT_FOUND
VALIDATION_FAILED
GOVERNANCE_BLOCKED
APPROVAL_REQUIRED
VERSION_CONFLICT
PRECONDITION_REQUIRED
PRECONDITION_FAILED
IDEMPOTENCY_CONFLICT
CONNECTION_ALREADY_EXISTS
CARDINALITY_CONFLICT
DRAFT_ALREADY_APPROVED
CONTEXT_MEMBERSHIP_ALREADY_EXISTS
CONNECTION_APPROVAL_MANUAL_REVIEW
STORE_UNAVAILABLE
PROJECTION_STALE
RATE_LIMITED
INTERNAL
```

无权读取与确实不存在默认都返回 `404 NOT_FOUND`，避免泄露对象存在性。管理员审计接口可另行定义。

所有正式 mutation 以 `200/201 completed DTO | 202 OperationStatusDto + Location` 作为基础成功边界；正常处理中不是 Problem。若 Gateway 已写入 durable Failed result，handler 返回 `OperationFailureProblemDetails`，其中 `operation_id`、稳定 `code` 和 `retryable` 必填；HTTP status由稳定 code 的全局映射确定（例如 version/cardinality conflict 为409、governance/validation rejection为422），同 idempotency key + command hash 的 ExistingFailed 必须重放相同 status/code/operation ID/retryable。reservation 前的解析/认证错误仍使用普通 `ProblemDetails`，不伪造 operation ID。

## 核心 DTO

```text
TopicSummary
TopicDetail
PropertyDefinitionDto
EntitySummary
EntityDetail
PropertyFactDto
ConnectionDto
ConnectionDraftDto
ConnectionMutationResultDto
ConnectionDraftMutationResultDto
ContextScopeDto
ContextMembershipDto
ContextScopeMutationResultDto
ContextMembershipMutationResultDto
GraphContextDto
ResourceBindingDto
ResourceDto
EntityResourceItemDto
EntityResourcePageDto
UploadSessionDto
ResourceMutationResultDto
ResourceBindingMutationResultDto
DisplayViewDto
PresentedActionDto
GovernanceDecisionDto
OperationReceiptDto
OperationStatusDto
CursorPage<T>
ProblemDetails
ActorSessionDto
SearchEntityHitDto
AiSessionDescriptorDto
```

DTO 只包含调用方有权读取的字段。字段被过滤时，响应可以包含 `redacted_field_ids`，但不能返回原始值或过滤原因中的敏感信息。

嵌入业务成功 DTO 的 `OperationReceiptDto` 只表示终态成功，因此 `state` 固定为 `completed`，`completed_at` 与 `correlation_id` 必填。非终态永远使用独立 `OperationStatusDto` 的202分支，不能把 `projecting/post_commit_pending` receipt 塞进200/201响应。

## Session 路径

```text
GET    /session
POST   /session/logout
POST   /session/active-tenant
```

`GET /session` 返回最小 actor、active tenant、可切换 tenant summary、edition 和 expiry；不返回完整 permission table、token 或 AuthorizationProof。

## Topic 路径

```text
GET    /topics
POST   /topics
GET    /topics/{topic_id}
PATCH  /topics/{topic_id}
POST   /topics/{topic_id}/activation
POST   /topics/{topic_id}/deprecation
```

约束：

- `POST /topics` 创建 Draft。
- schema mutation 只作用于 Draft 或明确的新 schema version。
- activation/deprecation 使用动作资源，不使用模糊布尔字段。
- Topic response 不包含 Entity 列表和物理存储配置。

## Entity 路径

```text
GET    /entities?topic_id=&cursor=&limit=
POST   /entities
GET    /entities/{entity_id}
PATCH  /entities/{entity_id}
POST   /entities/{entity_id}/archive
POST   /entities/{entity_id}/restore        # MVP TODO
GET    /entities/{entity_id}/context
```

Entity 首屏 DTO 不嵌入完整 Connection、Resource、TrustEvent 或 StoragePointer。`context` 与 canonical `/display/entities/{id}` 是组合读模型。

## Graph / Context 路径

```text
GET    /entities/{entity_id}/connections?direction=&type_id=&cursor=
POST   /connections
DELETE /connections/{connection_id}
POST   /connection-drafts
POST   /connection-drafts/{draft_id}/approval

POST   /context-scopes
GET    /context-scopes/{scope_id}
GET    /context-scopes/{scope_id}/members
POST   /context-scopes/{scope_id}/memberships
DELETE /context-scopes/{scope_id}/memberships/{entity_id}
```

正式 Connection 必须强类型。自然语言或 AI 关系只能进入 draft；approval 产生新的正式 operation。

## Resource 路径

```text
POST   /uploads                       # 创建 staging upload session
GET    /uploads/{upload_id}           # 恢复状态与最新 ETag
PUT    /uploads/{upload_id}/content   # API 代理流式上传 bytes
POST   /uploads/{upload_id}/complete  # 校验并创建正式 Resource
GET    /entities/{entity_id}/resources
POST   /entities/{entity_id}/resources
GET    /resources/{resource_id}
GET    /resource-bindings/{binding_id}
GET    /resource-bindings/{binding_id}/content
DELETE /resource-bindings/{binding_id}
```

canonical MVP 流程：

1. `POST /uploads` 接收 filename hint、media type、expected size 和 checksum，并要求 `Idempotency-Key`；同 key/同输入返回原 session，不同输入冲突。响应包含 `UploadSessionDto`、ETag、expiry 以及本 API 的 content path。
2. `GET /uploads/{upload_id}` 返回当前 session 与最新 ETag，用于响应丢失、页面恢复和 Completing 状态轮询。
3. `PUT /uploads/{upload_id}/content` 使用 `application/octet-stream`、`If-Match` 和有界 streaming body；服务端把 bytes 代理到 ObjectStore并校验 size/checksum，返回更新后的 session/ETag。若同一 session 已是 Uploaded 且 verified locator/checksum/size 相同，旧请求幂等返回当前状态；Completing/Completed 不允许覆盖。
4. `POST /uploads/{upload_id}/complete` 使用 `If-Match` 与 `Idempotency-Key`。服务端必须先按 idempotency key/body hash查询原 operation：Completed 重放原结果，InProgress 返回 `202`；只有新 owner 才校验 If-Match 和 Uploaded 状态并创建 Resource。因此响应丢失后的旧 ETag retry 不会误报 version conflict。
5. `POST /entities/{entity_id}/resources` 接收已完成的 `resource_id`、role/policy，以独立 Trust operation 创建 ResourceBinding。

Entity Resource 列表的每个 item 同时返回完整 `binding` 与其 `resource`，避免客户端按 ResourceId 再发起 N+1 查询；bind response 返回新 Binding 及其 operation receipt。UploadSession 不是 Resource，不能绑定或下载。正文读取必须从 `/resource-bindings/{binding_id}/content` 进入，以确定 Entity/Binding policy；仅凭 ResourceId 不足以选择授权路径。API 不返回内部 ObjectLocator/bucket/key/credential；MVP 上传和下载均由 API 受控代理。

### Graph / Context / Operation / Upload / Resource OpenAPI 3.1 权威片段

以下是 Graph、Context、Operation、Upload 与 Resource paths、schemas、parameters 与 headers 的单一权威定义，可作为 OpenAPI 3.1 document 独立执行结构校验。省略的 401/404/409/412/422/5xx response 在完整合约中复用这里定义的 `ProblemDetails`。

```yaml
openapi: 3.1.0
info:
  title: Manju Graph, Context, Operation, Upload and Resource API
  version: 1.0.0
jsonSchemaDialect: https://json-schema.org/draft/2020-12/schema
paths:
  /entities/{entity_id}/connections:
    parameters:
      - { $ref: '#/components/parameters/EntityIdPath' }
    get:
      operationId: listEntityConnections
      parameters:
        - { $ref: '#/components/parameters/ConnectionDirection' }
        - { $ref: '#/components/parameters/ConnectionTypeIdFilter' }
        - { $ref: '#/components/parameters/Cursor' }
        - { $ref: '#/components/parameters/Limit' }
      responses:
        '200':
          description: Authorized active Connections adjacent to this Entity.
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ConnectionPageDto' }
  /entities/{entity_id}/context:
    parameters:
      - { $ref: '#/components/parameters/EntityIdPath' }
    get:
      operationId: getEntityContext
      parameters:
        - { $ref: '#/components/parameters/GraphMaxDepth' }
        - { $ref: '#/components/parameters/GraphMaxNodes' }
        - { $ref: '#/components/parameters/GraphMaxEdges' }
        - { $ref: '#/components/parameters/GraphIncludeDrafts' }
      responses:
        '200':
          description: Permission-filtered and budget-bounded Graph context for this Entity.
          content:
            application/json:
              schema: { $ref: '#/components/schemas/GraphContextDto' }
  /connections:
    post:
      operationId: createConnection
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/CreateConnectionRequestDto' }
      responses:
        '201':
          description: A committed strongly typed Connection was created.
          headers:
            ETag: { $ref: '#/components/headers/ETag' }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ConnectionMutationResultDto' }
        '202':
          description: The Connection operation is durable but has not produced a completed response.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
        '409': { $ref: '#/components/responses/ConflictProblem' }
  /connections/{connection_id}:
    parameters:
      - { $ref: '#/components/parameters/ConnectionIdPath' }
    delete:
      operationId: deprecateConnection
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
        - { $ref: '#/components/parameters/IfMatch' }
      responses:
        '200':
          description: The Connection was deprecated while its audit history was retained.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ConnectionMutationResultDto' }
        '202':
          description: The deprecation operation is durable but has not produced a completed response.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
        '409': { $ref: '#/components/responses/ConflictProblem' }
        '412': { $ref: '#/components/responses/PreconditionFailedProblem' }
        '428': { $ref: '#/components/responses/PreconditionRequiredProblem' }
  /connection-drafts:
    post:
      operationId: createConnectionDraft
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/CreateConnectionDraftRequestDto' }
      responses:
        '201':
          description: A governed Connection draft was created but is not yet a formal fact.
          headers:
            ETag: { $ref: '#/components/headers/ETag' }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ConnectionDraftMutationResultDto' }
        '202':
          description: The draft-creation operation is durable but has not produced a completed response.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
        '409': { $ref: '#/components/responses/ConflictProblem' }
  /connection-drafts/{draft_id}/approval:
    parameters:
      - { $ref: '#/components/parameters/ConnectionDraftIdPath' }
    post:
      operationId: approveConnectionDraft
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
        - { $ref: '#/components/parameters/IfMatch' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/ApproveConnectionDraftRequestDto' }
      responses:
        '200':
          description: Draft approval completed and the formal Connection is visible.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ConnectionMutationResultDto' }
        '202':
          description: Draft approval is still in progress; no successful Connection result is claimed.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
        '409':
          description: Approval conflicts with current state or requires governed manual review.
          content:
            application/problem+json:
              schema: { $ref: '#/components/schemas/ProblemDetails' }
        '412': { $ref: '#/components/responses/PreconditionFailedProblem' }
        '428': { $ref: '#/components/responses/PreconditionRequiredProblem' }
  /context-scopes:
    post:
      operationId: createContextScope
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/CreateContextScopeRequestDto' }
      responses:
        '201':
          description: A Context Scope anchored at its Hub Entity was created.
          headers:
            ETag: { $ref: '#/components/headers/ETag' }
            Location: { $ref: '#/components/headers/Location' }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextScopeMutationResultDto' }
        '202':
          description: The Context-Scope operation is durable but has not produced a completed response.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
        '409': { $ref: '#/components/responses/ConflictProblem' }
  /context-scopes/{scope_id}:
    parameters:
      - { $ref: '#/components/parameters/ContextScopeIdPath' }
    get:
      operationId: getContextScope
      responses:
        '200':
          description: Authorized Context Scope metadata.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextScopeDto' }
  /context-scopes/{scope_id}/members:
    parameters:
      - { $ref: '#/components/parameters/ContextScopeIdPath' }
    get:
      operationId: listContextMembers
      parameters:
        - { $ref: '#/components/parameters/TopicIdFilter' }
        - { $ref: '#/components/parameters/Cursor' }
        - { $ref: '#/components/parameters/Limit' }
      responses:
        '200':
          description: Authorized active Context memberships; inactive tombstones are never listed.
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextMembershipPageDto' }
  /context-scopes/{scope_id}/memberships:
    parameters:
      - { $ref: '#/components/parameters/ContextScopeIdPath' }
    post:
      operationId: addContextMembership
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/AddContextMembershipRequestDto' }
      responses:
        '200':
          description: The Context Edge and its membership projection are both applied.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextMembershipMutationResultDto' }
        '202':
          description: The operation is durable but not complete; the body contains either the committed Context Edge projection result or operation status when the Edge is not committed yet.
          headers:
            Location: { $ref: '#/components/headers/Location' }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextMembershipAcceptedDto' }
        '409': { $ref: '#/components/responses/ConflictProblem' }
  /context-scopes/{scope_id}/memberships/{entity_id}:
    parameters:
      - { $ref: '#/components/parameters/ContextScopeIdPath' }
      - { $ref: '#/components/parameters/EntityIdPath' }
    delete:
      operationId: removeContextMembership
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
        - { $ref: '#/components/parameters/IfMatch' }
      responses:
        '200':
          description: The source Context Edge is deprecated and the inactive membership tombstone is applied.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextMembershipMutationResultDto' }
        '202':
          description: The operation is durable but not complete; the body contains either the committed source-Edge mutation or operation status when deprecation is not committed yet.
          headers:
            Location: { $ref: '#/components/headers/Location' }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ContextMembershipAcceptedDto' }
        '409': { $ref: '#/components/responses/ConflictProblem' }
        '412': { $ref: '#/components/responses/PreconditionFailedProblem' }
        '428': { $ref: '#/components/responses/PreconditionRequiredProblem' }
  /operations/{operation_id}:
    parameters:
      - { $ref: '#/components/parameters/OperationIdPath' }
    get:
      operationId: getOperationStatus
      responses:
        '200':
          description: Current public lifecycle state for the authorized operation.
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
  /uploads:
    post:
      operationId: createUploadSession
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/CreateUploadSessionRequest' }
      responses:
        '201':
          description: Upload session created.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/UploadSessionDto' }
  /uploads/{upload_id}:
    parameters:
      - { $ref: '#/components/parameters/UploadIdPath' }
    get:
      operationId: getUploadSession
      responses:
        '200':
          description: Current upload session state.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/UploadSessionDto' }
  /uploads/{upload_id}/content:
    parameters:
      - { $ref: '#/components/parameters/UploadIdPath' }
    put:
      operationId: putUploadContent
      parameters:
        - { $ref: '#/components/parameters/IfMatch' }
      requestBody:
        required: true
        content:
          application/octet-stream:
            schema: { type: string, format: binary }
      responses:
        '200':
          description: Content accepted and upload session updated.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/UploadSessionDto' }
  /uploads/{upload_id}/complete:
    parameters:
      - { $ref: '#/components/parameters/UploadIdPath' }
    post:
      operationId: completeUpload
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
        - { $ref: '#/components/parameters/IfMatch' }
      responses:
        '200':
          description: Upload completed and the committed Resource returned.
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ResourceMutationResultDto' }
        '202':
          description: Completion is still in progress.
          headers:
            Location:
              description: Canonical operation status URL.
              required: true
              schema: { type: string, format: uri-reference }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
  /entities/{entity_id}/resources:
    parameters:
      - { $ref: '#/components/parameters/EntityIdPath' }
    get:
      operationId: listEntityResources
      parameters:
        - { $ref: '#/components/parameters/Cursor' }
        - { $ref: '#/components/parameters/Limit' }
      responses:
        '200':
          description: Authorized Resource bindings and Resource metadata for this Entity.
          content:
            application/json:
              schema: { $ref: '#/components/schemas/EntityResourcePageDto' }
    post:
      operationId: bindResource
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/BindResourceRequest' }
      responses:
        '201':
          description: Resource binding created.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ResourceBindingMutationResultDto' }
        '202':
          description: The binding operation is durable but has not produced a completed response.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
  /resources/{resource_id}:
    parameters:
      - { $ref: '#/components/parameters/ResourceIdPath' }
    get:
      operationId: getResource
      responses:
        '200':
          description: Authorized Resource metadata.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ResourceDto' }
  /resource-bindings/{binding_id}:
    parameters:
      - { $ref: '#/components/parameters/BindingIdPath' }
    get:
      operationId: getResourceBinding
      responses:
        '200':
          description: Authorized Resource binding.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ResourceBindingDto' }
    delete:
      operationId: revokeResourceBinding
      parameters:
        - { $ref: '#/components/parameters/IdempotencyKey' }
        - { $ref: '#/components/parameters/IfMatch' }
      responses:
        '200':
          description: Resource binding revoked while retaining its audit history.
          headers: { ETag: { $ref: '#/components/headers/ETag' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ResourceBindingMutationResultDto' }
        '202':
          description: The revoke operation is durable but has not produced a completed response.
          headers: { Location: { $ref: '#/components/headers/Location' } }
          content:
            application/json:
              schema: { $ref: '#/components/schemas/OperationStatusDto' }
  /resource-bindings/{binding_id}/content:
    get:
      operationId: streamResourceBindingContent
      parameters:
        - { $ref: '#/components/parameters/BindingIdPath' }
        - { $ref: '#/components/parameters/Range' }
      responses:
        '200':
          description: Complete authorized Resource content.
          content:
            application/octet-stream:
              schema: { type: string, format: binary }
        '206':
          description: Requested byte range of the authorized Resource content.
          headers:
            Content-Range:
              description: Range returned for this partial response.
              required: true
              schema: { type: string }
          content:
            application/octet-stream:
              schema: { type: string, format: binary }
        '416':
          description: Requested byte range is not satisfiable
          headers:
            Content-Range: { schema: { type: string } }
          content:
            application/problem+json:
              schema: { $ref: '#/components/schemas/ProblemDetails' }
components:
  schemas:
    OperationState:
      type: string
      enum: [accepted, awaiting_authorized_retry, applying, post_commit_pending, committed, projecting, completed, failed, recovery_required, manual_review]
    ConnectionState:
      type: string
      enum: [active, deprecated, revoked]
    ConnectionDraftStatus:
      type: string
      enum: [proposed, approved, rejected, expired]
    ContextProjectionState:
      type: string
      enum: [pending, applied]
    ApprovalManualReviewReasonDto:
      type: string
      enum: [recovery_plan_unavailable, recovery_plan_integrity_mismatch, conflicting_current_state, recovery_authorization_expired]
    CreateConnectionRequestDto:
      type: object
      additionalProperties: false
      required: [source_entity_id, connection_type_id, target_entity_id, properties]
      properties:
        source_entity_id: { type: string, minLength: 1 }
        connection_type_id: { type: string, minLength: 1 }
        target_entity_id: { type: string, minLength: 1 }
        properties: { type: object }
    CreateConnectionDraftRequestDto:
      type: object
      additionalProperties: false
      required: [source_entity_id, target_entity_id, natural_language_relation, evidence_refs]
      properties:
        source_entity_id: { type: string, minLength: 1 }
        target_entity_id: { type: string, minLength: 1 }
        natural_language_relation: { type: string, minLength: 1, maxLength: 4096 }
        suggested_connection_type_id: { type: [string, 'null'] }
        evidence_refs:
          type: array
          uniqueItems: true
          maxItems: 100
          items: { type: string, minLength: 1 }
    ApproveConnectionDraftRequestDto:
      type: object
      additionalProperties: false
      required: [connection_type_id]
      properties:
        connection_type_id: { type: string, minLength: 1 }
    CreateContextScopeRequestDto:
      type: object
      additionalProperties: false
      required: [hub_entity_id, name, allowed_member_topic_ids, default_connection_type_id, max_default_depth, max_default_members]
      properties:
        hub_entity_id: { type: string, minLength: 1 }
        name: { type: string, minLength: 1, maxLength: 255 }
        allowed_member_topic_ids:
          type: array
          uniqueItems: true
          items: { type: string, minLength: 1 }
        default_connection_type_id: { type: string, minLength: 1 }
        permission_scope_id: { type: [string, 'null'] }
        max_default_depth: { type: integer, minimum: 1, maximum: 16 }
        max_default_members: { type: integer, minimum: 1 }
    AddContextMembershipRequestDto:
      type: object
      additionalProperties: false
      required: [entity_id]
      properties:
        entity_id: { type: string, minLength: 1 }
        connection_type_id:
          type: [string, 'null']
          description: Optional authorized override; omitted to use the Context Scope default type.
    ConnectionDto:
      type: object
      additionalProperties: false
      required: [connection_id, source_entity_id, connection_type_id, target_entity_id, state, properties, redacted_property_ids, revision]
      properties:
        connection_id: { type: string }
        source_entity_id: { type: string }
        connection_type_id: { type: string }
        target_entity_id: { type: string }
        context_scope_id: { type: [string, 'null'] }
        state: { $ref: '#/components/schemas/ConnectionState' }
        properties: { type: object }
        redacted_property_ids:
          type: array
          uniqueItems: true
          items: { type: string }
        confidence_basis_points: { type: [integer, 'null'], minimum: 0, maximum: 10000 }
        source_draft_id: { type: [string, 'null'] }
        revision: { type: integer, minimum: 0 }
    ConnectionDraftDto:
      type: object
      additionalProperties: false
      required: [connection_draft_id, source_entity_id, target_entity_id, natural_language_relation, evidence_refs, status, revision, created_at]
      properties:
        connection_draft_id: { type: string }
        source_entity_id: { type: string }
        target_entity_id: { type: string }
        natural_language_relation: { type: string }
        suggested_connection_type_id: { type: [string, 'null'] }
        evidence_refs:
          type: array
          items: { type: string }
        status: { $ref: '#/components/schemas/ConnectionDraftStatus' }
        approved_connection_id: { type: [string, 'null'] }
        revision: { type: integer, minimum: 0 }
        created_at: { type: string, format: date-time }
        expires_at: { type: [string, 'null'], format: date-time }
    ContextScopeDto:
      type: object
      additionalProperties: false
      required: [context_scope_id, hub_entity_id, name, allowed_member_topic_ids, default_connection_type_id, max_default_depth, max_default_members, revision]
      properties:
        context_scope_id: { type: string }
        hub_entity_id: { type: string }
        name: { type: string }
        allowed_member_topic_ids:
          type: array
          uniqueItems: true
          items: { type: string }
        default_connection_type_id: { type: string }
        permission_scope_id: { type: [string, 'null'] }
        max_default_depth: { type: integer, minimum: 1 }
        max_default_members: { type: integer, minimum: 1 }
        revision: { type: integer, minimum: 0 }
    ContextMembershipDto:
      type: object
      additionalProperties: false
      required: [membership_id, context_scope_id, entity_id, hub_entity_id, source_connection_id, membership_type, state, generation, etag]
      properties:
        membership_id: { type: string }
        context_scope_id: { type: string }
        entity_id: { type: string }
        hub_entity_id: { type: string }
        source_connection_id: { type: string }
        membership_type: { type: string }
        state: { type: string, enum: [active] }
        generation: { type: integer, minimum: 1 }
        etag:
          type: string
          description: Opaque If-Match value binding membership revision, generation and source Connection identity.
    ConnectionPageDto:
      type: object
      additionalProperties: false
      required: [items, next_cursor]
      properties:
        items:
          type: array
          items: { $ref: '#/components/schemas/ConnectionDto' }
        next_cursor: { type: [string, 'null'] }
    ContextMembershipPageDto:
      type: object
      additionalProperties: false
      required: [items, next_cursor]
      properties:
        items:
          type: array
          items: { $ref: '#/components/schemas/ContextMembershipDto' }
        next_cursor: { type: [string, 'null'] }
    ConnectionMutationResultDto:
      type: object
      additionalProperties: false
      required: [connection, operation]
      properties:
        connection: { $ref: '#/components/schemas/ConnectionDto' }
        operation: { $ref: '#/components/schemas/OperationReceiptDto' }
    ConnectionDraftMutationResultDto:
      type: object
      additionalProperties: false
      required: [draft, operation]
      properties:
        draft: { $ref: '#/components/schemas/ConnectionDraftDto' }
        operation: { $ref: '#/components/schemas/OperationReceiptDto' }
    ContextScopeMutationResultDto:
      type: object
      additionalProperties: false
      required: [scope, operation]
      properties:
        scope: { $ref: '#/components/schemas/ContextScopeDto' }
        operation: { $ref: '#/components/schemas/OperationReceiptDto' }
    ContextMembershipMutationResultDto:
      type: object
      additionalProperties: false
      required: [operation_id, connection_id, connection_revision, connection_state, generation, projection_state]
      properties:
        operation_id: { type: string }
        connection_id: { type: string }
        connection_revision: { type: integer, minimum: 0 }
        connection_state: { $ref: '#/components/schemas/ConnectionState' }
        generation: { type: integer, minimum: 1 }
        projection_state: { $ref: '#/components/schemas/ContextProjectionState' }
    ContextMembershipAcceptedDto:
      description: A structurally discriminated 202 body. connection_id identifies a committed Edge; state/accepted_at identify an operation still awaiting commit.
      oneOf:
        - { $ref: '#/components/schemas/ContextMembershipMutationResultDto' }
        - { $ref: '#/components/schemas/OperationStatusDto' }
    GraphContextEntityDto:
      type: object
      additionalProperties: false
      required: [entity_id]
      properties:
        entity_id: { type: string }
        topic_id: { type: [string, 'null'] }
        title: { type: [string, 'null'] }
    GraphContextDto:
      type: object
      additionalProperties: false
      required: [root_entity_id, entities, connections, truncated]
      properties:
        root_entity_id: { type: string }
        entities:
          type: array
          items: { $ref: '#/components/schemas/GraphContextEntityDto' }
        connections:
          type: array
          items: { $ref: '#/components/schemas/ConnectionDto' }
        truncated: { type: boolean }
    UploadState:
      type: string
      enum: [created, uploaded, completing, completed, failed, expired]
    ContentHash:
      type: string
      pattern: '^sha256:[0-9a-f]{64}$'
    OperationReceiptDto:
      type: object
      additionalProperties: false
      required: [operation_id, state, accepted_at, completed_at, correlation_id]
      properties:
        operation_id: { type: string }
        state: { type: string, const: completed }
        accepted_at: { type: string, format: date-time }
        completed_at: { type: string, format: date-time }
        correlation_id: { type: string }
    OperationStatusDto:
      type: object
      additionalProperties: false
      required: [operation_id, state, accepted_at, correlation_id]
      properties:
        operation_id: { type: string }
        state: { $ref: '#/components/schemas/OperationState' }
        accepted_at: { type: string, format: date-time }
        completed_at: { type: [string, 'null'], format: date-time }
        correlation_id: { type: string }
        progress_basis_points: { type: [integer, 'null'], minimum: 0, maximum: 10000 }
        retryable: { type: [boolean, 'null'] }
        error_code: { type: [string, 'null'] }
    CreateUploadSessionRequest:
      type: object
      additionalProperties: false
      required: [media_type, checksum]
      properties:
        filename_hint: { type: [string, 'null'], maxLength: 512 }
        media_type: { type: string, maxLength: 255 }
        expected_size: { type: [integer, 'null'], minimum: 0 }
        checksum: { $ref: '#/components/schemas/ContentHash' }
    UploadSessionDto:
      type: object
      additionalProperties: false
      required: [upload_id, state, revision, media_type, checksum, expires_at]
      properties:
        upload_id: { type: string }
        state: { $ref: '#/components/schemas/UploadState' }
        revision: { type: integer, minimum: 0 }
        media_type: { type: string }
        expected_size: { type: [integer, 'null'], minimum: 0 }
        checksum: { $ref: '#/components/schemas/ContentHash' }
        expires_at: { type: string, format: date-time }
        content_path: { type: [string, 'null'], format: uri-reference }
        operation_id: { type: [string, 'null'] }
        resource_id: { type: [string, 'null'] }
        error_code: { type: [string, 'null'] }
    ResourceDto:
      type: object
      additionalProperties: false
      required: [resource_id, kind, metadata, redacted_field_ids, revision, created_at]
      properties:
        resource_id: { type: string }
        kind: { type: string, enum: [object, external_url, external_record] }
        metadata: { type: object }
        redacted_field_ids:
          type: array
          uniqueItems: true
          items: { type: string }
        revision: { type: integer, minimum: 0 }
        created_at: { type: string, format: date-time }
    ResourceBindingDto:
      type: object
      additionalProperties: false
      required: [binding_id, entity_id, resource_id, role, state, revision]
      properties:
        binding_id: { type: string }
        entity_id: { type: string }
        resource_id: { type: string }
        role: { type: string }
        state: { type: string, enum: [active, revoked] }
        revision: { type: integer, minimum: 0 }
    EntityResourceItemDto:
      type: object
      additionalProperties: false
      required: [binding, resource]
      properties:
        binding: { $ref: '#/components/schemas/ResourceBindingDto' }
        resource: { $ref: '#/components/schemas/ResourceDto' }
    EntityResourcePageDto:
      type: object
      additionalProperties: false
      required: [items, next_cursor]
      properties:
        items:
          type: array
          items: { $ref: '#/components/schemas/EntityResourceItemDto' }
        next_cursor: { type: [string, 'null'] }
    BindResourceRequest:
      type: object
      additionalProperties: false
      required: [resource_id, role]
      properties:
        resource_id: { type: string }
        role: { type: string, minLength: 1, maxLength: 255 }
        policy_id: { type: [string, 'null'] }
    ResourceMutationResultDto:
      type: object
      additionalProperties: false
      required: [resource, operation]
      properties:
        resource: { $ref: '#/components/schemas/ResourceDto' }
        operation: { $ref: '#/components/schemas/OperationReceiptDto' }
    ResourceBindingMutationResultDto:
      type: object
      additionalProperties: false
      required: [binding, operation]
      properties:
        binding: { $ref: '#/components/schemas/ResourceBindingDto' }
        operation: { $ref: '#/components/schemas/OperationReceiptDto' }
    ProblemFieldErrorDto:
      type: object
      additionalProperties: false
      required: [code, message]
      properties:
        pointer:
          type: [string, 'null']
          description: JSON Pointer to the invalid request field when available.
        code: { type: string }
        message: { type: string }
    ProblemDetails:
      type: object
      additionalProperties: false
      required: [type, title, status, code, detail, request_id, field_errors]
      properties:
        type: { type: string, format: uri-reference }
        title: { type: string }
        status: { type: integer, minimum: 100, maximum: 599 }
        code:
          type: string
          enum: [UNAUTHENTICATED, FORBIDDEN, NOT_FOUND, VALIDATION_FAILED, GOVERNANCE_BLOCKED, APPROVAL_REQUIRED, VERSION_CONFLICT, PRECONDITION_REQUIRED, PRECONDITION_FAILED, IDEMPOTENCY_CONFLICT, CONNECTION_ALREADY_EXISTS, CARDINALITY_CONFLICT, DRAFT_ALREADY_APPROVED, CONTEXT_MEMBERSHIP_ALREADY_EXISTS, CONNECTION_APPROVAL_MANUAL_REVIEW, STORE_UNAVAILABLE, PROJECTION_STALE, RATE_LIMITED, INTERNAL]
        detail: { type: string }
        instance: { type: [string, 'null'], format: uri-reference }
        request_id: { type: string }
        operation_id:
          type: [string, 'null']
          description: Present when the caller should inspect or wait for a specific operation.
        retryable:
          type: [boolean, 'null']
          description: Required and non-null for a durable failed operation; absent for ordinary request errors.
        draft_id:
          type: [string, 'null']
          description: Present for a Connection draft approval problem.
        reason_code:
          oneOf:
            - { $ref: '#/components/schemas/ApprovalManualReviewReasonDto' }
            - { type: 'null' }
        field_errors:
          type: array
          items: { $ref: '#/components/schemas/ProblemFieldErrorDto' }
    OperationFailureProblemDetails:
      description: A failed Trust operation whose stable result will be replayed for the same idempotency key and command hash.
      allOf:
        - { $ref: '#/components/schemas/ProblemDetails' }
        - type: object
          required: [operation_id, retryable]
          properties:
            operation_id: { type: string, minLength: 1 }
            retryable: { type: boolean }
  responses:
    ConflictProblem:
      description: The request conflicts with current state, uniqueness, cardinality or idempotency.
      content:
        application/problem+json:
          schema: { $ref: '#/components/schemas/ProblemDetails' }
    PreconditionFailedProblem:
      description: The supplied If-Match value does not match the current representation.
      content:
        application/problem+json:
          schema: { $ref: '#/components/schemas/ProblemDetails' }
    PreconditionRequiredProblem:
      description: This versioned mutation requires an If-Match header.
      content:
        application/problem+json:
          schema: { $ref: '#/components/schemas/ProblemDetails' }
    DurableOperationFailureProblem:
      description: The operation reached a durable failed result; retrying the same command replays this operation identity, code and retryability.
      content:
        application/problem+json:
          schema: { $ref: '#/components/schemas/OperationFailureProblemDetails' }
  parameters:
    IdempotencyKey:
      name: Idempotency-Key
      in: header
      required: true
      schema: { type: string, minLength: 1, maxLength: 255 }
    IfMatch:
      name: If-Match
      in: header
      required: true
      schema: { type: string }
    UploadIdPath:
      name: upload_id
      in: path
      required: true
      schema: { type: string }
    EntityIdPath:
      name: entity_id
      in: path
      required: true
      schema: { type: string }
    ResourceIdPath:
      name: resource_id
      in: path
      required: true
      schema: { type: string }
    BindingIdPath:
      name: binding_id
      in: path
      required: true
      schema: { type: string }
    ConnectionIdPath:
      name: connection_id
      in: path
      required: true
      schema: { type: string }
    ConnectionDraftIdPath:
      name: draft_id
      in: path
      required: true
      schema: { type: string }
    ContextScopeIdPath:
      name: scope_id
      in: path
      required: true
      schema: { type: string }
    OperationIdPath:
      name: operation_id
      in: path
      required: true
      schema: { type: string }
    ConnectionDirection:
      name: direction
      in: query
      required: false
      schema: { type: string, enum: [outgoing, incoming, both], default: both }
    ConnectionTypeIdFilter:
      name: type_id
      in: query
      required: false
      schema: { type: string }
    TopicIdFilter:
      name: topic_id
      in: query
      required: false
      style: form
      explode: true
      schema:
        type: array
        uniqueItems: true
        items: { type: string }
    GraphMaxDepth:
      name: max_depth
      in: query
      required: false
      schema: { type: integer, minimum: 1 }
    GraphMaxNodes:
      name: max_nodes
      in: query
      required: false
      schema: { type: integer, minimum: 1 }
    GraphMaxEdges:
      name: max_edges
      in: query
      required: false
      schema: { type: integer, minimum: 1 }
    GraphIncludeDrafts:
      name: include_drafts
      in: query
      required: false
      schema: { type: boolean, default: false }
    Cursor:
      name: cursor
      in: query
      required: false
      schema: { type: string }
    Limit:
      name: limit
      in: query
      required: false
      schema: { type: integer, minimum: 1 }
    Range:
      name: Range
      in: header
      required: false
      schema: { type: string }
  headers:
    ETag:
      description: Opaque revision validator for the returned representation.
      required: true
      schema: { type: string }
    Location:
      description: Canonical URL for the created resource or operation status.
      required: true
      schema: { type: string, format: uri-reference }
```

UploadSession response 均携带 `ETag: "upload:<revision>"`；create 返回 `201`，GET/PUT 返回 `200`，complete 保持 status-discriminated contract：`200 ResourceMutationResultDto` 或 `202 OperationStatusDto + Location`。Entity Resource 列表返回 `EntityResourcePageDto`，每个 item 同时携带 Binding 与 Resource。Content endpoint 支持 `Range`/`Content-Range`、受控 streaming response 和明确的 `416`。

Graph approval 保持三分结果：`200 ConnectionMutationResultDto`、`202 OperationStatusDto + Location`、`409 CONNECTION_APPROVAL_MANUAL_REVIEW`。Context membership add/remove 的 projection applied 返回 `200 ContextMembershipMutationResultDto`；202 使用 `ContextMembershipAcceptedDto`，允许 source Edge 已 committed 的 mutation 分支或尚待 commit 的 operation-status 分支，并始终携带 Location；DELETE 不返回 204。`ContextMembershipDto.etag` 是列表项携带的 opaque `If-Match` token，绑定 membership revision、generation 与 source Connection identity。MVP 未定义 manual-repair HTTP/use case；任何 repair evidence/capability 都不在本合约，未来必须先有独立 ADR。

## Display / Action / Operation 路径

```text
GET    /display/topics/{topic_id}
GET    /display/entities/{entity_id}?view_kind=
GET    /entities/{entity_id}/actions
POST   /entities/{entity_id}/actions/{action_id}/executions
GET    /operations/{operation_id}
```

Action 输入由 JSON Schema 描述。客户端提交值，不提交 actor、权限证明、可信时间或 `fact_kind`。

`/display/entities/{entity_id}` 是唯一 Entity display 路径，不同时保留 `/entities/{id}/display` 别名。

## Search 路径

```text
GET    /search/entities?q=&topic_id=&cursor=&limit=
```

MVP 只承诺基础 keyword/facet search projection，不承诺 vector/semantic search。Response 必须声明 capability、projection freshness 和 truncation。

## AI Session 路径

```text
POST   /ai/sessions
POST   /ai/sessions/{session_id}/messages
DELETE /ai/sessions/{session_id}
```

创建 session 返回 `AiSessionDescriptor` 和 SSE subscription filter。消息 endpoint 返回 accepted 状态；token/evidence/tool progress/action proposal 通过 runtime event stream返回。Action proposal 的确认必须调用正常 Action endpoint，AI session endpoint 不直接执行写操作。

## 分页与过滤

- 只使用 opaque cursor，不承诺 offset pagination。
- `limit` 有服务器上限。
- sort/filter 是显式枚举或结构化 query，不能把 Mongo filter、表达式字符串或任意字段路径直接暴露给客户端。
- 所有列表先进行 tenant 和 permission 过滤，再生成 cursor。
- Graph depth、fan-out 和总节点数必须有硬限制。

## 并发与幂等

- GET 返回版本化 ETag，例如 `"entity:42"`。
- 对已存在版本化资源的 PATCH/DELETE/动作型 mutation 使用 `If-Match`；缺失返回 `428 PRECONDITION_REQUIRED`，版本不匹配返回 `412 PRECONDITION_FAILED`。首次 create 不要求 If-Match；若 create 本身要求幂等则只要求 Idempotency-Key。
- `Idempotency-Key` 绑定 tenant、actor、route、target、动作、规范化body与 expected version/opaque If-Match 的 canonical command hash；不能只hash JSON body。
- 每次重试先重新认证/授权并查询 idempotency winner，再由新 owner检查可变current state。已完成的相同请求返回原 `OperationReceipt`；处理中返回 `202`；durable失败重放相同operation/code/retryable；相同 key 不同canonical command返回 `409`。因此响应丢失后的旧If-Match同command重试不先变成412。

## 可见性

| 内容 | 外部客户端 | Rust HTTP adapter | Rust core/store |
|---|---:|---:|---:|
| OpenAPI paths / DTO | 公开 | 使用 | 不直接依赖 wire DTO |
| Domain command | 不公开 | 从 DTO 映射 | 使用 |
| AuthorizationProof | 不公开 | 不接受客户端输入 | 内部生成/消费 |
| StoragePointer | 不公开 | 不序列化 | Registry 内部 |
| TrustEvent 原文 | 默认不公开 | 审计接口另行映射 | 内部存储 |

## 依赖允许与禁止

本合约只依赖稳定wire ID/标量、JSON Schema 2020-12与HTTP语义，并作为Rust DTO mapper、TypeScript generated client和Python ManjuClient的单一输入。禁止引用Rust private type、Mongo/BSON字段、S3 locator、permission/capability、Trust hash或内部outbox payload；SSE event payload继续依赖独立`runtime_events.schema.json`，不能复制成第二套OpenAPI定义。

## 生成物

```text
OpenAPI
  -> frontend/src/api/generated/client.ts
  -> mcp/generated_client.py                 # 可选；MVP 可手写薄 client
  -> API contract tests
```

CI 必须检测生成物是否与 OpenAPI 同步，并执行 breaking-change 检查。

## TODO

1. Cookie 与 Bearer/OIDC 的最终鉴权方案。
2. 已决定 If-Match 版本不匹配使用 412；仍需统一 ProblemDetails code 命名。
3. MVP Resource content 已决定使用 API streaming proxy；presigned URL 是未来显式 contract 扩展。
4. Topic schema version 的 REST 表达和 migration endpoint。
5. Search API 在没有专用搜索引擎时的 MVP 能力边界。
6. OpenAPI 生成器和 generated client 的提交策略。
7. `GET /entities/{entity_id}` 与 `TopicId + EntityId` Registry key 的协调：推荐保持 canonical Entity URL，并由内部二级索引解析 TopicId；若否决则所有 Entity 路径必须改为 Topic 嵌套路径。
8. 当前可执行 YAML 已完整覆盖 Graph/Context/Operation/Upload/Resource；Topic/Entity/Action 的路径语义已固定，但字段级 request/response schema 必须在对应领域蓝图 review 后补入同一 YAML，不能另建第二份手写合约。它们同样强制 `completed | 202 in-progress | durable-failed` 三分边界。
9. Contract test matrix 对每个正式 mutation 至少覆盖 Completed replay、pre-result 202、post-commit 202、durable Failed replay，以及同 key/同command/旧If-Match 的响应丢失重试。
