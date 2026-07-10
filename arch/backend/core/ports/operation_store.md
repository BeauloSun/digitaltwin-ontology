# Operation Store / Outbox Port

> 对应未来文件：`backend/src/ports/operation_store.rs`
> 状态：架构草案；为 TrustGateway、recovery worker 和 projection worker 提供数据库无关持久化端口。

## 职责

- 幂等 reservation：绑定 tenant、idempotency scope/key hash 与 command hash。
- 保存可变 operation 状态 projection 和可验证 aggregate marker。
- 扫描需要 recovery 的 operation，并通过 lease 防止多 worker 重复处理。
- 保存 operation outbox，提供 lease batch、成功确认和失败重试。

## 数据结构与不变量

```rust
pub struct PendingOperation {
    tenant_id: TenantId,
    operation_id: OperationId,
    command_hash: ContentHash,
    state: OperationState,
    accepted_at: Timestamp,
    completed_at: Option<Timestamp>,
    correlation_id: CorrelationId,
    progress_basis_points: Option<u16>,
    retryable: Option<bool>,
    public_error_code: Option<PublicOperationErrorCode>,
    target: TargetRef,
    expected_version: Option<AggregateVersion>,
    applied_version: Option<AggregateVersion>,
    intent_event_id: Option<TrustEventId>,
    result_event_id: Option<TrustEventId>,
    recovery_plan: Option<OperationRecoveryPlan>,
    domain_post_commit_tasks: BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>,
    pending_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
    /// result commit 时固化，之后不可删除、替换或追加。
    required_projection_barriers: BTreeSet<ProjectionBarrier>,
    pending_projection_barriers: BTreeSet<ProjectionBarrier>,
    acknowledged_projection_barriers: BTreeSet<ProjectionBarrier>,
    committed_outbox_enqueued: bool,
    revision: Revision,
}

/// Mongo/其他 adapter 的 rehydration input。字段 crate-visible 仅用于解码，
/// 仍必须经过 `PendingOperation::try_rehydrate` 才能得到领域值。
pub(crate) struct PendingOperationRehydration {
    pub(crate) tenant_id: TenantId,
    pub(crate) operation_id: OperationId,
    pub(crate) command_hash: ContentHash,
    pub(crate) state: OperationState,
    pub(crate) accepted_at: Timestamp,
    pub(crate) completed_at: Option<Timestamp>,
    pub(crate) correlation_id: CorrelationId,
    pub(crate) progress_basis_points: Option<u16>,
    pub(crate) retryable: Option<bool>,
    pub(crate) public_error_code: Option<PublicOperationErrorCode>,
    pub(crate) target: TargetRef,
    pub(crate) expected_version: Option<AggregateVersion>,
    pub(crate) applied_version: Option<AggregateVersion>,
    pub(crate) intent_event_id: Option<TrustEventId>,
    pub(crate) result_event_id: Option<TrustEventId>,
    pub(crate) recovery_plan: Option<OperationRecoveryPlan>,
    pub(crate) domain_post_commit_tasks:
        BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>,
    pub(crate) pending_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
    pub(crate) required_projection_barriers: BTreeSet<ProjectionBarrier>,
    pub(crate) pending_projection_barriers: BTreeSet<ProjectionBarrier>,
    pub(crate) acknowledged_projection_barriers: BTreeSet<ProjectionBarrier>,
    pub(crate) committed_outbox_enqueued: bool,
    pub(crate) revision: Revision,
}

pub struct OperationRecoveryPlan {
    kind: RecoveryPlanKind,
    encrypted_payload: EncryptedCanonicalPayload,
    plan_hash: ContentHash,
    schema_version: u32,
}

#[derive(Clone)]
pub struct DurablePostCommitTask {
    marker: PostCommitMarkerKind,
    schema_version: u32,
    encrypted_payload: EncryptedCanonicalPayload,
    fingerprint: DomainPostCommitTaskFingerprint,
}

#[derive(Clone)]
pub struct EncryptedCanonicalPayload(Vec<u8>);
pub enum RecoveryPlanKind {
    ConnectionDraftApproval,
    ResourceUploadCompletion,
    MultiRecordEntityCreate,
}

pub struct RecoveryPlanEnvelope {
    kind: RecoveryPlanKind,
    schema_version: u32,
    steps: BTreeMap<RecoveryStepId, RecoveryStepRecord>,
}

pub struct RecoveryStepRecord {
    descriptor: RecoveryStepDescriptor,
    canonical_payload: CanonicalBytes,
}

pub(crate) struct RecoveryPlanLimits {
    max_plaintext_bytes: usize,
    max_ciphertext_bytes: usize,
    max_steps: u16,
}

pub(crate) mod recovery_step_sealed {
    pub trait Sealed {}
}

pub(crate) trait RecoveryStepPayload:
    recovery_step_sealed::Sealed + Sized + Send + Sync
{
    fn step_id() -> RecoveryStepId;
    fn target(&self) -> TargetRef;
    fn encode_canonical(&self) -> Result<CanonicalBytes, RecoveryStepError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, RecoveryStepError>;
}

pub struct AuthorizedRecoveryStep<T> {
    capability: OperationRecoveryCapability,
    recovery_plan_hash: ContentHash,
    descriptor: RecoveryStepDescriptor,
    payload: T,
}

pub struct OperationReservation {
    candidate_operation_id: OperationId,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
    command_hash: ContentHash,
    target: TargetRef,
    expected_version: Option<AggregateVersion>,
}

pub enum ReservationResult {
    Acquired {
        operation: PendingOperation,
        proof: OperationReservationProof,
    },
    ExistingInProgress(PendingOperation),
    ExistingPostCommit {
        operation: PendingOperation,
        replay: OperationReplayRef,
        proof: OperationReplayProof,
    },
    ExistingCompleted(OperationReplayRef),
    ExistingFailed(OperationFailureRef),
}

pub struct OperationFailureRef {
    operation_id: OperationId,
    result_event_id: TrustEventId,
    error_code: StableOperationErrorCode,
    retryable: bool,
}

pub struct CommittedResultRecord {
    appended: AppendedResultEvent,
    receipt: TrustReceipt,
    encrypted_response: EncryptedCanonicalPayload,
    response_schema_version: u32,
    required_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
    domain_post_commit_tasks: BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>,
    required_projection_barriers: BTreeSet<ProjectionBarrier>,
}

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
pub struct ProjectionBarrier {
    source: ProjectionSourceDescriptor,
    destination: ProjectionDestinationDescriptor,
}

pub enum ProjectionBarrierAck {
    Pending(PendingOperation),
    Completed(PendingOperation),
    AlreadyAcknowledged(PendingOperation),
}

pub struct OperationStatusSnapshot {
    operation_id: OperationId,
    state: OperationState,
    accepted_at: Timestamp,
    completed_at: Option<Timestamp>,
    correlation_id: CorrelationId,
    progress_basis_points: Option<u16>,
    retryable: Option<bool>,
    public_error_code: Option<PublicOperationErrorCode>,
}

pub struct OperationReplayRef {
    operation_id: OperationId,
    state: OperationState,
    accepted_at: Timestamp,
    completed_at: Option<Timestamp>,
    correlation_id: CorrelationId,
    result_event_id: TrustEventId,
    receipt: TrustReceipt,
    encrypted_response: EncryptedCanonicalPayload,
    response_schema_version: u32,
    /// receipt 重放使用原始全集，而不是已清空的 pending set。
    required_projection_barriers: BTreeSet<ProjectionBarrier>,
    pending_domain_post_commit_tasks:
        BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>,
}

pub enum LeasedRecoveryResume {
    NeedsCurrentState {
        operation: PendingOperation,
        proof: OperationRecoveryResumeProof,
    },
    ExistingPostCommit {
        operation: PendingOperation,
        replay: OperationReplayRef,
        proof: OperationRecoveryResumeProof,
    },
    Projecting {
        operation: PendingOperation,
        replay: OperationReplayRef,
        proof: OperationRecoveryResumeProof,
    },
}

pub struct LeasedOperationOutboxEvent {
    event: OperationOutboxEvent,
    lease: LeaseToken,
    lease_until: Timestamp,
}

pub struct LeasedPendingOperation {
    operation: PendingOperation,
    lease: LeaseToken,
    lease_fingerprint: ContentHash,
    lease_until: Timestamp,
}

pub struct VerifiedRecoveryPlan {
    tenant_id: TenantId,
    operation_id: OperationId,
    target: TargetRef,
    intent_event_id: TrustEventId,
    command_hash: ContentHash,
    kind: RecoveryPlanKind,
    plan_hash: ContentHash,
    schema_version: u32,
    canonical_plaintext: Zeroizing<Vec<u8>>,
    step_descriptors: BTreeMap<RecoveryStepId, RecoveryStepDescriptor>,
}

pub struct RecoveryPlanBinding {
    tenant_id: TenantId,
    operation_id: OperationId,
    target: TargetRef,
    intent_event_id: TrustEventId,
    command_hash: ContentHash,
    kind: RecoveryPlanKind,
    schema_version: u32,
}

pub struct OperationActivityQuery {
    tenant_id: TenantId,
    targets: BTreeSet<TargetRef>,
}

pub enum OperationActivityAssessment {
    Quiescent(OperationQuiescenceEvidence),
    Active {
        active_operation_ids: BoundedVec<OperationId>,
        observed_at: Timestamp,
    },
    ManualReview {
        reason: OperationActivityUncertainty,
        observed_at: Timestamp,
    },
}

pub enum OperationActivityUncertainty {
    ResultTruncated,
    StateSetUnknown,
    SnapshotUnavailable,
    IntegrityMismatch,
}

impl OperationActivityQuery {
    pub(crate) fn for_orphan(
        tenant: TenantId,
        upload: UploadId,
        reserved_resource: ResourceId,
    ) -> Self; // exact {Upload, Resource}; caller cannot substitute a partial set
}

pub enum CommittedMutationKind {
    TopicChanged,
    EntityChanged,
    ConnectionChanged,
    ConnectionDraftChanged,
    ContextChanged,
    ResourceChanged,
    ResourceBindingChanged,
    ActionExecuted,
}

pub enum OperationLifecycleKind { Accepted, Progress, Failed }

pub enum OperationOutboxKind {
    Lifecycle(OperationLifecycleKind),
    CommittedMutation(CommittedMutationKind),
}

pub enum OperationOutboxSource {
    TrustEvent {
        event_id: TrustEventId,
        stream_id: EventStreamId,
        sequence: EventSequence,
        event_hash: ContentHash,
    },
    OperationState {
        revision: Revision,
    },
}

pub enum OperationMarker {
    IntentRecorded { event_id: TrustEventId, sequence: EventSequence },
    AggregateApplied { version: Option<AggregateVersion>, plan_hash: Option<ContentHash> },
    ResultRecorded { event_id: TrustEventId, outcome: OperationOutcomeKind },
    ProjectionAdvanced { kind: ProjectionKind, sequence: EventSequence },
    Failure { code: StableOperationErrorCode },
}

pub struct OperationOutboxEvent {
    tenant_id: TenantId,
    event_id: OutboxEventId,
    operation_id: OperationId,
    kind: OperationOutboxKind,
    target: TargetRef,
    aggregate_version: Option<AggregateVersion>,
    source: OperationOutboxSource,
    required_projection_barriers: BTreeSet<ProjectionBarrier>,
    internal_payload: CanonicalJson,
    schema_version: u32,
    created_at: Timestamp,
}
```

- 相同 idempotency key + 相同 command hash 返回同一 operation；不同 hash 冲突。
- reservation winner 从 `AuthorizedCommandContext` 的 verified request metadata 固化 `accepted_at/correlation_id`；冲突 loser与所有replay只读回winner值，不能用retry当前时间覆盖。
- Completed operation 必须保存可版本化解码的 encrypted response/receipt reference。`OperationReplayRef` 同时保存 winner 的 state、accepted/completed time、correlation ID 与原始 required barrier全集，使 `ExistingCompleted` 无需另一次易竞态读取即可完整重建原 wire-independent `OperationReceipt`；不能仅凭 result event ID 或已清空的 pending set 猜测返回值。
- `commit_result` 验证 phase-typed appended result/receipt并原子保存 replay payload、domain post-commit markers和精确 projection barriers。初始必须满足 `required = pending`、`acknowledged = ∅`；`required_projection_barriers` 此后 immutable，任意时刻必须满足 `required = pending ∪ acknowledged` 且两者不相交。Store 总是额外加入 `CommittedOutboxEnqueued` marker；Gateway 先完成其他 marker，再 durable enqueue committed mutation，最后 ack 该 marker。marker 全清后：pending barrier非空进入 `Projecting`，为空直接进入 `Completed`并写 `completed_at`。ExistingPostCommit 可重放结果并只补齐列出的 marker；ExistingCompleted 不再签发任意 marker权限。
- 每个非保留domain marker必须有一个port-owned `DurablePostCommitTask`，其checked constructor绑定marker/schema/encrypted payload ciphertext hash与typed payload fingerprint；task map keys必须恰好等于 pending domain markers（排除`CommittedOutboxEnqueued`）。replay ref只返回当前仍pending的task，`OperationReplayDescriptor/Proof`覆盖有序的task fingerprints；只保存marker enum或依赖首请求closure捕获值不满足crash recovery。
- 每个 `ProjectionBarrier` 是 canonical `(ProjectionSourceDescriptor, ProjectionDestinationDescriptor)`，必须与 worker 获得的 `ProjectionWriteCapability` 两侧完全相等。projector 成功/AlreadyCurrent 后调用 `ack_projection_barrier`；concrete Store用注入的 `ProjectionCapabilityVerifier` 与自身 monotonic/wall clock验 expiry、source operation/tenant/target/stream/sequence、destination tenant/key/kind/subject，并验证 barrier属于 immutable original required set。caller 不传 `now`。ack 可与 `CommittedOutboxEnqueued` marker ack竞态：它允许在 `PostCommitPending` 或 `Projecting` 原子把 barrier 从 pending 移到 acknowledged，但只有 pending markers和pending barriers同时为空才进入 `Completed`并由 Store clock写 `completed_at`；否则保留/重算为 `PostCommitPending` 或 `Projecting`。重复 ack 只有在 barrier 同时属于 original required 与 acknowledged 时返回 `AlreadyAcknowledged`，从未声明的 barrier始终是 integrity error。
- `ack_post_commit_marker` 同样用最新revision CAS并在删除marker后同时读取pending barrier set：marker空/barrier非空只能进入或保持Projecting，barrier先空/marker仍非空保持PostCommitPending，只有两组都空才Completed。两个ack路径不能各自以“自己清空最后一个元素”单独判终态。
- barrier set 的排序/相等只使用 descriptor 的 versioned canonical fields；source/destination类型必须实现稳定 `Eq/Ord` 或先编码为canonical key，不能按内存地址、Debug字符串或Mongo字段顺序比较。
- `OperationStatusSnapshot` 是 OperationService 唯一可读取的脱敏 control projection；不包含 target、plan、Trust IDs、lease、outbox payload或内部 marker。`accepted_at/correlation_id` 在 reservation winner写入后不可改变，幂等 replay/status读取返回同一值；public error code只能来自 allowlist。
- `get/get_status` 都接收显式 `TenantKey<OperationId>`。concrete Store 从该 key 重建 `TargetRef::Operation` 的 `ResourceDescriptor`，使用注入的 `AuthorizedReadVerifier` 和 Store 自身 clock exact-verify tenant、`ReadOperationStatus` action、resource fingerprint与expiry后才查询；不得从 capability 内取 tenant 后拼接 caller 的裸 operation ID，也不得只调用一个无 expected target 的“proof valid”检查。
- `result_fingerprint` 使用版本化 canonical encoding 覆盖 tenant、operation ID、target、result event ID、完整 TrustReceipt、encrypted response 的 ciphertext hash 和 response schema version；`OperationReplayDescriptor` 另绑定当前 operation revision 与 pending marker set。Store-side issuer 从同一次 durable read 构造 descriptor，Gateway 从返回的 operation + replay material 独立重算并验证。
- committed outbox event ID 从 operation/result kind 确定性派生；operation record 保存 `committed_outbox_enqueued`。ack 与 enqueue 之间崩溃时 recovery 幂等补 enqueue 并回填 marker，不能静默丢通知。
- committed outbox 的 `required_projection_barriers` 必须与 operation record 的 immutable original required 集合完全一致，而不是与随 ack 缩小的 pending set 比较；enqueue 相同 event ID 但 barrier set/payload不同是 integrity conflict。worker 只对这组 barrier做 completion ack，optional projection即使持有合法 capability也不能把 operation状态推进。
- `commit_result` 只接受 outcome=Committed，`record_failure` 只接受 outcome=Failed；错配是 integrity violation。
- `Acquired` 是唯一携带 `OperationReservationProof` 的结果；它可以来自首次 unique insert，或同 key/同 hash 对 `AwaitingAuthorizedRetry` 原 operation 的重新授权接管。live owner 存在时只返回 `ExistingInProgress`。
- proof 的 reservation fingerprint 覆盖 tenant、winner operation ID、idempotency scope/key hash、command hash、target 和 expected version。Store 必须验证 `OperationReservation` 与 AuthorizedCommandContext 完全一致；`after_reservation` 用 command context 字段 + proof 中 winner operation ID 重算 fingerprint并验证 authenticator，不能与另一个 command context 拼接。
- 状态转换使用 expected state/revision CAS，不能任意跳转。
- 多记录 mutation 在第一条 current-state 写入前必须 CAS 持久化足以重建剩余写入的 `OperationRecoveryPlan`；plan hash 绑定 command/intent，敏感 payload 加密并有大小/schema/step-count 限制。
- plaintext 固定为 versioned `RecoveryPlanEnvelope`。每个 `RecoveryStepRecord` 保存 stable step ID、唯一 target、canonical payload 及其 fingerprint；同 plan 不允许重复 step ID。Entity body 与 Registry insert 是两个 step，不能共享一个可写任意 Store 的 grant。
- `plan_hash` 由 `RecoveryPlanProtector::seal` 对不含 hash 字段的完整 canonical envelope 内部计算；caller 不传入 claimed hash。ciphertext、nonce 和 outer durable record 不参与该 hash。加密 AAD 使用完整 `RecoveryPlanBinding`，至少绑定 tenant/operation/target/intent/command/kind/schema；解密后必须重算 envelope hash、逐 step fingerprint 与 envelope/binding kind/schema。
- `RecoveryStepPayload` 是 crate 内 allowlist + 外部 sealed 的 typed codec。`decode_canonical` 后必须重新 encode 并逐字节匹配 record，且由 descriptor fingerprint 再验证；仅“JSON 能反序列化”为某类型不构成授权。
- `AuthorizedRecoveryStep<T>` 字段私有、无 unchecked constructor、无 capability/plan 拆分 accessor。它只能由 Trust recovery authorizer 持有的 verified plan + 对应 step grant 构造；Store 先调用 `verify_for(now)`，再读取 payload。相同 wrapper 可为同一幂等 step 做受限重试，但不能替换 payload、target 或 step ID。
- lease 有 owner、token 和过期时间；只有持有 token 的 worker 能确认。
- `LeasedPendingOperation` 只是一次 lease snapshot；签发业务恢复能力前必须用 `load_leased_for_recovery` 再次匹配 tenant/operation/revision/token hash/owner/expiry。过期或已被接管的 snapshot 不产生 capability。
- `load_leased_for_recovery` 不返回可被Gateway自行解释的裸 `PendingOperation`，而返回 `LeasedRecoveryResume::{NeedsCurrentState, ExistingPostCommit, Projecting}`。Store-side `OperationProofIssuer` 从同一次leased read签发resume proof，绑定lease/revision/state、result fingerprint、pending marker+typed task fingerprints和pending barrier fingerprint；Gateway用配对verifier重算后才能继续current-state recovery或verified replay。
- recovery lease 在 `lease_until` 前不可被其他 worker 提前接管或撤销；如需人工强制撤销，必须先等待/推进到新的 operation revision并使所有旧 capability 失效。`RecoveryLeaseBinding` 的 fingerprint 覆盖 tenant、operation、leased revision、worker、token hash 与 lease_until。
- `RecoveryPlanProtector::open_verified` 使用 versioned AAD `RecoveryPlanBinding` 解密，重算 canonical plaintext hash并与 durable `plan_hash` 比较；只有成功结果才能构造 private-field `VerifiedRecoveryPlan`。
- reservation 在 intent append 前完成；因此 `intent_event_id` 初始为空，只有成功 append 返回的 `AppendedIntentEvent` 才能通过 CAS 填入。
- outbox enqueue 与 committed operation 的 durable ordering 由 TrustGateway ADR 保证。
- `OperationOutboxEvent` 是内部 operation envelope，不是公开 `RuntimeEventEnvelope`。`CommittedMutation` 必须使用含 stream/sequence/hash 的 TrustEvent source，以签发 ProjectionWriteCapability；Lifecycle progress 可使用 operation revision。内部 payload 不得直接发送给 SSE 客户端。
- outbox 是可重试运行数据，不进入 Trust hash chain，也不是业务事实源。
- `OperationOutbox::enqueue` 只接受non-Clone `OperationOutboxCapability`，adapter从actual event重建tenant/operation/event ID/stable kind/source result/schema/fingerprint并用自身clock exact-verify。worker lease/ack/fail使用独立的 `OperationOutboxWorkerCapability`（tenant/worker/partition），不能反向enqueue；任何 `SystemWriteCapability` 均不能替代这两类authority。
- `OperationOutboxEvent::capability_descriptor` 是从port `OperationOutboxKind` 到permission-owned stable `OperationOutboxEventKind` 的唯一穷举映射，并按versioned canonical codec计算完整event fingerprint；新增kind若未更新映射必须编译失败/返回unsupported schema，不能退化为字符串tag。
- `assess_target_activity` 是专用的 non-terminal 检查，query 不允许 caller 关闭该过滤。Orphan GC 的 target set 必须恰好是同 tenant 的 `Upload(upload_id)` 与 `Resource(reserved_resource_id)`；Store 使用 versioned core state set。发现任意 active operation 返回 Active；查询触及 result cap、state set/version 不明、读快照不可确认或完整性异常返回 ManualReview，绝不能返回 Quiescent。
- `Quiescent` 只能携带 canonical `OperationQuiescenceEvidence`；fingerprint 覆盖完整 query、state-set version、observed_at/valid_until 和明确的 `result_truncated=false`。active IDs 只用于诊断且有界，不进入删除签发路径。
- private-field records 不依赖“同 crate 所以可以随便组装”。`PendingOperation::try_rehydrate` 检查状态/时间/marker与 barrier partition invariant；`CommittedResultRecord::checked` 检查 result phase、receipt/source一致性、schema与集合上限；`OperationReplayRef::checked_from_durable` 必须从同一次 operation/result snapshot复制 lifecycle metadata和 immutable required barriers；outbox/lease/status也只能经各自 checked constructor构造。adapter/service只通过只读 accessor消费这些值。

## 接口伪代码

```rust
#[async_trait::async_trait] // default Send future；供 Arc<dyn OperationStore> / Tokio task 使用
pub trait OperationStore: Send + Sync {
    async fn reserve(&self, access: &AuthorizedCommandContext,
                     reservation: OperationReservation)
        -> Result<ReservationResult, OperationStoreError>;
    async fn attach_recorded_intent(&self,
                     access: &AuthorizedOperationContext,
                     operation_id: &OperationId,
                     expected: Revision,
                     appended: &AppendedIntentEvent)
        -> Result<PendingOperation, OperationStoreError>;
    async fn attach_recovery_plan(&self,
                     access: &AuthorizedWrite,
                     operation_id: &OperationId,
                     expected: Revision,
                     plan: OperationRecoveryPlan)
        -> Result<PendingOperation, OperationStoreError>;
    async fn commit_result(&self,
                     access: &AuthorizedCommittedWrite,
                     operation_id: &OperationId,
                     expected: OperationState,
                     expected_revision: Revision,
                     record: CommittedResultRecord)
        -> Result<PendingOperation, OperationStoreError>;
    async fn record_failure(&self,
                     access: &SystemWriteCapability,
                     operation_id: &OperationId,
                     expected: OperationState,
                     expected_revision: Revision,
                     appended: &AppendedResultEvent,
                     error_code: StableOperationErrorCode,
                     retryable: bool)
        -> Result<OperationFailureRef, OperationStoreError>;
    async fn ack_post_commit_marker(&self,
                     access: &AuthorizedCommittedWrite,
                     operation_id: &OperationId,
                     expected_revision: Revision,
                     marker: PostCommitMarkerKind)
        -> Result<PendingOperation, OperationStoreError>;
    async fn transition(&self, access: &SystemWriteCapability,
                        operation_id: &OperationId,
                        expected: OperationState,
                        expected_revision: Revision,
                        next: OperationState,
                        marker: OperationMarker)
        -> Result<PendingOperation, OperationStoreError>;
    async fn get(&self, access: &AuthorizedRead,
                        key: &TenantKey<OperationId>)
        -> Result<Option<PendingOperation>, OperationStoreError>;
    async fn get_status(&self, access: &AuthorizedRead,
                        key: &TenantKey<OperationId>)
        -> Result<Option<OperationStatusSnapshot>, OperationStoreError>;
    async fn list_recoverable(&self, access: &SystemReadCapability,
                              before: Timestamp, limit: PageLimit)
        -> Result<Vec<PendingOperation>, OperationStoreError>;
    async fn acquire_recovery_lease(&self, access: &SystemWriteCapability,
                              operation_id: &OperationId,
                              expected: Revision,
                              worker_id: &WorkerId,
                              lease_until: Timestamp)
        -> Result<LeasedPendingOperation, OperationStoreError>;
    async fn load_leased_for_recovery(&self, access: &SystemReadCapability,
                              leased: &LeasedPendingOperation)
        -> Result<LeasedRecoveryResume, OperationStoreError>;
    async fn assess_target_activity(&self, access: &SystemReadCapability,
                              query: OperationActivityQuery)
        -> Result<OperationActivityAssessment, OperationStoreError>;
    async fn transition_recovery(&self, access: &SystemWriteCapability,
                              leased: &LeasedPendingOperation,
                              expected: OperationState,
                              next: OperationState,
                              marker: OperationMarker)
        -> Result<PendingOperation, OperationStoreError>;
    async fn ack_projection_barrier(&self,
                        access: &ProjectionWriteCapability,
                        operation_id: &OperationId,
                        barrier: &ProjectionBarrier)
        -> Result<ProjectionBarrierAck, OperationStoreError>;
}


pub trait RecoveryCipher: Send + Sync {
    fn encrypt(&self, canonical_aad: &[u8], plaintext: &[u8])
        -> Result<Vec<u8>, RecoveryPlanProtectionError>;
    fn decrypt(&self, canonical_aad: &[u8], ciphertext: &[u8])
        -> Result<Zeroizing<Vec<u8>>, RecoveryPlanProtectionError>;
}

pub(crate) struct RecoveryPlanProtector<C: RecoveryCipher> {
    cipher: C,
    limits: RecoveryPlanLimits,
}

impl PendingOperation {
    pub(crate) fn try_rehydrate(parts: PendingOperationRehydration)
        -> Result<Self, OperationStoreError>;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn operation_id(&self) -> &OperationId;
    pub fn state(&self) -> OperationState;
    pub fn accepted_at(&self) -> Timestamp;
    pub fn completed_at(&self) -> Option<Timestamp>;
    pub fn correlation_id(&self) -> &CorrelationId;
    pub fn target(&self) -> &TargetRef;
    pub fn revision(&self) -> Revision;
    pub fn recovery_plan(&self) -> Option<&OperationRecoveryPlan>;
    pub fn pending_post_commit_markers(&self)
        -> &BTreeSet<PostCommitMarkerKind>;
    pub fn domain_post_commit_tasks(&self)
        -> &BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>;
    pub fn required_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
    pub fn pending_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
    pub fn acknowledged_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
}

impl CommittedResultRecord {
    pub(crate) fn checked(
        appended: AppendedResultEvent,
        receipt: TrustReceipt,
        encrypted_response: EncryptedCanonicalPayload,
        response_schema_version: u32,
        required_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
        domain_post_commit_tasks:
            BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>,
        required_projection_barriers: BTreeSet<ProjectionBarrier>,
    ) -> Result<Self, OperationStoreError>;
    pub fn appended(&self) -> &AppendedResultEvent;
    pub fn receipt(&self) -> &TrustReceipt;
    pub fn encrypted_response(&self) -> &EncryptedCanonicalPayload;
    pub fn response_schema_version(&self) -> u32;
    pub fn required_post_commit_markers(&self)
        -> &BTreeSet<PostCommitMarkerKind>;
    pub fn domain_post_commit_tasks(&self)
        -> &BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>;
    pub fn required_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
}

impl DurablePostCommitTask {
    pub(crate) fn checked(marker: PostCommitMarkerKind,
                          schema_version: u32,
                          encrypted_payload: EncryptedCanonicalPayload,
                          fingerprint: DomainPostCommitTaskFingerprint)
        -> Result<Self, OperationStoreError>;
    pub fn marker(&self) -> PostCommitMarkerKind;
    pub fn schema_version(&self) -> u32;
    pub fn encrypted_payload(&self) -> &EncryptedCanonicalPayload;
    pub fn fingerprint(&self) -> &DomainPostCommitTaskFingerprint;
}

impl OperationReplayRef {
    /// 从同一次 durable operation/result snapshot 构造；复制 immutable required set。
    pub(crate) fn checked_from_durable(
        operation: &PendingOperation,
        result_event_id: TrustEventId,
        receipt: TrustReceipt,
        encrypted_response: EncryptedCanonicalPayload,
        response_schema_version: u32,
    ) -> Result<Self, OperationStoreError>;
    pub fn operation_id(&self) -> &OperationId;
    pub fn state(&self) -> OperationState;
    pub fn accepted_at(&self) -> Timestamp;
    pub fn completed_at(&self) -> Option<Timestamp>;
    pub fn correlation_id(&self) -> &CorrelationId;
    pub fn result_event_id(&self) -> &TrustEventId;
    pub fn receipt(&self) -> &TrustReceipt;
    pub fn encrypted_response(&self) -> &EncryptedCanonicalPayload;
    pub fn response_schema_version(&self) -> u32;
    pub fn required_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
    pub fn pending_domain_post_commit_tasks(&self)
        -> &BTreeMap<PostCommitMarkerKind, DurablePostCommitTask>;
}

impl OperationStatusSnapshot {
    pub(crate) fn checked_from_operation(operation: &PendingOperation)
        -> Result<Self, OperationStoreError>;
}

impl OperationOutboxEvent {
    pub(crate) fn checked(
        tenant_id: TenantId,
        event_id: OutboxEventId,
        operation_id: OperationId,
        kind: OperationOutboxKind,
        target: TargetRef,
        aggregate_version: Option<AggregateVersion>,
        source: OperationOutboxSource,
        required_projection_barriers: BTreeSet<ProjectionBarrier>,
        internal_payload: CanonicalJson,
        schema_version: u32,
        created_at: Timestamp,
    ) -> Result<Self, OperationStoreError>;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn event_id(&self) -> &OutboxEventId;
    pub fn operation_id(&self) -> &OperationId;
    pub fn kind(&self) -> &OperationOutboxKind;
    pub fn target(&self) -> &TargetRef;
    pub fn source(&self) -> &OperationOutboxSource;
    pub fn required_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
    pub fn schema_version(&self) -> u32;
    pub(crate) fn capability_descriptor(&self)
        -> Result<OperationOutboxDescriptor, OperationStoreError>;
    pub(crate) fn canonical_fingerprint(&self) -> ContentHash;
    pub(crate) fn internal_payload(&self) -> &CanonicalJson;
}

impl LeasedOperationOutboxEvent {
    pub(crate) fn checked(event: OperationOutboxEvent,
                          lease: LeaseToken,
                          lease_until: Timestamp)
        -> Result<Self, OperationStoreError>;
    pub fn event(&self) -> &OperationOutboxEvent;
    pub(crate) fn lease(&self) -> &LeaseToken;
    pub fn lease_until(&self) -> Timestamp;
}

impl EncryptedCanonicalPayload {
    pub(crate) fn from_ciphertext(bytes: Vec<u8>, limits: &RecoveryPlanLimits)
        -> Result<Self, RecoveryPlanProtectionError>;
    pub fn as_bytes(&self) -> &[u8];
}

impl OperationRecoveryPlan {
    pub fn kind(&self) -> RecoveryPlanKind;
    pub fn schema_version(&self) -> u32;
    pub fn plan_hash(&self) -> &ContentHash;
    pub fn encrypted_payload(&self) -> &EncryptedCanonicalPayload;
}

impl RecoveryPlanLimits {
    pub(crate) fn new(max_plaintext_bytes: usize,
                      max_ciphertext_bytes: usize,
                      max_steps: u16)
        -> Result<Self, RecoveryPlanProtectionError>;
}

impl RecoveryPlanBinding {
    pub(crate) fn new(tenant_id: TenantId, operation_id: OperationId,
                      target: TargetRef, intent_event_id: TrustEventId,
                      command_hash: ContentHash, kind: RecoveryPlanKind,
                      schema_version: u32) -> Self;
    pub(crate) fn canonical_aad(&self) -> CanonicalBytes;
}

impl RecoveryPlanEnvelope {
    pub(crate) fn new(kind: RecoveryPlanKind, schema_version: u32) -> Self;
    pub(crate) fn insert_step<T: RecoveryStepPayload>(&mut self, payload: &T)
        -> Result<(), RecoveryStepError>;
    pub fn kind(&self) -> RecoveryPlanKind;
    pub fn schema_version(&self) -> u32;
}

impl<C: RecoveryCipher> RecoveryPlanProtector<C> {
    pub(crate) fn new(cipher: C, limits: RecoveryPlanLimits) -> Self;
    pub(crate) fn seal(&self, binding: &RecoveryPlanBinding,
            envelope: RecoveryPlanEnvelope)
        -> Result<OperationRecoveryPlan, RecoveryPlanProtectionError>;
    pub(crate) fn open_verified(&self, binding: &RecoveryPlanBinding,
            stored: &OperationRecoveryPlan)
        -> Result<VerifiedRecoveryPlan, RecoveryPlanProtectionError>;
}

impl VerifiedRecoveryPlan {
    pub fn kind(&self) -> RecoveryPlanKind;
    pub fn schema_version(&self) -> u32;
    pub fn plan_hash(&self) -> &ContentHash;
    pub fn binding(&self) -> RecoveryPlanBinding;
    pub(crate) fn step_descriptors(&self)
        -> impl Iterator<Item = &RecoveryStepDescriptor>;
    pub(crate) fn decode_step<T: RecoveryStepPayload>(
        &self, step_id: &RecoveryStepId,
    ) -> Result<(RecoveryStepDescriptor, T), RecoveryStepError>;
}

impl<T: RecoveryStepPayload> AuthorizedRecoveryStep<T> {
    pub(crate) fn from_verified(
        capability: OperationRecoveryCapability,
        recovery_plan_hash: ContentHash,
        descriptor: RecoveryStepDescriptor,
        payload: T,
    ) -> Result<Self, RecoveryStepError>;
    pub(crate) fn verify_for(&self, now: Timestamp)
        -> Result<(), RecoveryStepError>;
    pub fn payload(&self) -> &T;
    pub fn plan_hash(&self) -> &ContentHash;
    pub fn descriptor(&self) -> &RecoveryStepDescriptor;
}

impl ProjectionBarrier {
    /// 校验 source/destination tenant相等，并固定versioned canonical key。
    pub(crate) fn new(
        source: ProjectionSourceDescriptor,
        destination: ProjectionDestinationDescriptor,
    ) -> Result<Self, OperationStoreError>;
    pub fn source(&self) -> &ProjectionSourceDescriptor;
    pub fn destination(&self) -> &ProjectionDestinationDescriptor;
}

impl OperationStatusSnapshot {
    pub fn operation_id(&self) -> &OperationId;
    pub fn state(&self) -> OperationState;
    pub fn accepted_at(&self) -> Timestamp;
    pub fn completed_at(&self) -> Option<Timestamp>;
    pub fn correlation_id(&self) -> &CorrelationId;
    pub fn progress_basis_points(&self) -> Option<u16>;
    pub fn retryable(&self) -> Option<bool>;
    pub fn public_error_code(&self) -> Option<&PublicOperationErrorCode>;
}

impl LeasedPendingOperation {
    pub(crate) fn operation(&self) -> &PendingOperation;
    pub(crate) fn recovery_lease_binding(&self) -> RecoveryLeaseBinding;
}

#[async_trait::async_trait] // default Send future；adapter 不得用 ?Send
pub trait OperationOutbox: Send + Sync {
    async fn enqueue(&self, access: &OperationOutboxCapability,
                     event: OperationOutboxEvent)
        -> Result<(), OperationStoreError>;
    async fn lease_batch(&self, access: &OperationOutboxWorkerCapability,
                         worker_id: &WorkerId, limit: PageLimit,
                         lease_until: Timestamp)
        -> Result<Vec<LeasedOperationOutboxEvent>, OperationStoreError>;
    async fn mark_consumed(&self, access: &OperationOutboxWorkerCapability,
                           event_id: &OutboxEventId, lease: &LeaseToken)
        -> Result<(), OperationStoreError>;
    async fn mark_failed(&self, access: &OperationOutboxWorkerCapability,
                         event_id: &OutboxEventId, lease: &LeaseToken,
                         error_code: &str) -> Result<(), OperationStoreError>;
}
```

## 可见性

- Store traits、typed records/errors 为 `pub`。`OperationStatusSnapshot` 只公开 allowlisted control fields；完整 `PendingOperation` 仍只给可信 service/worker。`RecoveryCipher` adapter只处理 canonical AAD与bytes，无法构造 `VerifiedRecoveryPlan`；core-owned `RecoveryPlanProtector<C>`在同一模块内完成 size/schema/step-count/AAD/hash检查并构造 private-field verified value。
- `DurablePostCommitTask` 是port-owned opaque record：字段private，仅Gateway可调用checked constructor，Store/Finalizer经accessor读取；service callback不能直接构造或替换fingerprint。
- `RecoveryStepPayload` 与 sealing trait 为 `pub(crate)`；只有明确列入 worker dispatch 的 typed payload 实现。`AuthorizedRecoveryStep<T>` 类型可出现在 Store SPI，但字段与 constructor 不公开；普通 service/adapter 不能从 raw capability 或 JSON 构造。
- capability 构造、reservation proof/signer、state transition table 与 lease token 字段为 `pub(crate)`/private。
- raw collection/document 和任意 update filter 为 adapter private。
- HTTP 只能通过 operation query service/handler 获取脱敏 status，不持有 Store。

## 依赖

允许依赖 core IDs/control recovery descriptor、Trust domain 的 intent/target、permission capability、canonical payload与 `async-trait`（dynamic Store port统一生成Send future）。禁止依赖 Mongo/BSON、HTTP、Projection implementation 或 Tokio channel；不得在adapter实现上使用 `#[async_trait(?Send)]`。

## 非目标

- 不保存 append-only TrustEvent；TrustEventStore 负责。
- 不执行业务 aggregate mutation。
- 不保证 runtime event exactly-once；内部 outbox consumer 按 `outbox_event_id` 幂等，公开 RuntimeEvent consumer 按 `(stream_epoch, event_id)` 去重。

## TODO

1. Reserve + intent append、commit + outbox 采用可恢复两阶段作为基线；Mongo transaction 仅可作为等价优化，仍需 ADR 固化具体 marker。
2. Operation 状态机和 allowed transition table。
3. Lease/backoff/dead-letter/retention。
4. Operation status retention 与公开 error-code allowlist 的版本策略。
