# `backend/src/services/trust_gateway.rs`

> 对应未来文件：`backend/src/services/trust_gateway.rs`
> 状态：阻塞性架构草案；写路径实现前必须完成 review。

## 职责

- 成为所有正式 mutation 的唯一执行入口。
- 将权限/治理后的 command 转为不可变 operation intent。
- 编排 intent、当前状态 CAS、result event 和 outbox/recovery。
- 提供幂等 `OperationReceipt`，不让 caller 伪造 provenance。

## 状态模型

```text
Received
  -> Reserved
  -> AwaitingAuthorizedRetry -> Reserved       # 仅 pre-intent owner crash 后由新认证请求接管
  -> IntentRecorded
  -> Applying
  -> PostCommitPending                       # result durable；marker 尚未全清
       -> Committed                          # outbox durable，ack 可与 projector 交错
       -> Projecting                         # marker 空、projection barrier 非空
       -> Completed                          # marker 与 barrier 两组都为空

outbox durable 后，projection barrier ack 可先于 outbox marker ack；状态由两组
pending set 派生，不把上面三行解释为必须严格顺序经过的线性状态。

任何中间状态 -> Failed / RecoveryRequired
```

## 接口草案

```rust
pub(crate) type BoxTrustFuture<'a, T> =
    Pin<Box<dyn Future<Output = T> + Send + 'a>>;

pub(crate) trait OperationResultCodec: Sized + Send + Sync + 'static {
    const SCHEMA_VERSION: u32;
    fn encode_canonical(&self) -> Result<CanonicalBytes, TrustGatewayError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, TrustGatewayError>;
}

/// `Err` 只表示编排/完整性/依赖故障；已经 durable 的业务失败使用
/// `TrustExecutionOutcome::Failed`，不能混在 transport error 中。
pub(crate) enum TrustExecutionOutcome<R> {
    Completed(OperationReceipt<R>),
    InProgress(OperationProgress<R>),
    Failed(OperationFailureStatus),
}

pub(crate) struct OperationProgress<R> {
    status: StableOperationStatus,
    /// result 已 durable、但 domain marker/outbox/projection 尚未全部收敛时存在。
    committed: Option<OperationReceipt<R>>,
}

pub(crate) struct StableOperationStatus {
    operation_id: OperationId,
    state: OperationState,
    accepted_at: Timestamp,
    correlation_id: CorrelationId,
}

pub(crate) struct OperationFailureStatus {
    status: StableOperationStatus,
    error_code: StableOperationErrorCode,
    retryable: bool,
}

pub(crate) enum MutationApplyError {
    Rejected {
        code: StableOperationErrorCode,
        retryable: bool,
    },
    Indeterminate {
        code: StableOperationErrorCode,
    },
}

pub(crate) mod domain_post_commit_sealed {
    pub trait Sealed {}
}

pub(crate) trait DomainPostCommitPayload:
    domain_post_commit_sealed::Sealed + Sized + Send + Sync + 'static
{
    fn marker() -> PostCommitMarkerKind;
    fn encode_canonical(&self) -> Result<CanonicalBytes, TrustGatewayError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, TrustGatewayError>;
}

pub(crate) struct DomainPostCommitDeclaration {
    marker: PostCommitMarkerKind,
    schema_version: u32,
    canonical_payload: Zeroizing<Vec<u8>>,
    payload_fingerprint: ContentHash,
}

/// Gateway 每次只借出一个仍 pending 的 domain marker；callback 成功返回后
/// Gateway 立即 CAS ack。callback 无法取得 outbox marker，也无法保存 capability。
pub(crate) struct DomainPostCommitTask<'a> {
    marker: PostCommitMarkerKind,
    access: &'a AuthorizedCommittedWrite,
    durable: &'a DurablePostCommitTask,
}

impl<'a> DomainPostCommitTask<'a> {
    pub(crate) fn marker(&self) -> PostCommitMarkerKind;
    pub(crate) fn access(&self) -> &'a AuthorizedCommittedWrite;
    pub(crate) fn decode<T: DomainPostCommitPayload>(
        &self,
    ) -> Result<T, TrustGatewayError>;
}

/// 给不声明 domain marker 的 mutation 使用；若 durable record 意外出现 marker，
/// 必须 fail closed，不能静默 ack。
pub(crate) fn no_domain_post_commit<'a>(
    task: DomainPostCommitTask<'a>,
) -> BoxTrustFuture<'a, Result<(), DomainPostCommitError>>;

/// private type-state；不返回 service。它线性持有 committed authority、最新
/// operation revision、verified replay/result 与唯一 deterministic outbox event。
pub(crate) struct CommittedFinalization<R> {
    /* private fields */
}

pub(crate) struct AppliedMutation<R> {
    response: R,
    target: TargetRef,
    mutation_kind: CommittedMutationKind,
    aggregate_version: Option<AggregateVersion>,
    projection_destinations: BTreeSet<ProjectionDestinationDescriptor>,
    domain_post_commit: BTreeMap<PostCommitMarkerKind, DomainPostCommitDeclaration>,
    internal_outbox_payload: CanonicalJson,
}

pub(crate) struct AuthorizedRecoveryPlan {
    plan: VerifiedRecoveryPlan,
    step_grants: BTreeMap<RecoveryStepId, OperationRecoveryCapability>,
}

pub(crate) struct AuthorizedRecoveredMutation<R> {
    applied: AppliedMutation<R>,
    /* verified operation/intent/plan/lease binding; private */
}

impl AuthorizedRecoveryPlan {
    pub(crate) fn kind(&self) -> RecoveryPlanKind;
    pub(crate) fn decode_step<T: RecoveryStepPayload>(
        &mut self,
        step_id: &RecoveryStepId,
    ) -> Result<AuthorizedRecoveryStep<T>, TrustGatewayError>;
    fn finish<R: OperationResultCodec>(
        self,
        applied: AppliedMutation<R>,
    ) -> Result<AuthorizedRecoveredMutation<R>, TrustGatewayError>;
}

pub struct OperationReceipt<R> {
    operation_id: OperationId,
    state: OperationState,
    accepted_at: Timestamp,
    completed_at: Option<Timestamp>,
    correlation_id: CorrelationId,
    required_projection_barriers: BTreeSet<ProjectionBarrier>,
    result: R,
    trust: TrustReceipt,
}

impl<R> OperationReceipt<R> {
    pub fn operation_id(&self) -> &OperationId;
    pub fn state(&self) -> OperationState;
    pub fn accepted_at(&self) -> Timestamp;
    pub fn completed_at(&self) -> Option<Timestamp>;
    pub fn correlation_id(&self) -> &CorrelationId;
    pub fn result(&self) -> &R;
    pub(crate) fn required_projection_barriers(&self) -> &BTreeSet<ProjectionBarrier>;
}

impl<R> OperationProgress<R> {
    pub(crate) fn status(&self) -> &StableOperationStatus;
    pub(crate) fn committed(&self) -> Option<&OperationReceipt<R>>;
    pub(crate) fn into_parts(self)
        -> (StableOperationStatus, Option<OperationReceipt<R>>);
}

impl StableOperationStatus {
    pub(crate) fn operation_id(&self) -> &OperationId;
    pub(crate) fn state(&self) -> OperationState;
    pub(crate) fn accepted_at(&self) -> Timestamp;
    pub(crate) fn correlation_id(&self) -> &CorrelationId;
}

impl OperationFailureStatus {
    pub(crate) fn status(&self) -> &StableOperationStatus;
    pub(crate) fn error_code(&self) -> StableOperationErrorCode;
    pub(crate) fn retryable(&self) -> bool;
}

impl<R> AppliedMutation<R> {
    pub(crate) fn new(
        response: R,
        target: TargetRef,
        mutation_kind: CommittedMutationKind,
        aggregate_version: Option<AggregateVersion>,
        projection_destinations: BTreeSet<ProjectionDestinationDescriptor>,
        domain_post_commit: BTreeMap<PostCommitMarkerKind, DomainPostCommitDeclaration>,
        internal_outbox_payload: CanonicalJson,
    ) -> Result<Self, TrustGatewayError>;
}

impl DomainPostCommitDeclaration {
    pub(crate) fn from_typed<T: DomainPostCommitPayload>(
        payload: &T,
        schema_version: u32,
    ) -> Result<Self, TrustGatewayError>;
}

pub(crate) trait TrustOperationGateway: Send + Sync {
    fn execute<Command, R, Apply, ApplyFuture, PostCommit>(
        &self,
        ctx: AuthorizedCommandContext,
        command: Command,
        apply_after_intent: Apply,
        complete_domain_marker: PostCommit,
    ) -> impl Future<Output = Result<TrustExecutionOutcome<R>, TrustGatewayError>> + Send
    where
        Command: Send + 'static,
        R: OperationResultCodec,
        Apply: FnOnce(AuthorizedWrite, Command) -> ApplyFuture + Send,
        ApplyFuture:
            Future<Output = Result<AppliedMutation<R>, MutationApplyError>> + Send,
        PostCommit: for<'a> FnMut(DomainPostCommitTask<'a>)
                -> BoxTrustFuture<'a, Result<(), DomainPostCommitError>>
            + Send;
}

/// 只注入 recovery worker 的 Gateway facet。Gateway 在 callback 前完成 lease、
/// intent、plan 验证，并在 callback 后独占 result append/finalization；worker
/// 没有任何 append/outbox authority。
pub(crate) trait TrustRecoveryGateway: Send + Sync {
    fn recover<Command, R, Apply, PostCommit>(
        &self,
        control: &SystemReadCapability,
        leased: LeasedPendingOperation,
        command: Command,
        apply_current_state: Apply,
        complete_domain_marker: PostCommit,
    ) -> impl Future<Output = Result<TrustExecutionOutcome<R>, TrustGatewayError>> + Send
    where
        Command: Send + 'static,
        R: OperationResultCodec,
        Apply: for<'a> FnOnce(
                &'a mut AuthorizedRecoveryPlan,
                Command,
            ) -> BoxTrustFuture<'a, Result<AppliedMutation<R>, RecoveryApplyError>>
            + Send,
        PostCommit: for<'a> FnMut(DomainPostCommitTask<'a>)
                -> BoxTrustFuture<'a, Result<(), DomainPostCommitError>>
            + Send;
}

/// bootstrap 按 authority-split 蓝图一次性 move 进 Gateway 的非 Clone handles；
/// 字段私有，不能由普通 service 或测试请求构造。
pub(crate) struct TrustGatewayAuthorityHandles {
    /* OperationProofVerifier + OperationRecoveryCapabilityIssuer */
    /* TrustAppendCapabilityIssuer + TrustAppendReceiptVerifier */
    /* OperationOutboxCapabilityIssuer */
}

pub(crate) struct TrustGateway<T, O, Cipher>
where T: TrustEventStore,
      O: OperationStore + OperationOutbox,
      Cipher: RecoveryCipher {
    /* stores + RecoveryPlanProtector<Cipher> + trusted Clock */
    /* operation proof verifier/recovery issuer */
    /* TrustAppendCapabilityIssuer + TrustAppendReceiptVerifier */
    /* OperationOutboxCapabilityIssuer；仅签 exact operation/kind/event fingerprint */
}

impl<T, O, Cipher> TrustGateway<T, O, Cipher>
where T: TrustEventStore,
      O: OperationStore + OperationOutbox,
      Cipher: RecoveryCipher {
    pub(crate) fn new(
        trust_events: Arc<T>,
        operations: Arc<O>,
        protector: RecoveryPlanProtector<Cipher>,
        clock: Arc<dyn Clock>,
        authorities: TrustGatewayAuthorityHandles,
    ) -> Result<Self, TrustGatewayError>;
}

impl<T, O, Cipher> TrustOperationGateway for TrustGateway<T, O, Cipher>
where T: TrustEventStore,
      O: OperationStore + OperationOutbox,
      Cipher: RecoveryCipher {
    fn execute<Command, R, Apply, ApplyFuture, PostCommit>(
        &self,
        ctx: AuthorizedCommandContext,
        command: Command,
        apply_after_intent: Apply,
        complete_domain_marker: PostCommit,
    ) -> impl Future<Output = Result<TrustExecutionOutcome<R>, TrustGatewayError>> + Send
    where
        Command: Send + 'static,
        R: OperationResultCodec,
        Apply: FnOnce(AuthorizedWrite, Command) -> ApplyFuture + Send,
        ApplyFuture:
            Future<Output = Result<AppliedMutation<R>, MutationApplyError>> + Send,
        PostCommit: for<'a> FnMut(DomainPostCommitTask<'a>)
                -> BoxTrustFuture<'a, Result<(), DomainPostCommitError>>
            + Send;
}

impl<T, O, Cipher> TrustRecoveryGateway for TrustGateway<T, O, Cipher>
where T: TrustEventStore,
      O: OperationStore + OperationOutbox,
      Cipher: RecoveryCipher {
    fn recover<Command, R, Apply, PostCommit>(
        &self,
        control: &SystemReadCapability,
        leased: LeasedPendingOperation,
        command: Command,
        apply_current_state: Apply,
        complete_domain_marker: PostCommit,
    ) -> impl Future<Output = Result<TrustExecutionOutcome<R>, TrustGatewayError>> + Send
    where
        Command: Send + 'static,
        R: OperationResultCodec,
        Apply: for<'a> FnOnce(
                &'a mut AuthorizedRecoveryPlan,
                Command,
            ) -> BoxTrustFuture<'a, Result<AppliedMutation<R>, RecoveryApplyError>>
            + Send,
        PostCommit: for<'a> FnMut(DomainPostCommitTask<'a>)
                -> BoxTrustFuture<'a, Result<(), DomainPostCommitError>>
            + Send;
}
```

Gateway 的固定时序如下：

进入 `execute` 前只允许完成认证、目标级授权、语法/大小/ID canonicalization 与 command hash；任何可能随时间改变的 current-state read、If-Match、active-schema、uniqueness、governance或引用存在性判断都必须位于 `apply_after_intent` 内。Gateway 只对 `Acquired` 调用该 closure；所有 `Existing*` 分支在重新授权后直接重放/返回状态。这样同 idempotency key、同 command、同旧 ETag 的响应丢失重试不会因为当前状态已经前进而先变成 404/409/412。

1. 用 `AuthorizedCommandContext` 和 canonical command hash 在 `OperationStore` reserve idempotency key；Store 唯一插入 candidate operation，冲突时读取原 operation 并比较 hash。
2. 只有 `ReservationResult::Acquired` 携带由 Store-side `OperationProofIssuer` 签发的短期 `OperationReservationProof`。Gateway 用自己独占的 `OperationProofVerifier` 针对原 command context + winner operation ID 重建 descriptor并验证，然后才构造 `AuthorizedOperationContext`；再用仅 Gateway 持有的 `TrustAppendCapabilityIssuer` 生成绑定 operation/stream 的 capability。`ExistingInProgress` 映射为 `InProgress { committed: None }`；`ExistingCompleted` 解码原 response、恢复原 receipt并映射为 `Completed`；`ExistingFailed` 映射为 `Failed`。三者都不追加新 intent。
3. Gateway 使用同一个 stream-bound capability 读取 chain head，构造 `PendingIntentEvent` 并调用 `append_intent`。concrete Store 先用配对 capability verifier 校验实际 scope，durable append 后才用 receipt issuer 返回 `AppendedIntentEvent`。Gateway 先借用 appended receipt CAS 回填 operation marker，再把 pending + appended 按值交给 `recorded_intent`；该函数内部用 Gateway-only receipt verifier 验证并消费二者，生成 `RecordedIntent`，随后线性构造 `AuthorizedWrite`。`Lifecycle(Accepted)` 也使用绑定exact operation/kind/event ID/fingerprint的`OperationOutboxCapability`幂等enqueue；不能为“只是通知”退回通用系统写权限。
4. `apply_after_intent` 只接收 `AuthorizedWrite`；需要 intent只读字段时通过checked accessor获取，不能再持有一个可独立重组的`RecordedIntent`副本。领域apply与current-state Store CAS都消费/借用该type-state，成功返回checked `AppliedMutation<R>`：声明稳定target/mutation kind、aggregate version、有限deterministic projection destinations、typed domain post-commit declarations和最小internal outbox payload。每个declaration由sealed `DomainPostCommitPayload` canonical codec构造，marker唯一且不能包含保留的`CommittedOutboxEnqueued`。
5. 成功/失败都由 Gateway phase-typed append result。成功路径把pending + appended按值消费为`(verified appended, TrustReceipt)`，Gateway用receipt的operation/stream/sequence与每个预声明destination构造精确`ProjectionBarrier`，再把`AuthorizedWrite`线性升级为`AuthorizedCommittedWrite`；Gateway把domain declaration按operation/result绑定的AAD加密并通过 OperationStore port 的 checked constructor形成`DurablePostCommitTask`，`commit_result`原子保存replay response、durable domain tasks/barriers，并强制加入`CommittedOutboxEnqueued` marker。`MutationApplyError::Rejected`同样先append failed result，再由Gateway调用`record_failure`保存stable error/retryable并返回`TrustExecutionOutcome::Failed`；`Indeterminate`不猜测失败结果，保留recovery marker并返回`InProgress`。二者都不把`AuthorizedWrite`返回caller。只有reservation前故障、无法关联稳定operation的输入错误或fail-closed完整性故障才返回外层`Err`。
6. result commit 后 Gateway 立即进入 private `CommittedFinalization<R>`，不会把 `AuthorizedCommittedWrite` 作为返回值泄漏给 service。它按当前 durable pending set 逐个解密并验证marker payload fingerprint，构造 `DomainPostCommitTask` 调用 callback；callback用`task.decode::<T>()`再次执行kind/schema/decode-reencode校验，只能借用该 marker 的 committed authority执行幂等领域收尾，成功后 Gateway 立即 CAS ack 并刷新 revision。领域写成功但 ack 前 crash 时，`ExistingPostCommit`/recovery 从durable task payload再次调用同一 callback，因此callback与对应Store方法必须把“同operation、同payload已完成”视为成功。callback出现可重试故障时Gateway返回带稳定operation状态的`InProgress`，而不是遗失一个未finalize的对象。
7. domain markers收敛后，Gateway从verified result/replay构造唯一deterministic committed outbox event，并让私有`OperationOutboxCapabilityIssuer`针对tenant、operation、event kind、source result event、outbox event ID及完整event fingerprint签发一次窄`OperationOutboxCapability`；`OperationOutbox::enqueue`必须验证这个scope，不能继续接受通用`SystemWriteCapability`。enqueue成功后才ack `CommittedOutboxEnqueued`。outbox一旦durable，ProjectionWorker可以并发推进甚至先清空barrier，所以任何marker ack/barrier ack都只在**两组集合同时为空**时进入`Completed`；只清空marker时，barrier非空进入/保持`Projecting`，只清空barrier时，marker非空保持`PostCommitPending/Committed`，不得依赖“outbox marker一定先ack”的时序假设。

`TrustExecutionOutcome` 是唯一 crate 内返回边界：`Completed` 一定是 operation 终态；`InProgress` 一定包含 durable winner 的稳定 status，若 result 已落盘还可携带 `committed: Some(OperationReceipt<R>)`，供 Graph 返回 committed edge + projection barrier、供 Resource/其他用例取得稳定 operation ID 后查询统一状态；`Failed` 表示已有 durable failed result。service 不根据外层 `Err` 猜 operation 是否存在。

幂等 `ExistingPostCommit` 由 Store-side issuer 对当前 durable result、operation revision、pending marker set和durable domain-task fingerprints签发 `OperationReplayProof`；Gateway 从 `OperationReplayRef` 重算 result/task fingerprint，用 verifier验证后才调用 `CommittedFinalization::after_verified_replay`。fresh result、verified replay与recovery result三条入口随后执行**同一个** `complete domain markers -> scoped outbox enqueue -> ack outbox marker -> derive outcome` 函数，不存在只在首请求执行的旁路。replay只为当前 revision仍 pending 的domain marker解密对应task；已ack marker不重跑。`ExistingCompleted` 直接重放结果，不签发post-commit/outbox authority；`Projecting` 返回 `InProgress { committed: Some(...) }`，不重复current-state mutation。

恢复使用与普通 execution 分离的 `TrustRecoveryGateway` facet，但仍复用上面的 committed finalizer。`recover` 接收 leased snapshot 后，必须使用 Gateway 自身注入的可信 `Clock` 取得当前时间，再调用 `OperationStore::load_leased_for_recovery` 验证当前 lease；worker 不传 `now`，不能用过旧时间延长 capability。Gateway 用 `SystemReadCapability(RuntimeRecovery)` 按 stable intent ID 读取 TrustEvent；校验 tenant/operation/target/command hash；再由 core-owned `RecoveryPlanProtector::open_verified` 对完整 AAD、envelope/schema、每个 step fingerprint 和 durable plan hash 做验证。全部通过后，Gateway 从 leased snapshot 提取 `RecoveryLeaseBinding`，遍历 verified step descriptors，并让唯一持有的 `OperationRecoveryCapabilityIssuer` 为每个 step分别签发绑定 intent/plan/step/target/leased revision/lease fingerprint/deadline 的短期 grant；`valid_until = min(gateway_now + configured_ttl, lease_until)`。

`AuthorizedRecoveryPlan` 只保存 private-field verified plan 与按 step ID 索引的 grants，不暴露 raw capability/plaintext，也没有拆分接口。Gateway把`&mut AuthorizedRecoveryPlan`借给kind-specific recovery callback；callback调用`decode_step<T>`时，方法先从verified envelope取对应canonical bytes，经sealed typed codec decode + re-encode，核对descriptor target/fingerprint，再原子移出该step grant并构造`AuthorizedRecoveryStep<T>`。未知/重复step、kind/schema不匹配、缺grant或payload hash不同都fail closed。Store只能接收这个sealed wrapper；不能接收裸`OperationRecoveryCapability + T`。

callback完成全部白名单current-state Store步骤并返回deterministic `AppliedMutation<R>` 后，控制权必然回到 Gateway。Gateway按值消费`AuthorizedRecoveryPlan`调用private `finish`：拒绝未消费/多余step，验证applied target、mutation kind、projection destinations与verified operation/plan一致，生成`AuthorizedRecoveredMutation<R>`。只有这个type-state能进入recovery result append；worker的`SystemWriteCapability(RuntimeRecovery)`只能租约/控制状态，不能append Trust result、commit result、完成domain marker或enqueue committed outbox。Gateway重新读取chain head，phase-typed append/验证result，提交replay material，随后与fresh/replay完全相同地执行domain callback、scoped outbox enqueue和双集合终态判断。

若 leased operation 已有 durable result，则 recovery 不再调用current-state callback。`OperationStore`必须从同一次leased durable read返回replay material、当前revision/pending marker set与Store-side签发的recovery replay proof；Gateway重算descriptor验证后直接进入`CommittedFinalization::after_verified_replay`。若outbox已存在但marker未ack，仍以相同event ID/fingerprint幂等enqueue后再ack；若barrier已被projector抢先清空，finalizer只清marker并在两集合均空时完成。若状态已经`Projecting`且marker为空，recovery只确保同一outbox仍可租用并返回`InProgress`，不伪造projection ack。

reservation 不是业务 current-state mutation，因此不需要 `RecordedIntent`；它只能占用 idempotency key 和保存 recovery marker，不能写 Entity/Graph/Resource/Registry。并发相同请求在 reservation 层收敛，只有 owner 拿到 proof。owner 若在 intent 前崩溃，recovery 绝不猜测或自动执行原 command：确认稳定 intent event ID 不存在后，把同一 operation 标记 `AwaitingAuthorizedRetry` 并释放 owner；下次同 key/同 command 的正常请求重新认证/授权后可 reacquire 同一 operation 并取得新 proof。application service使用上面的`FnOnce -> Future + Send` apply与HRTB boxed post-commit callback；HTTP handler不能直接调用closure，adapter也不能保存任一type-state。

## 不变量

- `operation_id` 和 idempotency key 在 tenant + actor + route 范围唯一。
- candidate operation ID 只在 reservation 插入成功时生效；冲突 loser 必须使用 Store 返回的原 operation，不能保留自己的 candidate ID。
- command canonical hash 与 idempotency record 绑定。
- mutation service 不得在 `execute` 前读取 mutable aggregate来决定 If-Match/业务冲突；这些判断只在 Acquired closure执行，预期拒绝通过 `MutationApplyError::Rejected`形成可幂等重放的 failed result。
- intent 在任何当前状态写入前可审计地落盘。
- `AuthorizedWrite` 必须绑定 RecordedIntent、target、tenant、actor 和 command hash；不能在 intent 前构造。
- CAS 写入失败产生明确 failed/conflict result，不覆盖新版本。
- committed state 必须能关联 intent/result event。
- `OperationReceipt` 的 `accepted_at` 与 `correlation_id` 来自 durable operation winner，幂等 replay必须返回原值；`completed_at`只在operation已进入终态时存在。required projection barriers属于crate内operation metadata，不进入DTO；幂等replay必须恢复同一集合。HTTP mapper直接使用公开只读字段，不允许为满足DTO临时使用当前时间或补查Store。
- `RecordedIntent` 只能由成功的 intent append result 构造，`TrustReceipt` 只能由成功的 result append result 构造；纯 domain builder 不返回二者。
- append capability/receipt 使用 domain-separated 双向 authority handles；Gateway 不持有 receipt issuer，Store 不持有 capability issuer。
- reservation/replay proof 必须分别由 Store-side issuer 签发、由 Gateway-side verifier 针对重建 descriptor 验证；proof type 或 `pub(crate)` 可见性本身不构成可信依据。
- recovery grant 必须逐 step 签发并由 `AuthorizedRecoveryStep<T>` 封装；whole-plan capability 不得直接进入任何 current-state Store。
- recovery callback返回后必须由Gateway消费完整plan并append result；worker/control面没有“result already applied”之类可用`SystemWriteCapability`直接置位的接口。
- service 只能在 `AppliedMutation` 中声明 projection destination，不能提交 source stream/sequence或自造barrier；Gateway从durable result receipt构造source并拒绝destination重复/越过target。这样GraphService返回的barrier与OperationStore/outbox保存的barrier来自同一集合。
- domain post-commit task必须与result一起durable保存并纳入replay fingerprint；否则`ExistingPostCommit`/crash recovery没有足够输入安全重放。typed payload使用operation/result绑定AAD加密，callback不能依赖首请求栈上的捕获值。
- `CommittedOutboxEnqueued` 是Gateway/Store保留marker，`AppliedMutation::new` 拒绝service自行提交；internal outbox payload和domain task payload分别通过kind-specific size/schema检查，不能把领域对象或敏感字段整包序列化。
- 所有Gateway enqueue都使用绑定exact event fingerprint的`OperationOutboxCapability`；通用`SystemWriteCapability`不能创建或替换operation outbox event。
- `Completed` 的判定永远是pending post-commit marker set与pending projection barrier set同时为空；两个ack路径允许任意交错并用revision CAS收敛。
- 恢复任务可以安全重试且不会重复副作用。
- actor、occurred_at、FactSource 和 trust reference 由可信上下文生成，不取自客户端 PropertyFact。

## 跨端口配套契约

本文件引用的authority/type-state需要相邻蓝图保持以下精确契约，不能在adapter中临时降级：

- Permission 定义non-clone `OperationOutboxCapability`及domain-separated issuer/verifier。descriptor至少绑定tenant、operation ID、outbox event ID、event kind、source result event（`Accepted`可为空）、schema version与完整canonical event fingerprint；expiry只覆盖一次短操作。
- `OperationOutbox::enqueue`接收`&OperationOutboxCapability`并由adapter-side verifier校验actual event；Gateway的正常写和recovery都不使用`SystemWriteCapability`enqueue。lease/consume是worker的另一组scoped authority，不能反向创建event。
- `CommittedResultRecord`与`OperationReplayRef`保存每个pending domain marker对应、由 OperationStore port 拥有的`DurablePostCommitTask`；replay fingerprint/proof覆盖task schema、ciphertext hash与payload fingerprint。只保存marker enum不足以crash replay，port 也不能反向依赖 service 类型。
- recovery leased read需返回明确的`NeedsCurrentState(verified plan binding)`、`ExistingPostCommit(replay + proof)`或`Projecting(replay + proof)`，proof绑定leased revision、pending marker/task fingerprints与barrier set；Gateway不能只凭`PendingOperation`字段自签replay authority。
- `ack_post_commit_marker`与`ack_projection_barrier`都以最新revision做CAS并重读两组pending set；两条路径可任意交错，只有两组都空才写`Completed/completed_at`。

## Mongo 内写入

正确性基线已经固定为 portable two-phase：reservation → append intent → CAS current state → append result → enqueue outbox；依靠 operation record、稳定唯一键和 recovery worker 修复中断。核心端口只假设单 document CAS。

Mongo transaction 仅允许作为等价的部署优化，用于合并其中可共同提交的 Mongo 步骤；它不能跳过 intent-before-current-state、phase-typed append、capability 或 recovery marker，也不能成为 MinIO 一致性的前提。

## Mongo + ObjectStore

```text
create staging object
-> stream upload + checksum
-> record intent
-> mark upload session Completing + create Resource current state
-> record committed
-> mark upload session Completed from TrustReceipt
-> optional later bind operation (new intent/current binding/result)
```

不做分布式事务。UploadSession/Resource complete 与 ResourceBinding 是两个明确 operation；未形成 Resource 的 staging object 由 orphan GC 清理，已形成 Resource 但尚未绑定不等于 orphan。重复 complete 必须按稳定 upload/resource/operation ID 幂等。

## 可见性

- `TrustOperationGateway` 与 `TrustGateway::execute` 只给 application service 使用。
- `TrustRecoveryGateway` 作为单独 facet 只注入 operation recovery worker；application service 不通过 `TrustOperationGateway` 获得 recovery 方法。
- `AuthorizedRecoveryPlan`、step grant map 和 `decode_step` 均为 `pub(crate)`；raw capability/verified plaintext 没有 getter，Store 只看到 `AuthorizedRecoveryStep<T>`。
- raw `TrustEventStore` 不注入 HTTP handler。
- operation status/receipt 可以映射为公开 DTO，event hash 和内部失败细节默认不公开。

## 依赖允许与禁止

允许依赖 Trust/Permission domain、TrustEventStore、OperationStore/Outbox、RecoveryPlanProtector、canonical hash/crypto authority、clock 和 typed application callback。禁止依赖 HTTP DTO、Mongo/BSON、S3 concrete SDK、前端模型或运行时全局 service locator。

## 非目标

- 不处理普通只读 query，不替代 PermissionEngine 或领域业务校验。
- 不承诺跨 Mongo/MinIO 分布式事务，不把 outbox/runtime event 当 TrustEvent。
- 不允许调用方提交 raw TrustEvent、receipt、proof signer 或恢复 capability。

## TODO（实现阻塞）

1. 可选 Mongo transaction 能安全合并哪些步骤，以及不支持 transaction 时相同 marker 的恢复表。
2. `OperationStore` / `OperationOutbox` 与 TrustEvent append 的 lease/backoff、补偿和 retention 参数。
3. intent payload 的数据最小化与敏感字段加密。
4. hash chain 是每 tenant、每 aggregate 还是全局 stream。
5. failed operation 的重试、人工干预和 retention。
6. `OperationResultCodec` 的schema迁移窗口、旧response解码测试向量与encrypted replay retention参数。
