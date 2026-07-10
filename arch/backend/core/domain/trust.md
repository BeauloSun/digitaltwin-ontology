# Trust Operation 领域模型

> 对应未来文件：`backend/src/domain/trust.rs`

## 职责

定义所有正式 mutation 的可信操作、append-only 事件、hash chain 和提交凭据。Trust 不是“先打印日志再直接写库”；它必须成为 mutation 编排和失败恢复的一部分。

## 数据结构与不变量

```rust
pub struct TrustOperation {
    tenant_id: TenantId,
    operation_id: OperationId,
    idempotency_key: IdempotencyKey,
    actor: ActorRef,
    kind: OperationKind,
    target: TargetRef,
    input_hash: ContentHash,
    expected_state: ExpectedState,
    authorization_fingerprint: ContentHash,
    timestamp: Timestamp,
}

pub struct TrustEvent {
    tenant_id: TenantId,
    id: TrustEventId,
    stream_id: EventStreamId,
    sequence: EventSequence,
    operation_id: OperationId,
    operation_kind: OperationKind,
    target: TargetRef,
    actor: ActorRef,
    phase: TrustEventPhase,
    command_hash: ContentHash,
    authorization_fingerprint: ContentHash,
    governance_decision: Option<GovernanceDecisionRef>,
    before_state_hash: Option<ContentHash>,
    after_state_hash: Option<ContentHash>,
    previous_event_hash: Option<ContentHash>,
    event_hash: ContentHash,
    payload_schema_version: u32,
    created_at: Timestamp,
}

pub struct PendingIntentEvent(TrustEvent);
pub struct PendingResultEvent(TrustEvent);

pub struct AppendedIntentEvent {
    tenant_id: TenantId,
    operation_id: OperationId,
    event_id: TrustEventId,
    stream_id: EventStreamId,
    sequence: EventSequence,
    event_hash: ContentHash,
    append_authenticator: TrustAppendReceiptAuthenticator,
}

pub struct AppendedResultEvent {
    tenant_id: TenantId,
    operation_id: OperationId,
    event_id: TrustEventId,
    stream_id: EventStreamId,
    sequence: EventSequence,
    event_hash: ContentHash,
    outcome: OperationOutcomeKind,
    append_authenticator: TrustAppendReceiptAuthenticator,
}

pub(crate) struct TrustAppendCapabilityIssuer {
    signing_authority: TrustAppendCapabilitySigningAuthority,
}

pub(crate) struct TrustAppendCapabilityVerifier {
    verification_authority: TrustAppendCapabilityVerificationAuthority,
}

pub(crate) struct TrustAppendReceiptIssuer {
    signing_authority: TrustAppendReceiptSigningAuthority,
}

pub(crate) struct TrustAppendReceiptVerifier {
    verification_authority: TrustAppendReceiptVerificationAuthority,
}

pub(crate) struct TrustAppendAuthority { /* non-Clone bootstrap root */ }
pub(crate) struct TrustAppendAuthorityHandles {
    pub(crate) capability_issuer: TrustAppendCapabilityIssuer,
    pub(crate) capability_verifier: TrustAppendCapabilityVerifier,
    pub(crate) receipt_issuer: TrustAppendReceiptIssuer,
    pub(crate) receipt_verifier: TrustAppendReceiptVerifier,
}
struct TrustAppendCapabilitySigningAuthority;
struct TrustAppendCapabilityVerificationAuthority;
struct TrustAppendReceiptSigningAuthority;
struct TrustAppendReceiptVerificationAuthority;
struct TrustAppendCapabilityAuthenticator(Vec<u8>);
struct TrustAppendReceiptAuthenticator(Vec<u8>);

pub(crate) struct DurableAppendIdentity {
    pub(crate) tenant_id: TenantId,
    pub(crate) operation_id: OperationId,
    pub(crate) event_id: TrustEventId,
    pub(crate) stream_id: EventStreamId,
    pub(crate) sequence: EventSequence,
    pub(crate) event_hash: ContentHash,
}

pub enum TrustEventPhase { Intent, Result }

pub struct TrustReceipt {
    operation_id: OperationId,
    event_id: TrustEventId,
    stream_id: EventStreamId,
    sequence: EventSequence,
    event_hash: ContentHash,
}

pub struct RecordedIntent {
    operation_id: OperationId,
    intent_event_id: TrustEventId,
    command_hash: ContentHash,
    target: TargetRef,
    recorded_at: Timestamp,
}

pub struct AuthorizedWrite {
    operation: AuthorizedOperationContext,
    recorded_intent: RecordedIntent,
}

pub struct AuthorizedCommittedWrite {
    tenant_id: TenantId,
    operation_id: OperationId,
    target: TargetRef,
    receipt: TrustReceipt,
    allowed_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct TrustAppendCapability {
    tenant_id: TenantId,
    operation_id: OperationId,
    stream_id: EventStreamId,
    authorization_fingerprint: ContentHash,
    reservation_fingerprint: ContentHash,
    expires_at: Timestamp,
    authenticator: TrustAppendCapabilityAuthenticator,
}
```

- event append-only，不允许 update/delete。
- 同一 `(tenant, stream, sequence)` 唯一；previous hash 必须匹配当前链尾。
- event hash 使用版本化 canonical serialization，不能直接 hash 调试字符串。
- idempotency key 的同一请求只产生一个逻辑结果；不同 payload 复用 key 必须拒绝。
- intent/result event ID 由 operation ID + phase 确定性派生或在 operation record 中预先固定；超时查证/恢复不得为同一 phase 生成新 ID。
- actor、permission/governance decision、before/after hash 由可信后端上下文生成。
- prepare_operation 重算 canonical command hash/target/expected state，并与 AuthorizedCommandContext 及 reservation fingerprint 全部匹配后才构造 intent。
- domain mutation 和 Store 写路径只接受 TrustGateway 在 intent durable append 后签发的 `RecordedIntent` / `AuthorizedWrite`；`TrustReceipt` 只在 committed result durable append 后产生并返回调用者。
- `TrustAppendCapability` 可在 intent 前由 TrustGateway 根据 reservation 后的 AuthorizedOperationContext 签发，但只允许向绑定的 operation/stream append TrustEvent，不能写任何 current-state Store。未持有有效 reservation proof 的相同幂等请求不能得到该 capability。
- append capability 与 durable append receipt 使用方向相反、domain-separated 的两组 authority handle：Gateway 只持有 capability issuer + receipt verifier；concrete TrustEventStore 只持有 capability verifier + receipt issuer。两种 authenticator 都是 Trust-local opaque type，不复用 Permission 的 private byte wrapper，也不能互相验证。
- `AuthorizedWrite`/`AuthorizedCommittedWrite` 定义在 Trust 而不是 Permission：前者必须同时持有 `AuthorizedOperationContext + RecordedIntent`，后者必须持有 committed `TrustReceipt`；Permission domain 因此不反向依赖 Trust。
- `TargetRef`、`OperationState`、`OperationOutcomeKind` 与 `PostCommitMarkerKind` 从中立 `core/control.rs` 导入，本文件不重复定义共享 enum。

## 接口伪代码

```rust
pub(crate) fn prepare_operation(
    context: &AuthorizedOperationContext,
    command: &CanonicalCommand,
    expected: ExpectedState,
) -> Result<PreparedOperation, TrustError>;

pub(crate) fn build_intent_event(
    prepared: &PreparedOperation,
    chain_head: ChainHead,
) -> Result<PendingIntentEvent, TrustError>;

pub(crate) fn recorded_intent(
    prepared: &PreparedOperation,
    pending: PendingIntentEvent,
    appended: AppendedIntentEvent,
    verifier: &TrustAppendReceiptVerifier,
) -> Result<RecordedIntent, TrustError>;

pub(crate) fn build_result_event(
    intent: &RecordedIntent,
    chain_head: ChainHead,
    outcome: OperationOutcome,
    state_hashes: StateHashes,
) -> Result<PendingResultEvent, TrustError>;

pub(crate) fn committed_result(
    intent: &RecordedIntent,
    pending: PendingResultEvent,
    appended: AppendedResultEvent,
    verifier: &TrustAppendReceiptVerifier,
) -> Result<(AppendedResultEvent, TrustReceipt), TrustError>;

pub(crate) fn verified_failed_result(
    intent: &RecordedIntent,
    pending: PendingResultEvent,
    appended: AppendedResultEvent,
    verifier: &TrustAppendReceiptVerifier,
) -> Result<AppendedResultEvent, TrustError>;

impl AuthorizedWrite {
    pub(crate) fn after_recorded_intent(
        operation: AuthorizedOperationContext,
        intent: RecordedIntent,
    ) -> Result<Self, TrustError>;
    pub fn recorded_intent(&self) -> &RecordedIntent;
}

impl TrustReceipt {
    pub fn operation_id(&self) -> &OperationId;
    pub fn event_id(&self) -> &TrustEventId;
    pub fn stream_id(&self) -> &EventStreamId;
    pub fn sequence(&self) -> EventSequence;
    pub fn event_hash(&self) -> &ContentHash;
}

impl AuthorizedCommittedWrite {
    pub(crate) fn after_result_append(
        write: AuthorizedWrite,
        receipt: TrustReceipt,
        markers: BTreeSet<PostCommitMarkerKind>,
        signer: &ProofSigner,
    ) -> Result<Self, TrustError>;
    pub(crate) fn after_verified_replay(
        replay: OperationReplayProof,
        expected: &OperationReplayDescriptor,
        receipt: TrustReceipt,
        verifier: &OperationProofVerifier,
        now: Timestamp,
    ) -> Result<Self, TrustError>;
    pub(crate) fn verify_marker(
        &self,
        operation_id: &OperationId,
        marker: PostCommitMarkerKind,
        now: Timestamp,
    ) -> Result<(), TrustError>;
}

impl PendingIntentEvent {
    pub(crate) fn as_event(&self) -> &TrustEvent;
}

impl PendingResultEvent {
    pub(crate) fn as_event(&self) -> &TrustEvent;
}

impl TrustAppendCapabilityIssuer {
    pub(crate) fn issue(
        &self,
        operation: &AuthorizedOperationContext,
        stream_id: EventStreamId,
        valid_until: Timestamp,
    ) -> Result<TrustAppendCapability, TrustError>;
}

impl TrustAppendCapabilityVerifier {
    pub(crate) fn verify_for_chain_head(
        &self,
        capability: &TrustAppendCapability,
        tenant_id: &TenantId,
        stream_id: &EventStreamId,
        now: Timestamp,
    ) -> Result<(), TrustError>;
    pub(crate) fn verify_for_append(
        &self,
        capability: &TrustAppendCapability,
        tenant_id: &TenantId,
        operation_id: &OperationId,
        stream_id: &EventStreamId,
        now: Timestamp,
    ) -> Result<(), TrustError>;
}

impl TrustAppendReceiptIssuer {
    pub(crate) fn issue_intent(
        &self,
        pending: &PendingIntentEvent,
        durable: DurableAppendIdentity,
    ) -> Result<AppendedIntentEvent, TrustError>;

    pub(crate) fn issue_result(
        &self,
        pending: &PendingResultEvent,
        durable: DurableAppendIdentity,
        outcome: OperationOutcomeKind,
    ) -> Result<AppendedResultEvent, TrustError>;
}

impl TrustAppendAuthority {
    pub(crate) fn generate(rng: &mut dyn CryptoRngCore) -> Self;
    pub(crate) fn split_domain_separated(self)
        -> TrustAppendAuthorityHandles;
}

impl TrustAppendReceiptVerifier {
    fn verify_intent(
        &self,
        pending: &PendingIntentEvent,
        appended: &AppendedIntentEvent,
    ) -> Result<(), TrustError>;
    fn verify_result(
        &self,
        pending: &PendingResultEvent,
        appended: &AppendedResultEvent,
    ) -> Result<(), TrustError>;
}

pub fn verify_chain(events: impl Iterator<Item = TrustEvent>)
    -> Result<ChainVerification, TrustError>;
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| TrustEvent/Receipt 的只读表示 | `pub` | ports、services、审计查询使用 |
| PendingIntentEvent / PendingResultEvent | `pub` 类型、private fields | phase-specific Store append 使用，caller 不能改 phase/ID/hash |
| AppendedIntentEvent / AppendedResultEvent | `pub` 类型、private fields、无普通构造器 | 只能由持有 private authority 的 issuer 在 durable append 后生成 |
| TrustAppendAuthority / handles | `pub(crate)`、non-Clone | library-private bootstrap 生成并一次性 domain-separated split；root 不进入 service graph |
| capability issuer / verifier | `pub(crate)` 类型、private key handles | issuer move 入 Gateway，verifier move 入 concrete Store；只签/验 stream-bound append capability |
| receipt issuer / verifier | `pub(crate)` 类型、private key handles | issuer move 入 concrete Store，verifier move 入 Gateway；只签/验 durable append receipt |
| append authenticator | private Trust-local newtype | capability 与 receipt 使用不同 tag type；不能由 Permission raw bytes 或另一方向 authority 构造 |
| DurableAppendIdentity | `pub(crate)` value record，不是 authority | concrete Store 从已确认持久化/精确幂等回读结果映射；单独构造它不能生成 receipt |
| RecordedIntent 类型 | `pub` 类型、`pub(crate)` 构造 | domain/ports 可验证，外部不能伪造 |
| AuthorizedWrite | `pub` 类型、private fields、`pub(crate)` checked conversion | 组合 permission context 与 durable intent，只允许正式 current-state Store 写入 |
| AuthorizedCommittedWrite | `pub` 类型、private fields、`pub(crate)` checked conversion | 只完成 durable result 明确列出的 post-commit marker |
| TrustAppendCapability | `pub` 类型、private/`pub(crate)` 构造 | TrustEventStore SPI 使用，不能充当 AuthorizedWrite |
| verify_chain | `pub` | 审计能力 |
| prepare/build/type-state conversion | `pub(crate)` | 仅可信编排层调用；conversion 必须消费 pending event 与 issuer 生成的 Store append result |
| hash/sequence/actor setters | private | 禁止伪造 |
| raw root secret/key bytes | 不进入长期 domain value | bootstrap 只注入 opaque non-Clone authority handle；event/capability 不序列化 key material |

## 依赖允许与禁止

允许依赖 `core/ids`、`core/control`、Permission 的 authorized context/proof verifier，以及 canonical serialization/hash 抽象；依赖方向固定为 `trust -> permission -> core`。禁止 Permission 反向引用 Trust 类型，禁止依赖 Mongo transaction、HTTP、日志框架；禁止 service 绕过事件端口直接构造 receipt。

library-private bootstrap 用 OS CSPRNG 生成一次 `TrustAppendAuthority` 并做 domain-separated split：capability issuer 与 receipt verifier 被 move 进 TrustGateway，capability verifier 与 receipt issuer 被 move 进 concrete Store。四个 handle 均不实现 Clone/Debug/Serialize、不提供 getter；root split 后被消费。即使其他 crate 模块能构造普通 value，也无法产生通过 production 配对 verifier 的 capability/receipt。测试 wiring 使用独立 authority，生产 handle 不泄露。

## 读写流程与并发

MVP 基线：TrustEvent 是权威的 operation/audit ledger，但不是唯一业务状态源。authorize/validate → reserve idempotency key → Gateway issuer 生成 stream-bound append capability → concrete Store verifier 校验后 append intent → Store 在 durable 成功后使用 receipt issuer 生成 phase-typed `AppendedIntentEvent` → Gateway receipt verifier 验证并生成 `RecordedIntent`/`AuthorizedWrite` → service 以 CAS 更新 Entity/Graph/Registry 当前状态 → append committed/failed result → Store 生成 `AppendedResultEvent` → Gateway 验证并生成 `TrustReceipt` → outbox/projector 更新可重建 projection。builder 只产生 `PendingIntentEvent/PendingResultEvent`；type-state conversion 按值消费 pending event 与 authenticated Store receipt，核对 tenant/operation/stream/event ID/hash，绝不能仅凭同 stream 的任意 append result 生成证明。链尾用 expected sequence + previous hash CAS 仲裁；intent 与结果之间的崩溃由 operation recovery worker 根据 operation id 和 aggregate version修复。

Trust payload 必须足以判断该 operation 是否已经应用并完成审计，但 MVP 不承诺仅靠 TrustEvent 重建所有领域状态。未来若升级为完整 Event Sourcing，需要独立 ADR 和 migration，不能通过 adapter 行为悄悄改变事实来源。

Mongo 与 MinIO 不使用分布式事务；Resource 上传先写不可变对象，再写可信事件/binding，孤儿对象异步清理。

## 非目标

- MVP 不做 HSM、TPM、Merkle 外部锚定。
- TrustEvent 不代替业务 domain validation 或 permission。
- 普通 tracing/runtime log 不等于 TrustEvent。

## TODO

- **已给出 MVP 推荐：TrustEvent 是 operation ledger，当前聚合状态是读取事实源；是否未来升级完整 Event Sourcing 仍需单独 review。**
- 明确 accepted/committed/failed 的事件状态机与 crash recovery。
- canonical JSON/二进制编码、hash algorithm 和 schema version。
- 多 stream 原子 mutation、outbox 与补偿策略。
- chain 按 tenant、entity 或 operation stream 分片的规则。
