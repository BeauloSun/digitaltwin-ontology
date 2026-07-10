# `backend/src/http/handlers.rs`

> 对应未来文件：`backend/src/http/handlers.rs`
> 状态：架构草案；MVP 集中定义薄 handler，规模增长后按资源拆文件。

## 职责

- 从已认证 request extension 构造 `RequestContext`；mutation 的 `AuthorizedOperationContext` 只能由 PermissionEngine/service 生成。
- 调用对应 service，用 DTO mapper 生成 HTTP response。
- 设置 ETag、Location、Retry-After 和 operation status。
- 将 service error 交给统一 Problem Details mapper。

## Handler 形状

```rust
async fn get_entity(ctx, path) -> Result<Response, ApiError>;
async fn patch_entity(ctx, path, if_match, idempotency_key, body) -> Result<Response, ApiError>;
async fn list_entity_connections(ctx, path, query) -> Result<Response, ApiError>;
async fn get_entity_context(ctx, path, query) -> Result<Response, ApiError>;
async fn create_connection(ctx, idempotency_key, body) -> Result<Response, ApiError>;
async fn get_entity_display(ctx, path, query) -> Result<Response, ApiError>;
async fn search_entities(ctx, query) -> Result<Response, ApiError>;
async fn create_connection_draft(ctx, idempotency_key, body) -> Result<Response, ApiError>;
async fn approve_connection_draft(ctx, path, if_match, idempotency_key, body)
    -> Result<Response, ApiError>;
async fn create_context_scope(ctx, idempotency_key, body) -> Result<Response, ApiError>;
async fn get_context_scope(ctx, path) -> Result<Response, ApiError>;
async fn list_context_members(ctx, path, query) -> Result<Response, ApiError>;
async fn add_context_membership(ctx, path, idempotency_key, body)
    -> Result<Response, ApiError>;
async fn get_operation_status(ctx, path) -> Result<Response, ApiError>;
async fn create_ai_session(ctx, body) -> Result<Response, ApiError>;
async fn send_ai_message(ctx, path, body) -> Result<Response, ApiError>;
async fn create_upload_session(ctx, idempotency_key, body) -> Result<Response, ApiError>;
async fn get_upload_session(ctx, path) -> Result<Response, ApiError>;
async fn put_upload_content(ctx, path, if_match, byte_stream) -> Result<Response, ApiError>;
async fn complete_upload(ctx, path, if_match, idempotency_key) -> Result<Response, ApiError>;
async fn bind_resource(ctx, path, idempotency_key, body) -> Result<Response, ApiError>;
async fn delete_connection(ctx, path, if_match, idempotency_key)
    -> Result<Response, ApiError>;
async fn delete_context_membership(ctx, path, if_match, idempotency_key)
    -> Result<Response, ApiError>;
async fn list_entity_resources(ctx, path, query) -> Result<Response, ApiError>;
async fn get_resource(ctx, path) -> Result<Response, ApiError>;
async fn get_resource_binding(ctx, path) -> Result<Response, ApiError>;
async fn stream_binding_content(ctx, path, range) -> Result<Response, ApiError>;
async fn revoke_resource_binding(ctx, path, if_match, idempotency_key)
    -> Result<Response, ApiError>;
```

## 规则

- handler 不持有 Store，不调用 adapter。
- handler 不自行判断权限；它必须传完整 context，让 service 强制判断。
- handler 按 OpenAPI endpoint 逐项提取 precondition：正式 create 要求 `Idempotency-Key`；更新/删除已有版本同时要求 `Idempotency-Key + If-Match`；首次 create 不虚构 If-Match。缺失必需 header 时在进入 service 前拒绝。
- create_connection/create_connection_draft/create_context_scope 成功固定返回 201；delete_connection 返回带 mutation body 的 200，不使用 204。所有 ETag/Location 只按 OpenAPI 声明设置。
- 长操作使用 OpenAPI 的 status-discriminated response；202 是正常响应而非 `ApiError`，body 由具体用例固定为 `OperationStatusDto` 或 committed-mutation DTO，且必须设置 `Location`。
- 所有 formal-mutation handler 穷举 shared/service-specific outcome。`Completed` 才返回200/201与业务ETag；`InProgress`返回202 + OperationStatusDto/Location且不伪造业务ETag；`Failed`通过唯一 `durable_operation_failure_problem` mapper返回 `OperationFailureProblemDetails`。该mapper按public error-code表确定HTTP status，并强制复制同一operation ID、code、retryable、request ID；ExistingFailed replay不得换status或丢字段。reservation前错误仍走普通ProblemDetails。
- 日志只记录 ID 和 code，不记录 secret、文件内容或敏感 PropertyFact。
- upload content handler 是唯一非 JSON body 的 MVP handler；它只施加 transport limits/backpressure 并把抽象 ByteStream 交给 ResourceService，不缓冲完整文件、不直接调用 ObjectStore。
- complete_upload 将 `CompleteUploadOutcome::Completed` 映射 200，将 `InProgress` 映射 202 + Location/OperationStatus；InProgress 是正常结果，不进入 ApiError mapper。
- approve_connection_draft 对 sealed outcome 显式匹配：Completed -> `200 ConnectionMutationResultDto`；InProgress -> `202 OperationStatusDto + Location`；ManualReview -> `409 ProblemDetails(CONNECTION_APPROVAL_MANUAL_REVIEW)`。ManualReview 是预期 use-case outcome，不先伪装成 `GraphServiceError`。
- add/delete context membership 显式匹配 `ContextEdgeExecutionOutcome`：CommittedEdge(Applied) -> `200 ContextMembershipMutationResultDto`；CommittedEdge(Pending) -> `202 ContextMembershipAcceptedDto(ContextMembershipMutationResultDto) + Location`；AwaitingCommit -> `202 ContextMembershipAcceptedDto(OperationStatusDto) + Location`。202 不声明 ETag，因为 AwaitingCommit 尚无 Edge；DELETE 必须返回 body，不能改成 204。handler 不把 pending projection 同步补写成 membership，也不为 AwaitingCommit 伪造 Edge。
- list_context_members 固定只映射 Active membership，并为每个 item 签发 opaque membership ETag；delete_context_membership 只验证并消费该 token，不能信任客户端提交 membership revision/generation/source identity 字段，也不为列表逐项加载 source Edge。
- get_operation_status 将 `ManualReview` 作为 `200 OperationStatusDto(state=manual_review)` 返回；只有读取操作本身失败才进入 ApiError mapper。
- get_operation_status 必须先调用 DTO 层 `operation_status_request(RequestContext, path OperationId)`；handler 不能用 struct literal 构造 `GetOperationStatusRequest`。随后只调用 `OperationApplicationService::get_status`，并通过 `OperationStatusView::into_wire_parts` 的统一 mapper 返回。`OperationServiceError::{NotFound, TemporarilyUnavailable, IntegrityViolation}` 稳定映射 404/503/500，禁止把 port error source/文本写入 Problem Details。
- list_entity_resources 使用显式 mapper：`ResourceBindingView -> ResourceBindingDto`、`ResourceView -> ResourceDto`、`EntityResourceItemView -> EntityResourceItemDto`。`EntityResourcePageView.items` 保持 service 已按 Binding page 排好的顺序，opaque `next_cursor` 原样写入 `EntityResourcePageDto.next_cursor`；handler 不再读取 Store、补 Resource 或发起逐项权限检查。
- `ResourceDto.redacted_field_ids` 来自 service 已执行的 `ResourceReadObligations`；空集合固定编码为空数组，handler 不得重新填回已过滤 metadata。locator、policy ID、source operation、actor 与内部 object fields 没有 DTO 映射。

## 错误映射

```text
Parse/validation       -> 400 / VALIDATION_FAILED
Unauthenticated        -> 401
Forbidden/not visible  -> 404 by default
Missing If-Match       -> 428 / PRECONDITION_REQUIRED
If-Match mismatch      -> 412 / PRECONDITION_FAILED
Domain revision race   -> 409 / VERSION_CONFLICT
Duplicate Connection   -> 409 / CONNECTION_ALREADY_EXISTS
Cardinality occupied   -> 409 / CARDINALITY_CONFLICT
Draft already approved -> 409 / DRAFT_ALREADY_APPROVED
Membership exists      -> 409 / CONTEXT_MEMBERSHIP_ALREADY_EXISTS
Projection source stale -> 409 / PROJECTION_STALE
Approval manual review -> 409 / CONNECTION_APPROVAL_MANUAL_REVIEW
Governance blocked     -> 422 / GOVERNANCE_BLOCKED
Store unavailable      -> 503
Unexpected             -> 500 + request_id
```

## 非目标

- 不组合 Entity、Connection 和 Resource；该工作属于 Display/Context service。
- 不执行可信写入状态机。
- 不根据 Topic 名选择 handler。
- MVP 不存在 manual-repair handler/route；未来增加前必须先有独立 ADR，不能先暴露 evidence/capability。

## 可见性与依赖

- route handler 为 HTTP module 内 `pub(crate)`；解析/response helper 默认 private，只有 router 注册它们。
- 允许依赖 auth extractor、HTTP DTO/Problem mapper 和 application-service facade traits。
- 禁止依赖 Store port/concrete adapter、raw TrustEventStore、Mongo/S3 SDK 或 domain private mutation helper。

## TODO

1. 文件达到何种规模时拆成 resource-specific handlers。
2. 审计管理员接口与普通 API 的隔离方式。
