# `backend/src/http/dto.rs`

> 对应未来文件：`backend/src/http/dto.rs`
> 状态：架构草案；负责 wire DTO 与 application command/result 映射。

## 职责

- 承载或包装 OpenAPI 生成的 Rust types。
- 对输入做格式级校验并转换为领域 newtype/command。
- 将 service result 转换为权限过滤后的 response DTO。
- 统一 Problem Details body。

## 边界

```text
HTTP DTO -> parse/validate -> Service Command
Service Result -> redact/map -> HTTP DTO
```

领域类型不直接 derive HTTP 序列化作为公开合约，避免私有字段或新字段被意外暴露。

## Graph / Context / Operation DTO

Rust HTTP module 直接承载 OpenAPI 生成的以下类型，不另建字段不同的手写版本：

```rust
pub(crate) struct ConnectionMutationResultDto {
    connection: ConnectionDto,
    operation: OperationReceiptDto,
}

pub(crate) struct ConnectionDraftMutationResultDto {
    draft: ConnectionDraftDto,
    operation: OperationReceiptDto,
}

pub(crate) struct ContextScopeMutationResultDto {
    scope: ContextScopeDto,
    operation: OperationReceiptDto,
}

pub(crate) struct ContextMembershipMutationResultDto {
    operation_id: String,
    connection_id: String,
    connection_revision: u64,
    connection_state: ConnectionStateDto,
    generation: u64,
    projection_state: ContextProjectionStateDto,
}
```

`ConnectionDto` 映射公开 endpoint/type/state/properties/revision，并固定输出权限过滤后的 `redacted_property_ids`；不映射 constraint basis、endpoint key、cardinality slots 或 source operation。`ContextMembershipDto` 只从 Active list view 构造，公开 generation、source connection ID 与 opaque `etag`，不公开 source stream/sequence。`ContextEdgeExecutionOutcome::CommittedEdge` 才能映射 `ContextMembershipMutationResultDto`：mapper 从 checked outcome 的 mutation/generation读取公开值并丢弃内部 `ProjectionBarrier`，不得从barrier选另一份operation/connection identity；`AwaitingCommit` 必须改走 `OperationStatusDto` mapper，禁止填充占位 Connection ID/ETag。

`ConnectionPageDto` 与 `ContextMembershipPageDto` 保持 service 已授权的顺序并原样传递 opaque `next_cursor`；mapper 不按 ID 发起补查。`GraphContextDto` 只从 `AuthorizedGraphContext` 构造，应用预算截断标记并再次拒绝任何未脱敏 Entity/Connection 字段。

输入 mapper 固定组合 body、认证上下文和 transport precondition：

```text
CreateConnectionRequestDto + RequestContext + Idempotency-Key
  -> CreateConnectionRequest
CreateConnectionDraftRequestDto + RequestContext + Idempotency-Key
  -> CreateConnectionDraftRequest
ApproveConnectionDraftRequestDto + draft path + If-Match + Idempotency-Key
  -> ApproveConnectionDraftRequest(expected_draft_revision from If-Match)
CreateContextScopeRequestDto + RequestContext + Idempotency-Key
  -> CreateContextScopeRequest
AddContextMembershipRequestDto + scope path + RequestContext + Idempotency-Key
  -> AddToContextRequest
membership path + opaque If-Match + RequestContext + Idempotency-Key
  -> RemoveFromContextRequest(expected membership revision/generation/source from verified token)
```

membership item ETag 由 HTTP module 的 private authenticated codec 签发并验证，绑定 `(tenant, scope, entity, membership_revision, generation, source_connection_id)`；客户端只能原样回传。普通 revision ETag 与 membership token 不能互换；GraphService 验证 membership precondition 后再读取 source Edge 的当前 revision并执行 checked CAS，因此 list 不需要逐项读取 Edge。

Operation mapper 将 `Reserved | IntentRecorded` 收敛为公开 `accepted`，并显式映射 `AwaitingAuthorizedRetry -> awaiting_authorized_retry`、`ManualReview -> manual_review`。Approval handler 所需的三个 mapper 是 sealed：Completed -> `ConnectionMutationResultDto`，InProgress -> `OperationStatusDto`，ManualReview -> `ProblemDetails(code=CONNECTION_APPROVAL_MANUAL_REVIEW, operation_id, draft_id, reason_code)`。

Context 202 mapper 使用 OpenAPI 生成的 `ContextMembershipAcceptedDto` union：`CommittedEdge(Pending)` 映射 `ContextMembershipMutationResultDto` 分支，`AwaitingCommit` 映射 `OperationStatusDto` 分支。两种 schema 的 required fields 互斥可判别（`connection_id` 对 `state/accepted_at`）；mapper 不增加第三套内部 tag，也不为尚未 committed 的 Edge 伪造 ETag。

`OperationFailureView -> OperationFailureProblemDetails` 只有一个 checked mapper：它要求非空 operation ID、allowlisted public code与明确retryable，并通过全局纯函数得到HTTP status。adapter不能把 `StableOperationErrorCode` 的Debug文本、Store source或任意字符串直接写入code/detail；同一个view在重放时产生逐字段相同的失败扩展（request_id除外层当前请求值外）。

operation status 输入与输出都走唯一 checked/owned mapper，不允许 handler 直接初始化 private 字段：

```rust
pub(super) fn operation_status_request(
    context: RequestContext,
    operation_id: OperationId,
) -> Result<GetOperationStatusRequest, ApiError> {
    let tenant_id = context.actor().tenant_id().clone();
    let actor = context.into_actor();
    GetOperationStatusRequest::checked(tenant_id, actor, operation_id)
        .map_err(ApiError::from_operation_request)
}

pub(super) fn operation_status_dto(view: OperationStatusView) -> OperationStatusDto {
    let (operation_id, state, accepted_at, completed_at, correlation_id,
         progress_basis_points, retryable, error_code) = view.into_wire_parts();
    OperationStatusDto::from_checked_parts(
        operation_id, state, accepted_at, completed_at, correlation_id,
        progress_basis_points, retryable, error_code,
    )
}
```

`from_checked_parts` 只做 exhaustively matched enum/newtype 编码；没有 `serde_json::Value` 中转，也没有“未知内部状态原样输出”的 fallback。Graph/Resource 的 `InProgress` 使用同一个 `OperationStatusView -> OperationStatusDto` mapper。

Graph error mapper 固定：`ConnectionAlreadyExists -> CONNECTION_ALREADY_EXISTS`、`CardinalityConflict -> CARDINALITY_CONFLICT`、`DraftAlreadyApproved -> DRAFT_ALREADY_APPROVED`、active membership conflict -> `CONTEXT_MEMBERSHIP_ALREADY_EXISTS`，均为409；inactive tombstone与其source Edge不一致映射`409 PROJECTION_STALE`并要求重读，不能假装已安全re-add。If-Match缺失/失配仍分别是428/412。

## 输入约束

- 客户端不能提交 actor、tenant 授权结果、AuthorizationProof、可信时间、fact provenance 或 storage pointer。
- ID、timestamp、cursor、checksum 和 media type 在 DTO 层完成语法解析。
- 业务不变量仍由 domain/service 校验，DTO 校验不能替代它。
- `ResourceDto.redacted_field_ids` 与现有 Resource mapper 保持原样且始终存在；Graph mapper 不复用或覆盖 Resource 的 redaction 结果。

## 可见性

- Wire DTO 在 HTTP module 内 `pub(crate)`；生成的 contract types 可按生成器需要公开。
- 映射函数默认 private 或 `pub(super)`。
- `ProblemDetails` 可在 http module 内共享。

## 依赖允许与禁止

允许依赖 OpenAPI 生成 types、serde/格式 parser、领域 newtype 与 application command/result 的公开映射面。禁止依赖 Store/adapter、Mongo/BSON、S3 SDK、permission signer、raw TrustEvent 或前端本地 view state。

## 非目标

- 不执行认证、授权、治理、领域 mutation 或数据库查询。
- 不把 wire DTO 当作领域 aggregate 或持久化 document。
- MVP 不定义 manual-repair request/response DTO；任何 plan hash、prepared Edge ID、capability/evidence 都不在 wire 中，未来扩展必须先有独立 ADR。

## TODO

1. OpenAPI Rust codegen 工具。
2. `serde` 字段命名与 unknown-field 策略。
3. 大 graph/display response 的 streaming 或压缩边界。
