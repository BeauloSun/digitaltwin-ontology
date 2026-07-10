# Graph Store Port

> 对应未来文件：`backend/src/ports/graph_store.rs`

## 职责

持久化 ConnectionEdge、ConnectionDraft、ContextScope，并维护可重建的 ContextMembership projection；提供数据库无关的正向/反向邻接及有界上下文读取。

## 数据结构与不变量

```rust
pub struct AdjacencyQuery {
    tenant_id: TenantId,
    entity_id: EntityId,
    direction: TraversalDirection,
    connection_type_ids: BTreeSet<ConnectionTypeId>,
    categories: BTreeSet<EdgeCategory>,
    states: BTreeSet<ConnectionState>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct ContextMemberQuery {
    tenant_id: TenantId,
    context_scope_id: ContextScopeId,
    topic_ids: BTreeSet<TopicId>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct ContextMembershipKey {
    tenant_id: TenantId,
    context_scope_id: ContextScopeId,
    entity_id: EntityId,
}

pub struct EntityContextQuery {
    tenant_id: TenantId,
    entity_id: EntityId,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct ConnectionDraftQuery {
    tenant_id: TenantId,
    endpoint_id: Option<EntityId>,
    statuses: BTreeSet<DraftStatus>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct ConnectionApprovalPlanPayload {
    approved_draft: ConnectionDraftSnapshot,
    edge: ConnectionSnapshot,
    approval_operation_id: OperationId,
}

pub struct ConnectionApprovalCommit {
    payload: ConnectionApprovalPlanPayload,
    recovery_plan_hash: ContentHash,
}

pub struct ConnectionApprovalRecovery {
    payload: ConnectionApprovalPlanPayload,
}

pub struct IndependentConnectionSnapshot(ConnectionSnapshot);
pub struct NewConnectionDraftSnapshot(ConnectionDraftSnapshot);
pub struct ConnectionStateChangeSnapshot(ConnectionSnapshot);
pub struct NonApprovalDraftChangeSnapshot(ConnectionDraftSnapshot);
pub struct ContextScopeSnapshot { /* ContextScope 可重建状态 */ }
pub struct ContextMembershipSnapshot {
    membership: ContextMembership,
    projection_source: MembershipProjectionSource,
}
pub struct ApprovalCommitResult {
    approved_draft: ConnectionDraftSnapshot,
    edge: ConnectionSnapshot,
    idempotent_replay: bool,
}

pub enum ApprovalManualReviewCode {
    RecoveryPlanUnavailable,
    RecoveryPlanIntegrityMismatch,
    ConflictingCurrentState,
    RecoveryAuthorizationExpired,
}

pub enum DraftReadResult {
    Ready(ConnectionDraftSnapshot),
    ApprovalInProgress {
        draft: ConnectionDraftSnapshot,
        operation_id: OperationId,
    },
    ApprovalManualReview {
        draft: ConnectionDraftSnapshot,
        operation_id: OperationId,
        reason_code: ApprovalManualReviewCode,
    },
}

pub struct MembershipProjectionChange {
    destination: ContextMembershipKey,
    source: MembershipProjectionSource,
    change: MembershipProjectionKind,
}

pub enum MembershipProjectionKind {
    Upsert(ContextMembershipSnapshot),
    Remove,
}

pub enum ProjectionApplyResult { Applied, AlreadyCurrent, IgnoredOlder }
```

- tenant 条件必须是每个物理查询的首要过滤条件。
- edge/scope/membership 写入使用 revision CAS/唯一键；不能用“先查再插”保证 cardinality。
- 每个 active Connection snapshot 都携带创建时的 immutable `ConnectionConstraintBasis`、领域派生的 `endpoint_key` 和零到多个 `cardinality_slot_keys`。adapter 用 basis + type/scope/endpoints 重算并比对，再依靠 `(tenant, endpoint_key)` 与 `(tenant, each slot)` partial unique indexes 原子仲裁；prepared Edge 同样占 slot，deprecated/revoked Edge 退出 active filter。
- traversal 必须有 depth、node、edge 和时间预算。
- Draft 与正式 edge 使用不同 API/查询默认值。
- `commit_draft_approval` 的 Edge 必须携带 source draft ID，且 Draft 的 approved connection ID、revision 和 operation marker 必须匹配。
- typed wrappers 保证：independent edge 的 source draft 缺失；new Draft 只能是 Proposed 且无 approval fields；edge state change 只能改变 state/revision/time，不能改 endpoint/type/constraint basis/endpoint key/cardinality slots/context generation/source draft/provenance；non-approval draft change 不能写 Approved/approval fields。adapter 必须二次验证这些不变量。
- approval step 的 `payload_fingerprint` 对不含任何 hash 字段的 canonical `ConnectionApprovalPlanPayload` 计算；`OperationRecoveryPlan.plan_hash` 对包含 descriptor + payload 的完整 canonical envelope 计算。commit wrapper 只携带用于核对的 outer plan hash，避免自引用。
- `ConnectionApprovalRecovery` 是 `connection_draft.approval.commit.v1` 的 typed step payload；其 canonical bytes 只覆盖 `ConnectionApprovalPlanPayload`，不包含 outer plan hash。normal commit 在 protector seal 后用 `ConnectionApprovalCommit` 携带 outer hash；recovery 从 `AuthorizedRecoveryStep` 读取同一 hash，二者都不产生自引用。
- Draft approval 的 adapter-private write state 只有 `committing | committed | manual_review`。`manual_review` 表示 recovery 已取得原 operation lease 并验证 intent/plan，但无法安全判定或补齐下一步；它冻结普通 approve/reject/expire，不等于业务失败，也不允许自动回滚已经 visible 的 Edge。
- MVP 不提供 manual-repair Store entry。`manual_review` marker 冻结普通 approval/reject/expire；任何未来 repair 必须先有独立、可恢复的 admin saga ADR。尤其禁止通过一个临时 evidence 参数删除 prepared record或把 Draft 回滚 Proposed；已经 visible 的 Edge 永远只能向前完成原 approval，之后另开 deprecate/revoke operation。
- membership projector 先声明 deterministic destination：`projection_id = membership_projection_id(tenant, context_scope_id, entity_id)`、kind=`ContextMembership`、subject=`ContextScope(context_scope_id)`。ProjectionWorker 的 issuer 同时签名绑定 committed Connection source 与这个 destination；继续直接使用基础 `ProjectionWriteCapability`，不创建专用 capability/wrapper。
- Upsert 必须满足 capability source 的 operation/Connection target/stream/sequence 与 change.source、snapshot.projection_source、snapshot 内 membership 的对应 source fields 完全相等；generation 则必须在 committed Context Edge payload、change、snapshot envelope 和 membership 四处相等。Remove 做同样验证，并以 generation + source identity 作为条件更新的一部分。两者都必须验证 capability destination、change.destination 与从 snapshot/`(tenant, scope, entity)` 派生的 key/kind/subject 完全一致，不能用合法 Connection event 写任意 membership。`ProjectionWriteCapability` 本身不新增 generation 字段或专用 wrapper。
- generation 先于 sequence 仲裁：incoming generation 小于 current 时 `IgnoredOlder`；相等时要求 source connection/stream 相同并比较 per-stream sequence；更大 generation 只来自新的 committed Context Edge。Remove 写同 generation tombstone。public `list_context_members/list_entity_contexts` 在 adapter 内固定附加 `MembershipState::Active`，query type 不提供 states；point read 可为 core re-add/recovery 返回 tombstone。
- GraphStore 不读取 Entity body，也不判断 ConnectionType 业务合法性。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait GraphStore: Send + Sync {
    async fn get_edge(&self, access: &AuthorizedRead, key: &ConnectionKey)
        -> Result<Option<ConnectionSnapshot>, GraphStoreError>;
    async fn insert_independent_edge(&self, access: &AuthorizedWrite,
                          edge: IndependentConnectionSnapshot)
        -> Result<(), GraphStoreError>;
    async fn apply_edge_state_change(&self, access: &AuthorizedWrite,
                          edge: ConnectionStateChangeSnapshot,
                          expected: Revision) -> Result<(), GraphStoreError>;
    async fn list_adjacent(&self, access: &AuthorizedQuery<AdjacencyQuery>)
        -> Result<Page<ConnectionSnapshot>, GraphStoreError>;
    async fn get_draft(&self, access: &AuthorizedRead,
                       key: &TenantKey<ConnectionDraftId>)
        -> Result<Option<DraftReadResult>, GraphStoreError>;
    async fn insert_draft(&self, access: &AuthorizedWrite,
                          draft: NewConnectionDraftSnapshot)
        -> Result<(), GraphStoreError>;
    async fn apply_non_approval_draft_change(&self, access: &AuthorizedWrite,
                           draft: NonApprovalDraftChangeSnapshot,
                           expected: Revision) -> Result<(), GraphStoreError>;
    async fn commit_draft_approval(&self, access: &AuthorizedWrite,
                           approval: ConnectionApprovalCommit,
                           expected_draft_revision: Revision)
        -> Result<ApprovalCommitResult, GraphStoreError>;
    async fn recover_draft_approval(&self,
                           step: &AuthorizedRecoveryStep<ConnectionApprovalRecovery>)
        -> Result<ApprovalCommitResult, GraphStoreError>;
    async fn list_drafts(&self, access: &AuthorizedQuery<ConnectionDraftQuery>)
        -> Result<Page<DraftReadResult>, GraphStoreError>;
    async fn get_scope(&self, access: &AuthorizedRead,
                       key: &TenantKey<ContextScopeId>)
        -> Result<Option<ContextScopeSnapshot>, GraphStoreError>;
    async fn insert_scope(&self, access: &AuthorizedWrite,
                          scope: ContextScopeSnapshot)
        -> Result<(), GraphStoreError>;
    async fn replace_scope(&self, access: &AuthorizedWrite,
                           scope: ContextScopeSnapshot,
                           expected: Revision) -> Result<(), GraphStoreError>;
    async fn upsert_membership_projection(&self,
        access: &ProjectionWriteCapability,
        change: MembershipProjectionChange)
        -> Result<ProjectionApplyResult, GraphStoreError>;
    async fn get_context_membership(&self, access: &AuthorizedRead,
                                  key: &ContextMembershipKey)
        -> Result<Option<ContextMembershipSnapshot>, GraphStoreError>;
    async fn list_context_members(&self,
                                  access: &AuthorizedQuery<ContextMemberQuery>)
        -> Result<Page<ContextMembershipSnapshot>, GraphStoreError>;
    async fn list_entity_contexts(&self,
                                  access: &AuthorizedQuery<EntityContextQuery>)
        -> Result<Page<ContextMembershipSnapshot>, GraphStoreError>;
}


impl recovery_step_sealed::Sealed for ConnectionApprovalRecovery {}

impl ConnectionApprovalRecovery {
    pub(crate) fn new(payload: ConnectionApprovalPlanPayload)
        -> Result<Self, GraphStoreError>;
    pub fn payload(&self) -> &ConnectionApprovalPlanPayload;
}

impl RecoveryStepPayload for ConnectionApprovalRecovery {
    fn step_id() -> RecoveryStepId; // connection_draft.approval.commit.v1
    fn target(&self) -> TargetRef;
    fn encode_canonical(&self) -> Result<CanonicalBytes, RecoveryStepError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, RecoveryStepError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait、typed query/snapshot/error | `pub` | adapters/services SPI |
| ConnectionApprovalRecovery | `pub` opaque typed payload、checked constructor `pub(crate)` | 只允许 sealed approval recovery step |
| traversal cursor internals | `pub(crate)` | 不成为公共 API |
| raw graph/Mongo query | adapter private | 核心数据库无关 |
| unchecked bulk import | private/未来 connector | 普通 service 不可调用 |

## 依赖允许与禁止

允许依赖 Connection/Context snapshot、IDs、权限 wrapper、分页。禁止依赖 EntityStore、StorageRegistry、Mongo aggregation/图数据库 API、HTTP DTO。

## 读写流程与并发

GraphService 先并行读取 endpoint/type，授权和校验后经 TrustOperationGateway 调用 typed insert/change。Draft approval 把 `ConnectionApprovalRecovery` 作为唯一 step 写入 canonical recovery envelope，由 protector 计算 outer plan hash并把 encrypted plan CAS 到 OperationStore，然后调用 `commit_draft_approval(ConnectionApprovalCommit)`。Store 先 CAS Draft 的 adapter-private approval_write_state 抢占审批权，再写 prepared Edge；reject/expire 只允许在未被抢占时成功。Store 验证 expected revision、operation equality、plan hash 和 source-draft 唯一键；部分成功只由 `recover_draft_approval(&AuthorizedRecoveryStep<ConnectionApprovalRecovery>)` 重入，adapter 先验证 wrapper 再读取 payload/outer hash，不存在裸 capability overload。若 recovery 无法安全收敛，它只能把 Draft marker 转为 `manual_review` 并返回对应 read result；MVP 没有绕过该 marker 的 repair port。任何 visible Edge 或 committed result 都禁止回滚，只能完成原 approval，随后如需撤销再执行独立、可信的 deprecate/revoke operation。正式 HTTP DELETE 只走 edge state transition；物理 purge 仅属于 retention/tenant teardown，不属于普通 GraphStore mutation。

Context Edge committed/deprecated 后，projector 通过明确 Upsert/Remove change幂等更新membership，并保留基础 capability的source+destination双向验证。mutation result同时把精确 `ProjectionBarrier` 写入OperationStore/outbox；projector持久化对应generation/sequence后，用同一capability调用`ack_projection_barrier`，最后一个barrier清除才进入`Completed`。因此service返回operation/Edge/barrier而不是声称membership已同步存在；调用方等待Completed后再list，即获得read-your-write。多跳traversal由service分层调用并每层授权。

## 非目标

- 不生成 Display graph model。
- 不自动把 inferred edge 升级为正式事实。
- 不承诺任意图查询语言或专用图数据库。

## TODO

- 多跳遍历由 port 一次执行还是 service BFS。
- 大邻接分页的一致 cursor。
- deprecated/revoked edge 的历史查询与长期 archive 策略（普通删除语义已固定为状态迁移）。
- manual-review admin saga 的 durable state、forward-only repair port 与 crash matrix；ADR 完成前不增加 repair 方法。
