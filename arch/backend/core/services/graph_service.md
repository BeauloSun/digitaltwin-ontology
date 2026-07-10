# Graph Service

> 对应未来文件：`backend/src/services/graph_service.rs`

## 职责

实现 ConnectionDraft、正式 ConnectionEdge、ContextScope/Membership 和有界图上下文查询。负责 endpoint/type/permission/governance 组合校验；StorageRegistry 与 EntityStore 仅用于解析/读取 endpoint，不保存 adjacency。

## 数据结构与不变量

```rust
use std::future::Future;

pub(crate) struct GraphService<M, E, G, P, W, R, O> {
    metadata: Arc<M>,
    entities: Arc<E>,
    graph: Arc<G>,
    permission: Arc<P>,
    trust_gateway: Arc<W>,
    registry: Arc<R>,
    operations: Arc<O>,
}

pub struct CreateConnectionRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    source_entity_id: EntityId,
    connection_type_id: ConnectionTypeId,
    target_entity_id: EntityId,
    properties: ConnectionPropertyInput,
    idempotency_key: IdempotencyKey,
}

pub struct CreateConnectionDraftRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    source_entity_id: EntityId,
    target_entity_id: EntityId,
    suggested_connection_type_id: Option<ConnectionTypeId>,
    natural_language_relation: String,
    evidence_refs: BTreeSet<EvidenceRef>,
    idempotency_key: IdempotencyKey,
}

pub struct DeprecateConnectionRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    connection_id: ConnectionId,
    expected_revision: Revision,
    idempotency_key: IdempotencyKey,
}

pub struct CreateContextScopeRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    hub_entity_id: EntityId,
    name: String,
    allowed_member_topic_ids: BTreeSet<TopicId>,
    default_connection_type_id: ConnectionTypeId,
    permission_scope_id: Option<PermissionScopeId>,
    max_default_depth: u8,
    max_default_members: u32,
    idempotency_key: IdempotencyKey,
}

pub struct AddToContextRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    context_scope_id: ContextScopeId,
    entity_id: EntityId,
    connection_type_id: Option<ConnectionTypeId>,
    idempotency_key: IdempotencyKey,
}

pub struct ApproveConnectionDraftRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    draft_id: ConnectionDraftId,
    connection_type_id: ConnectionTypeId,
    expected_draft_revision: Revision,
    idempotency_key: IdempotencyKey,
}

pub type ConnectionPropertyView = BTreeMap<PropertyId, PropertyValue>;

pub struct ConnectionView {
    connection_id: ConnectionId,
    connection_type_id: ConnectionTypeId,
    source_entity_id: EntityId,
    target_entity_id: EntityId,
    context_scope_id: Option<ContextScopeId>,
    context_membership_generation: Option<MembershipGeneration>,
    category: EdgeCategory,
    state: ConnectionState,
    properties: ConnectionPropertyView,
    redacted_property_ids: BTreeSet<PropertyId>,
    confidence_basis_points: Option<u16>,
    source_draft_id: Option<ConnectionDraftId>,
    revision: Revision,
    created_at: Timestamp,
    updated_at: Timestamp,
}

pub struct ConnectionDraftView {
    draft_id: ConnectionDraftId,
    source_entity_id: EntityId,
    target_entity_id: EntityId,
    suggested_connection_type_id: Option<ConnectionTypeId>,
    natural_language_relation: String,
    evidence_refs: Vec<EvidenceRef>,
    status: DraftStatus,
    revision: Revision,
    approved_connection_id: Option<ConnectionId>,
    approval_operation_id: Option<OperationId>,
    created_at: Timestamp,
    expires_at: Option<Timestamp>,
    updated_at: Timestamp,
}

pub struct ContextScopeView {
    context_scope_id: ContextScopeId,
    hub_entity_id: EntityId,
    name: String,
    allowed_member_topic_ids: BTreeSet<TopicId>,
    default_connection_type_id: ConnectionTypeId,
    permission_scope_id: Option<PermissionScopeId>,
    max_default_depth: u8,
    max_default_members: u32,
    revision: Revision,
}

pub struct ContextMembershipView {
    membership_id: ContextMembershipId,
    context_scope_id: ContextScopeId,
    entity_id: EntityId,
    hub_entity_id: EntityId,
    membership_type: MembershipType,
    state: MembershipState,
    generation: MembershipGeneration,
    source_connection_id: ConnectionId,
    membership_revision: Revision,
    precondition: ContextMembershipPrecondition,
}

pub(crate) struct AuthorizedGraphContext {
    root_entity_id: EntityId,
    members: Vec<EntitySummary>,
    connections: Vec<ConnectionView>,
    truncated: bool,
    permission_obligations: Vec<Obligation>,
}

/// `*MutationResult` 是已经 committed 的 receipt；`*MutationOutcome` 直接
/// 复用共享 `ApplicationMutationOutcome`，保留 Completed/InProgress/Failed。
pub type ConnectionMutationResult = OperationReceipt<ConnectionView>;
pub type ConnectionMutationOutcome =
    ApplicationMutationOutcome<ConnectionMutationResult>;
pub type ConnectionDraftMutationResult = OperationReceipt<ConnectionDraftView>;
pub type ConnectionDraftMutationOutcome =
    ApplicationMutationOutcome<ConnectionDraftMutationResult>;
pub type ContextScopeMutationResult = OperationReceipt<ContextScopeView>;
pub type ContextScopeMutationOutcome =
    ApplicationMutationOutcome<ContextScopeMutationResult>;

pub struct ListConnectionsRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    entity_id: EntityId,
    direction: TraversalDirection,
    connection_type_ids: BTreeSet<ConnectionTypeId>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct GetContextScopeRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    context_scope_id: ContextScopeId,
}

pub struct ListContextMembersRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    context_scope_id: ContextScopeId,
    topic_ids: BTreeSet<TopicId>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct ContextMembershipPrecondition {
    membership_revision: Revision,
    generation: MembershipGeneration,
    source_connection_id: ConnectionId,
}

pub struct RemoveFromContextRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    context_scope_id: ContextScopeId,
    entity_id: EntityId,
    expected: ContextMembershipPrecondition,
    idempotency_key: IdempotencyKey,
}

pub struct GetGraphContext {
    tenant_id: TenantId,
    actor: ActorContext,
    entity_id: EntityId,
    options: GraphContextOptions,
}

pub enum ApproveDraftOutcome {
    Completed(ConnectionMutationResult),
    InProgress(OperationStatusView),
    Failed(OperationFailureView),
    ManualReview {
        operation_id: OperationId,
        draft_id: ConnectionDraftId,
        reason_code: ApprovalManualReviewCode,
    },
}

pub struct ContextEdgeMutationOutcome {
    mutation: ConnectionMutationResult,
    generation: MembershipGeneration,
    projection: ContextMembershipProjectionState,
    barrier: ProjectionBarrier,
}

pub enum ContextMembershipProjectionState { Pending, Applied }

pub enum ContextEdgeExecutionOutcome {
    /// Edge result 已 durable；projection 可为 Pending 或 Applied。
    CommittedEdge(ContextEdgeMutationOutcome),
    /// Gateway 尚无 committed Edge receipt，不能产生 Connection DTO/ETag。
    AwaitingCommit(OperationStatusView),
    /// Gateway 已有 durable failed result；不再读取当前 membership/Edge 猜错误。
    Failed(OperationFailureView),
}

impl ContextEdgeMutationOutcome {
    pub(crate) fn after_committed_context_edge(
        mutation: ConnectionMutationResult,
        generation: MembershipGeneration,
    ) -> Result<Self, GraphServiceError>;
}

pub struct GraphContextOptions {
    max_depth: u8,
    max_nodes: u32,
    max_edges: u32,
    include_drafts: bool,
}
```

- TenantId 是所有 graph key 第一隔离维度。
- 正式 edge 必须引用 active type 和可读 endpoint；draft 不进入正式上下文。
- traversal 的 depth/node/edge/time budget 强制 clamp，客户端不能取消上限。
- 每一层 expansion 都要权限过滤；不能先获取整个图再过滤。
- Context-first：读取 Hub 时优先 membership，再选择性展开 semantic edge。
- `ConnectionView`/Draft/Scope/Membership view 是 service-level 已授权结果，不包含 endpoint key、cardinality slots、constraint basis、source stream/sequence 或 capability。已经 committed 的 `*MutationResult` 只包装一次 `OperationReceipt<View>`；public 方法返回可表达 terminal/in-progress 的 `*MutationOutcome`，禁止 receipt 内再套 receipt。
- 普通 mutation 直接返回共享 `ApplicationMutationOutcome<OperationReceipt<View>>`；approve/context 的专用 outcome 也保留等价的 `Completed/Committed`、`InProgress/AwaitingCommit`、`Failed` 三类基础结果。外层 `GraphServiceError` 只承载 reservation 前的静态输入/授权错误、status依赖故障或 fail-closed完整性错误，不能吞掉 durable failed operation。
- `ContextEdgeMutationOutcome` 只能由 checked constructor构造：它从receipt的required barrier set中提取唯一ContextMembership destination，并验证receipt operation ID、Connection ID/context scope/generation与barrier source+destination以及committed Edge内部generation一致；零个或多个匹配都属于integrity error。projection state也只由receipt state派生（Projecting=Pending，Completed=Applied），caller不能另传。DTO mapper只从mutation/generation读取公开identity，绝不从内部barrier选第二份值。
- `ContextMembershipPrecondition` 由上一条 membership projection 的 revision + generation + source connection ID 生成，HTTP 层编码成 opaque item ETag。remove 必须同时匹配三者；不需要逐项读取 source Edge 来生成 token。客户端 body 不提交这些内部字段，也不能只凭 entity ID 删除后来 re-add 的新 generation。

## 接口伪代码

```rust
impl<M, E, G, P, W, R, O> GraphService<M, E, G, P, W, R, O>
where M: MetadataStore, E: EntityStore, G: GraphStore,
      P: PermissionEngine,
      W: TrustOperationGateway,
      R: StorageRegistryAccess,
      O: OperationApplicationService {
    pub(crate) fn new(
        metadata: Arc<M>,
        entities: Arc<E>,
        graph: Arc<G>,
        permission: Arc<P>,
        trust_gateway: Arc<W>,
        registry: Arc<R>,
        operations: Arc<O>,
    ) -> Self;

    pub(crate) async fn create_draft(&self, req: CreateConnectionDraftRequest)
        -> Result<ConnectionDraftMutationOutcome, GraphServiceError>;
    pub(crate) async fn approve_draft(&self, req: ApproveConnectionDraftRequest)
        -> Result<ApproveDraftOutcome, GraphServiceError>;
    pub(crate) async fn create_connection(&self, req: CreateConnectionRequest)
        -> Result<ConnectionMutationOutcome, GraphServiceError>;
    pub(crate) async fn deprecate_connection(&self, req: DeprecateConnectionRequest)
        -> Result<ConnectionMutationOutcome, GraphServiceError>;
    pub(crate) async fn create_context_scope(&self, req: CreateContextScopeRequest)
        -> Result<ContextScopeMutationOutcome, GraphServiceError>;
    pub(crate) async fn add_to_context(&self, req: AddToContextRequest)
        -> Result<ContextEdgeExecutionOutcome, GraphServiceError>;
    pub(crate) async fn remove_from_context(&self, req: RemoveFromContextRequest)
        -> Result<ContextEdgeExecutionOutcome, GraphServiceError>;
    pub(crate) async fn list_connections(&self, req: ListConnectionsRequest)
        -> Result<Page<ConnectionView>, GraphServiceError>;
    pub(crate) async fn get_context_scope(&self, req: GetContextScopeRequest)
        -> Result<ContextScopeView, GraphServiceError>;
    pub(crate) async fn list_context_members(&self, req: ListContextMembersRequest)
        -> Result<Page<ContextMembershipView>, GraphServiceError>;
    pub(crate) async fn get_entity_context(&self, query: GetGraphContext)
        -> Result<AuthorizedGraphContext, GraphServiceError>;
}
```

## HTTP composition facade

```rust
pub(crate) trait GraphApplicationService: Send + Sync {
    fn create_draft(&self, req: CreateConnectionDraftRequest)
        -> impl Future<Output = Result<ConnectionDraftMutationOutcome, GraphServiceError>> + Send;
    fn approve_draft(&self, req: ApproveConnectionDraftRequest)
        -> impl Future<Output = Result<ApproveDraftOutcome, GraphServiceError>> + Send;
    fn create_connection(&self, req: CreateConnectionRequest)
        -> impl Future<Output = Result<ConnectionMutationOutcome, GraphServiceError>> + Send;
    fn deprecate_connection(&self, req: DeprecateConnectionRequest)
        -> impl Future<Output = Result<ConnectionMutationOutcome, GraphServiceError>> + Send;
    fn list_connections(&self, req: ListConnectionsRequest)
        -> impl Future<Output = Result<Page<ConnectionView>, GraphServiceError>> + Send;
    fn create_context_scope(&self, req: CreateContextScopeRequest)
        -> impl Future<Output = Result<ContextScopeMutationOutcome, GraphServiceError>> + Send;
    fn get_context_scope(&self, req: GetContextScopeRequest)
        -> impl Future<Output = Result<ContextScopeView, GraphServiceError>> + Send;
    fn list_context_members(&self, req: ListContextMembersRequest)
        -> impl Future<Output = Result<Page<ContextMembershipView>, GraphServiceError>> + Send;
    fn add_to_context(&self, req: AddToContextRequest)
        -> impl Future<Output = Result<ContextEdgeExecutionOutcome, GraphServiceError>> + Send;
    fn remove_from_context(&self, req: RemoveFromContextRequest)
        -> impl Future<Output = Result<ContextEdgeExecutionOutcome, GraphServiceError>> + Send;
    fn get_entity_context(&self, req: GetGraphContext)
        -> impl Future<Output = Result<AuthorizedGraphContext, GraphServiceError>> + Send;
}

impl<M, E, G, P, W, R, O> GraphApplicationService
    for GraphService<M, E, G, P, W, R, O>
where
    M: MetadataStore + Send + Sync,
    E: EntityStore + Send + Sync,
    G: GraphStore + Send + Sync,
    P: PermissionEngine + Send + Sync,
    W: TrustOperationGateway + Send + Sync,
    R: StorageRegistryAccess + Send + Sync,
    O: OperationApplicationService + Send + Sync,
{
    fn create_draft(&self, req: CreateConnectionDraftRequest)
        -> impl Future<Output = Result<ConnectionDraftMutationOutcome, GraphServiceError>> + Send
        { GraphService::create_draft(self, req) }
    fn approve_draft(&self, req: ApproveConnectionDraftRequest)
        -> impl Future<Output = Result<ApproveDraftOutcome, GraphServiceError>> + Send
        { GraphService::approve_draft(self, req) }
    fn create_connection(&self, req: CreateConnectionRequest)
        -> impl Future<Output = Result<ConnectionMutationOutcome, GraphServiceError>> + Send
        { GraphService::create_connection(self, req) }
    fn deprecate_connection(&self, req: DeprecateConnectionRequest)
        -> impl Future<Output = Result<ConnectionMutationOutcome, GraphServiceError>> + Send
        { GraphService::deprecate_connection(self, req) }
    fn list_connections(&self, req: ListConnectionsRequest)
        -> impl Future<Output = Result<Page<ConnectionView>, GraphServiceError>> + Send
        { GraphService::list_connections(self, req) }
    fn create_context_scope(&self, req: CreateContextScopeRequest)
        -> impl Future<Output = Result<ContextScopeMutationOutcome, GraphServiceError>> + Send
        { GraphService::create_context_scope(self, req) }
    fn get_context_scope(&self, req: GetContextScopeRequest)
        -> impl Future<Output = Result<ContextScopeView, GraphServiceError>> + Send
        { GraphService::get_context_scope(self, req) }
    fn list_context_members(&self, req: ListContextMembersRequest)
        -> impl Future<Output = Result<Page<ContextMembershipView>, GraphServiceError>> + Send
        { GraphService::list_context_members(self, req) }
    fn add_to_context(&self, req: AddToContextRequest)
        -> impl Future<Output = Result<ContextEdgeExecutionOutcome, GraphServiceError>> + Send
        { GraphService::add_to_context(self, req) }
    fn remove_from_context(&self, req: RemoveFromContextRequest)
        -> impl Future<Output = Result<ContextEdgeExecutionOutcome, GraphServiceError>> + Send
        { GraphService::remove_from_context(self, req) }
    fn get_entity_context(&self, req: GetGraphContext)
        -> impl Future<Output = Result<AuthorizedGraphContext, GraphServiceError>> + Send
        { GraphService::get_entity_context(self, req) }
}
```

generic `GraphService<M,E,G,P,W,R,O>` 实现该facade，供router generic bound/test fake使用；不能用一个未类型化`execute(name, json)`代替逐项方法。facade 与 Operation service 一样统一使用 Rust 1.75+ RPITIT，所有返回 future 显式 `Send`，适用于 Tokio multi-thread executor；它有意不是 object-safe，Router 继续静态泛型分发。

operation status 依赖错误必须稳定收敛，不能把 `OperationServiceError` 原样塞进带任意 source 的公开 error：

```rust
impl GraphServiceError {
    fn from_operation_status(error: OperationServiceError) -> Self {
        match error {
            OperationServiceError::NotFound => Self::OperationStatusNotVisible,
            OperationServiceError::TemporarilyUnavailable => Self::DependencyUnavailable,
            OperationServiceError::IntegrityViolation => Self::IntegrityViolation,
        }
    }
}
```

三个 variant 的 HTTP 映射固定为 404、503、500；不得把 status lookup 的 404 降级为临时构造的 `InProgress` view。所有 formal mutation 共用一个 exhaustive mapper：`TrustExecutionOutcome::Completed(receipt)` 映射 `ApplicationMutationOutcome::Completed`；`InProgress(progress)` 必须拆出 durable `status + committed`，若 committed 存在先核对 operation/target/result identity，再用 `status.operation_id()` 构造 checked `GetOperationStatusRequest` 查询统一 view并映射 `ApplicationMutationOutcome::InProgress`；`Failed(failure)` 同样以 durable winner operation ID查询统一status，核对 `state=Failed` 与 stable code/retryable 后经 `OperationFailureView::from_failed_status` 映射 `ApplicationMutationOutcome::Failed`。approve/context 的专用 outcome复用同一验证规则后再投影为各自variant。service 不从旧 reservation类型、不完整receipt或当前aggregate状态猜测 outcome。

Graph mutation 的 `AppliedMutation` 不声明 domain post-commit marker，调用 Gateway 时传 `no_domain_post_commit`；该 fail-closed callback 若收到任何 `DomainPostCommitTask` 必须返回 `UnexpectedMarker`，使不可能的 durable marker 无法被静默 ack，Graph 只声明精确 projection destinations。Context add/remove 的 `InProgress(progress)` 只有在 `committed: Some(receipt)` 且 checked `ContextEdgeMutationOutcome` 能从 receipt 唯一 barrier 构造时，才能返回“Edge committed、projection pending”的 202 mutation DTO；`committed: None` 不能伪造 Edge/ETag，必须返回统一 operation-status 202 分支。OpenAPI 使用 discriminated `ContextMembershipAcceptedDto` 覆盖这两种 202 body，不能降级为 409/500。

HTTP adapter 对 `ApproveDraftOutcome` 的映射是合约，不由 handler 临时猜测：

| outcome | HTTP | wire 语义 |
|---|---:|---|
| `Completed` | `200 OK` | 返回 operation receipt 与正式 Connection result；幂等 replay 仍为 200 |
| `InProgress` | `202 Accepted` | 返回 operation reference/status，`Location: /operations/{operation_id}`；不得返回伪成功 Connection |
| `Failed` | stable code 对应的 4xx/5xx | 返回 durable operation failure，保留 `operation_id`、公开 error code 与 retryable；同 key replay 不重读 Draft |
| `ManualReview` | `409 Conflict` | Problem code=`CONNECTION_APPROVAL_MANUAL_REVIEW`，扩展字段含 `operation_id`、`draft_id`、稳定 `reason_code` |

cardinality/重复 Edge/通过 precondition 后发生的领域 revision race 仍按各自 409 Problem code 表达，不能混成 `ManualReview`；HTTP `If-Match` 本身不匹配仍遵循全局合约返回 412。`ApproveDraftOutcome` 是 service 的 sealed use-case result；GraphStore 的 `ApprovalCommitResult` 不直接进入 wire。

Context add/remove 对 `CommittedEdge` DTO 公开 `operation_id`、source `connection_id`/revision/state、`generation` 与 `projection_state`，不公开内部 stream/checkpoint。`projection_state=Pending` 映射 `202 + Location: /operations/{id}`；`Applied` 或 completed idempotent replay 映射 `200`。`AwaitingCommit` 映射 `202 OperationStatusDto + Location`，绝不构造 source Edge 字段；`Failed` 映射 durable operation failure，不能为得到 Connection DTO 再读当前Edge。由于 mutation 成功时必须返回 Edge/operation/barrier 信息，DELETE 不使用无 body 的 `204`。MVP 不公开 manual-repair endpoint；`manual_review` 只能作为 operation/draft 的可观察冻结状态。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| request/result/options/error | `pub` 类型 + read-only getters | REST/MCP mapper 调用；字段不允许 driving adapter 直接改写 |
| concrete `GraphService<...>`、构造器与 facade | `pub(crate)` | bootstrap/router 静态组合；不让私有 operation facade 成为公共泛型 bound |
| authorized graph context | `pub(crate)`，由 Display 映射 | 防止绕过最终脱敏 |
| endpoint/type validation helper | `pub(crate)` | Action/Context 用例复用 |
| GraphStore/Registry | private | driving adapter 不直连 |

## 依赖允许与禁止

允许依赖 Connection/Context/Entity只读模型、只读`OperationApplicationService`、Metadata/Entity/Graph ports、Permission、TrustOperationGateway、Registry access。禁止依赖raw TrustEventStore/OperationStore、Mongo query、专用图数据库、HTTP；禁止GraphService修改Entity PropertyFact。

## 读写流程与并发

所有 formal Graph mutation——create draft、approve draft、create/deprecate Connection、create ContextScope、add/remove Context membership——共享同一条不可交换的边界：先只做认证、对 request 中精确 target ID/action 的目标级授权，以及不访问 Store 的 syntax/size/ID/set-order/Unicode canonicalization；随后立即把 canonical command 与 hash 交给 `TrustOperationGateway::execute`。在 `execute` 前禁止读取 Draft/Edge/Scope/Entity/Topic/type/membership，禁止检查 If-Match、active schema、引用存在性、唯一性/cardinality 或治理策略。若细粒度授权依赖 owner/scope 等当前状态，也必须在 closure 读到快照后重新检查，不能借“授权”名义前移 mutable read。

Gateway 只有对 `ReservationResult::Acquired` 才 append intent并调用 `apply_after_intent` closure；所有 mutable reads、领域判断、recovery-plan 固化与 Store CAS 都在该 closure 内。`ExistingInProgress`、`ExistingPostCommit`、`ExistingCompleted`、`ExistingFailed` 不执行 closure，分别由 Gateway 验证后返回 status、补齐 post-commit、重放 receipt 或重放 durable failure。expected revision/precondition 必须进入 canonical command hash；因此响应丢失后以同 key、同 command、同旧 ETag 重试，先命中原 winner，而不会因 aggregate 已前进在 reserve 前误报 412。首次 owner 在 closure 内发现的 precondition/cardinality/governance rejection 通过 `MutationApplyError::Rejected` 写成 durable failed result；同 key 重试重放同一稳定错误。基于新状态发起新意图必须使用新的 idempotency key/command。

创建 Draft：外层只对 source/target ID 的 `CreateConnectionDraft` action 授权，并 canonicalize relation text、evidence set 与 optional type ID。Acquired closure 内才用 `try_join!` 解析/读取两个 endpoint与 optional ConnectionType，检查 tenant、可见性、active type/治理规则并插入 Draft；唯一冲突由 GraphStore 原子仲裁。Gateway outcome 经统一 mapper返回 `ConnectionDraftMutationOutcome`。

创建正式 Edge：外层只授权 source/target/type ID 对应 action并 canonicalize properties。Acquired closure 内使用 `try_join!` 并行执行 source pointer/body 读取链、target pointer/body 读取链和 ConnectionType 读取，随后检查 active schema、topic/direction/cardinality/governance，构造 `IndependentConnection` 并调用 `insert_independent_edge` CAS/唯一约束。并发 cardinality 必须由 Store 原子仲裁；Gateway outcome 返回 `ConnectionMutationOutcome`。

批准 Draft：外层只对 draft ID 的 approve action授权，并把 selected type ID、expected draft revision纳入 canonical command；不得先读 Draft。Acquired closure 内才读取 Draft、执行 If-Match、并行读取两个 endpoint和 selected active ConnectionType、复核动态治理，然后 `ConnectionDraft::approve` 生成同一 operation 下的 `ConnectionApproval`。closure 构造唯一 `ConnectionApprovalRecovery` step，插入 versioned envelope并由 protector计算 fingerprint/outer hash、加密后 CAS 到 OperationStore；再用同一 payload + outer hash构造 `ConnectionApprovalCommit`，只调用 `GraphStore::commit_draft_approval`。Store 返回两条记录后构造无 domain marker、含精确 projection destinations 的 `AppliedMutation`，并把 Gateway 提供的 `no_domain_post_commit` callback 交给 `execute`。Gateway 的 Completed/InProgress/Failed 经统一规则映射为 `ApproveDraftOutcome`/稳定 error；closure 发现 frozen manual-review 状态时形成 durable stable rejection，再映射 `ManualReview`，不能在 reserve 前直接返回。若中途崩溃，operation recovery只能取得 `AuthorizedRecoveryStep<ConnectionApprovalRecovery>` 并调用 sealed recovery port，不创建第二条 Edge。

创建 ContextScope：外层只授权 Hub ID 上的 create-scope action，并 canonicalize name、Topic ID set、default type ID、permission scope ID 与有界 limits。Acquired closure 内才读取 Hub、allowed Topics、ConnectionType和permission scope，检查 active/tenant/governance与 scope uniqueness，再执行 GraphStore insert CAS；Gateway outcome 返回 `ContextScopeMutationOutcome`。

add-to-context：外层只对 scope/entity/type target IDs 授权并 canonicalize command。Acquired closure 内才读取 Scope、Hub、member Entity/Topic、Context ConnectionType与 membership key。membership不存在时 generation=1；active 时 durable reject `CONTEXT_MEMBERSHIP_ALREADY_EXISTS`；inactive tombstone 只有在 source Edge point read确认同一 connection已 deprecated/revoked时，才能使用generation+1。tombstone 的 source checkpoint 已在 projection write时由 capability验证，durable tombstone本身证明该写完成，不依赖 operation-status服务；若 Edge仍 active、缺失或identity不一致则 fail closed。closure 创建携带 scope ID/generation的正式 Context Edge并提交 CAS。并发 add/re-add由与type无关的 membership slot unique index原子仲裁；service只从 Gateway outcome构造 `ContextEdgeExecutionOutcome`，即使 Edge已committed也不声称 membership同步可见。

删除 Connection：外层只对 connection ID 的 deprecate/revoke action授权，并把 expected revision纳入 canonical command；不得预读 Edge。Acquired closure 内才读取 current Edge、执行 If-Match与依赖快照的治理复核，在快照上调用 `edge.deprecate(expected, intent)` 或受治理的 `edge.revoke(expected, intent)`，再调用 `apply_edge_state_change` CAS并返回 result/outbox。HTTP DELETE 是 deprecate/revoke 语义，不物理删除历史，Gateway outcome返回 `ConnectionMutationOutcome`。

remove-from-context：HTTP adapter 解码 opaque If-Match 属于静态 canonicalization；外层只对 scope/entity ID 的 remove action授权。Acquired closure 内才 point-read active `(scope, entity)` membership并同时匹配 membership revision/generation/source connection ID，读取并授权依赖当前状态的 scope/member/source Edge，在该 Edge 上做 checked deprecate与 CAS；projector随后以相同 generation/source identity应用 `MembershipProjectionKind::Remove` tombstone。service从 Gateway outcome返回 source Edge mutation + barrier或统一 operation status，不返回同步 membership。不能直接删除 membership projection而保留active source Edge；旧generation/revision在 closure 内形成durable 412，不得删除新 re-add。

Graph DELETE 的语义已经固定：普通 API 只能把正式 Edge CAS 到 deprecated/revoked 状态并保留 operation/Trust 历史；不得从 handler、service 或普通 GraphStore 方法物理删除。物理 purge 只由独立 retention、legal-policy 或 tenant-teardown 流程在满足保留策略后执行，不复用 DELETE endpoint。

approval recovery 若能验证同一 intent、operation、lease、outer plan hash 与 `connection_draft.approval.commit.v1` payload fingerprint，必须优先向前补齐到 committed。无法安全判定时把 adapter marker 置为 `manual_review`，对外返回 `ApproveDraftOutcome::ManualReview` 并冻结普通 approve/reject/expire；不得退回裸 `OperationRecoveryCapability + ConnectionApprovalCommit`。

MVP 对 `manual_review` 采用 fail-closed：普通 approve/reject/expire 与自动 recovery 都冻结，HTTP 只返回稳定原因和 operation status。当前蓝图不提供“删除 prepared Edge/把 Draft 回滚 Proposed”的 repair API，因为该动作跨 Graph/Operation current state，若没有自身可恢复的持久化 saga，会在崩溃窗口重新激活原 approval。未来 admin-repair ADR 必须首先定义独立 Trust operation、durable fence、其自身 recovery plan 与 crash matrix；基线只允许使用原已验证 plan 向前完成，绝不回滚已经 visible 的 Edge。若业务上不再需要已完成 Edge，完成原 operation 后再执行独立 deprecate/revoke。

membership projector 从 committed Connection outbox 构造标准 source descriptor，并从可信 Context Edge payload读取 generation；它为 `(context_scope_id, entity_id)` 声明 deterministic membership destination，ProjectionWorker issuer 将标准 source + destination 一起签入基础 `ProjectionWriteCapability`。Upsert 时 capability 的 operation/Connection target/stream/sequence 必须与 change、snapshot envelope、membership 内部对应字段相等；generation 在 Edge payload/change/snapshot/membership 四处相等。Remove 做同样 source/destination 校验，并只更新相同 generation/source identity。Store 先比较 generation，再在同 generation 内比较 per-stream sequence；旧 generation 的 stream replay 永远不能覆盖新 generation。这里不修改 `ProjectionWriteCapability`，也不增加专用 wrapper。

Context list 是 eventual projection read，并固定只列 Active。`ContextEdgeMutationOutcome::barrier` 是 result commit时写入operation/outbox的精确 source+destination pair；Graph operation进入 `Projecting` 后，ProjectionWorker只有先持久化对应 generation/sequence，再用同一 `ProjectionWriteCapability` 调 `OperationStore::ack_projection_barrier`，最后一个 barrier清除时才原子进入 `Completed`。因此 read-your-write规则是：响应为 `Pending` 时轮询 `/operations/{operation_id}`；看到 `Completed` 后发起的正常 members/entity-contexts read必须包含add或排除remove。超时只影响等待，不撤销已committed Edge；API不提供绕过projection capability的“同步补写”。

查询 Context：authorize hub → load Scope/membership projection page → 批量解析/读取成员 → PermissionEngine batch filter → 有预算地展开 semantic edge → 再过滤 edge/property → 返回受控内部 context。

公开只读用例同样固定：`list_connections` 只消费 `AuthorizedQuery<AdjacencyQuery>` 并映射已过滤 page；`get_context_scope` 先 point authorize 后读取；`list_context_members` 只返回 Active projection，并为每项产生可用于 DELETE 的 precondition。它们不能从 HTTP handler 直连 GraphStore。

## 非目标

- 不执行无限图搜索或任意 graph query language。
- 不把所有同 Context Entity 自动互连。
- 不负责 Display layout/AI summary。
- 不把 Connection 放入 StorageRegistry。

## TODO

- BFS 位于 service 还是 adapter 的性能阈值。
- endpoint 批量 resolve/read port，避免 N+1。
- manual-review admin repair 的持久化 saga/fence/crash matrix、RBAC 与双人审批策略；定稿前不提供 repair port/HTTP route。
- graph query budget、cursor 和一致性语义。
- Project 创建时自动建 Scope 的 saga。
