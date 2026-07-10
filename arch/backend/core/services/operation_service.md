# Operation Query Service

> 对应未来文件：`backend/src/services/operation_service.rs`
> 状态：架构草案；为 REST、前端轮询与 MCP 提供唯一的脱敏 operation status 读取边界。

## 职责

- 认证后授权读取一个 tenant 内的 operation status。
- 将内部 `OperationState`、恢复/投影 marker 和稳定失败信息映射为公开、可轮询的 `OperationStatusView`。
- 为 Graph Context、Upload complete、Action 等返回 `202 + Location` 的流程提供统一 read-your-write 等待入口。
- 隐藏 recovery plan、lease/fence、Trust hash、object locator、内部 marker 与数据库错误。

## 数据结构与不变量

```rust
use std::future::Future;

pub struct GetOperationStatusRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    operation_id: OperationId,
}

pub enum PublicOperationState {
    Accepted,
    AwaitingAuthorizedRetry,
    Applying,
    PostCommitPending,
    Committed,
    Projecting,
    Completed,
    Failed,
    RecoveryRequired,
    ManualReview,
}

pub struct OperationStatusView {
    operation_id: OperationId,
    state: PublicOperationState,
    accepted_at: Timestamp,
    completed_at: Option<Timestamp>,
    correlation_id: CorrelationId,
    progress_basis_points: Option<u16>,
    retryable: Option<bool>,
    error_code: Option<PublicOperationErrorCode>,
}

/// durable Failed 的非可选、可安全映射视图。
pub struct OperationFailureView {
    operation_id: OperationId,
    error_code: PublicOperationErrorCode,
    retryable: bool,
}

/// 所有正式 mutation 的共享应用层返回边界；R 是该用例的 completed payload
///（通常为 `OperationReceipt<View>`），不是 wire DTO。
pub enum ApplicationMutationOutcome<R> {
    Completed(R),
    InProgress(OperationStatusView),
    Failed(OperationFailureView),
}

pub(crate) struct OperationService<O, P> {
    operations: Arc<O>,
    permission: Arc<P>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OperationServiceError {
    NotFound,
    TemporarilyUnavailable,
    IntegrityViolation,
}

impl GetOperationStatusRequest {
    pub(crate) fn checked(
        tenant_id: TenantId,
        actor: ActorContext,
        operation_id: OperationId,
    ) -> Result<Self, OperationServiceError> {
        if actor.tenant_id() != &tenant_id {
            return Err(OperationServiceError::NotFound);
        }
        Ok(Self { tenant_id, actor, operation_id })
    }
}

impl OperationStatusView {
    pub fn operation_id(&self) -> &OperationId;
    pub fn state(&self) -> &PublicOperationState;
    pub fn accepted_at(&self) -> &Timestamp;
    pub fn completed_at(&self) -> Option<&Timestamp>;
    pub fn correlation_id(&self) -> &CorrelationId;
    pub fn progress_basis_points(&self) -> Option<u16>;
    pub fn retryable(&self) -> Option<bool>;
    pub fn error_code(&self) -> Option<&PublicOperationErrorCode>;

    pub(crate) fn into_wire_parts(self) -> (
        OperationId,
        PublicOperationState,
        Timestamp,
        Option<Timestamp>,
        CorrelationId,
        Option<u16>,
        Option<bool>,
        Option<PublicOperationErrorCode>,
    );
}

impl OperationFailureView {
    pub(crate) fn from_failed_status(
        status: OperationStatusView,
    ) -> Result<Self, OperationServiceError>;
    pub fn operation_id(&self) -> &OperationId;
    pub fn error_code(&self) -> &PublicOperationErrorCode;
    pub fn retryable(&self) -> bool;
    pub(crate) fn into_wire_parts(self)
        -> (OperationId, PublicOperationErrorCode, bool);
}
```

- `Reserved`、`IntentRecorded` 对外映射为 `Accepted`；不能暴露内部 reservation/intent 时序。
- `ManualReview` 是正常可观察状态，不映射成 transport error。`Completed`/`Failed` 是终态；`AwaitingAuthorizedRetry` 表示同一幂等请求必须重新经过正常认证授权，客户端不能要求后台代替 actor 执行。
- `error_code` 只能来自公开 allowlist；内部异常、Mongo/S3 文本、治理证据与敏感 target 信息不得透出。
- 无权限与不存在统一为 `NotFound`。请求 tenant 来自认证上下文，不能由 body 覆盖。
- status 读取不构造写 capability，不续租 recovery/repair fence，也不改变 operation revision。
- `OperationFailureView::from_failed_status` 只接受 `state=Failed` 且 `error_code/retryable` 都存在的 status；其他组合是 integrity violation。由此 HTTP/MCP 的 durable failure 永远具有非空 operation ID、public code 与 retryability，不复用字段可空的轮询 DTO。
- `ApplicationMutationOutcome<R>` 是 Topic/Entity/Graph/Resource/Action formal mutation 的共享边界；专用用例可以在外层增加 `ManualReview` 或 committed-edge/pending-projection variant，但不能删除三种基础结果。

## 接口设计

```rust
impl<O, P> OperationService<O, P>
where
    O: OperationStore + Send + Sync,
    P: PermissionEngine + Send + Sync,
{
    pub(crate) fn new(operations: Arc<O>, permission: Arc<P>) -> Self;

    pub(crate) async fn get_status(
        &self,
        request: GetOperationStatusRequest,
    ) -> Result<OperationStatusView, OperationServiceError>;
}

pub(crate) trait OperationApplicationService: Send + Sync {
    fn get_status(
        &self,
        request: GetOperationStatusRequest,
    ) -> impl Future<Output = Result<OperationStatusView, OperationServiceError>> + Send;
}

impl<O, P> OperationApplicationService for OperationService<O, P>
where
    O: OperationStore + Send + Sync,
    P: PermissionEngine + Send + Sync,
{
    fn get_status(
        &self,
        request: GetOperationStatusRequest,
    ) -> impl Future<Output = Result<OperationStatusView, OperationServiceError>> + Send {
        OperationService::<O, P>::get_status(self, request)
    }
}
```

固定流程：构造 `PermissionAction::ReadOperationStatus` 请求 → PermissionEngine 返回绑定 tenant/actor/operation target 的 `AuthorizedRead` → `OperationStore::get_status` point read → allowlist 映射 `OperationStatusSnapshot` → DTO mapper。Service 不先匿名读取 operation 再决定权限，也不把 `PendingOperation` 整体交给 HTTP。

facade 统一以 Rust 1.75+ 稳定的 RPITIT 表达异步方法，并显式要求返回 `Future + Send`；不使用原生 trait `async fn` 隐含一个无法由 trait 调用方声明 `Send` 的 future。该 trait 有意不做 `dyn` object：`HttpState` 使用静态泛型，避免每次调用 Box/分配；若未来必须动态装配，另立返回 `Pin<Box<dyn Future + Send>>` 的 object-safe adapter，不能静默改变本 trait。

`OperationServiceError` 是稳定、无载荷的跨 service 边界：permission deny/operation 不存在/tenant 不匹配统一为 `NotFound`，port 的可重试基础设施失败统一为 `TemporarilyUnavailable`，不可能的状态组合或非 allowlist public error code 为 `IntegrityViolation`。Mongo/permission 原始错误不能进入枚举字段或日志外泄。

formal-mutation service 遇到 Gateway `InProgress/Failed` 时，都用 durable winner operation ID 调同一个 `OperationApplicationService::get_status`。前者直接形成 shared `InProgress`；后者还必须经 `OperationFailureView::from_failed_status` 收紧可选字段后形成 shared `Failed`。若 Gateway stable status与查询结果的operation/state不一致则fail closed为integrity error，不能相信caller临时构造的失败信息。

## 对内与对外可见性

| 内容 | 可见性 | 原因 |
|---|---|---|
| request、public state、status/failure view、ApplicationMutationOutcome、稳定 service error | `pub` + checked/read-only API | HTTP/MCP driving adapter 映射，不能构造 tenant/actor 不一致请求 |
| concrete `OperationService<O,P>` 与构造器 | `pub(crate)` | 避免把 adapter 泛型作为公共 Rust SDK；只由 bootstrap 组装 |
| `OperationApplicationService` | `pub(crate)` | router generic facade/test fake |
| internal-state mapper、错误 allowlist | private | 防止 adapter 各自泄漏不同字段 |
| `PendingOperation`、recovery plan、lease/fence | 不返回 | 只属于 operation/recovery 内部流程 |

## 依赖允许与禁止

允许依赖 core IDs/control、PermissionEngine、OperationStore 的脱敏 status query。禁止依赖 TrustEventStore 原文、Mongo document、HTTP types、SSE source、Graph/Resource Store 或任何 write issuer。

## 错误、并发与缓存

- point read 以 `(tenant_id, operation_id)` 唯一索引完成；状态可能在响应后继续前进，客户端按返回值决定是否轮询。
- HTTP 可为非终态返回短 `Retry-After`，但不得缓存跨 actor 响应；终态仍受 authorization 约束。
- Store unavailable 映射可重试 service error；permission deny/not found 映射统一不可见。
- operation status 是 current control projection，不是 Trust 审计导出；审计读取使用独立受治理接口。

## 非目标

- 不执行或取消 operation，不触发 recovery，不修改 projection。
- 不返回业务 mutation result；幂等 command replay 仍由原业务 endpoint/TrustGateway 负责。
- 不提供跨 tenant 全库 operation 列表或管理员审计搜索。

## TODO

1. 非终态默认 `Retry-After`、最大轮询频率与 retention 窗口。
2. 管理员 operation 列表/审计导出是否放入独立 admin service。
3. public error-code allowlist 与 OpenAPI 的生成同源方式。
