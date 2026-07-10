# Permission 领域模型

> 对应未来文件：`backend/src/domain/permission.rs`

## 职责

定义身份上下文、可配置授权规则的输入输出，以及可由内部服务消费的授权证明。Role 和 Permission 是数据定义，不能硬编码为 Rust enum。

## 数据结构与不变量

```rust
pub struct ActorContext {
    tenant_id: TenantId,
    actor_id: ActorId,
    actor_type: ActorType,
    session_id: SessionId,
    attributes: AttributeBag,
}

pub struct RequestContext {
    actor: ActorContext,
    request_id: RequestId,
    correlation_id: CorrelationId,
    received_at: Timestamp,
}

pub struct AuthorizedCommandContext {
    request: RequestContext,
    proof: AuthorizationProof,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
    command_hash: ContentHash,
    target: TargetRef,
    expected_version: Option<AggregateVersion>,
}

pub struct OperationReservationProof {
    tenant_id: TenantId,
    operation_id: OperationId,
    reservation_fingerprint: ContentHash,
    reservation_nonce: ProofNonce,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct AuthorizedOperationContext {
    command: AuthorizedCommandContext,
    operation_id: OperationId,
    reservation: OperationReservationProof,
}

pub struct AuthorizedRead {
    request: RequestContext,
    proof: AuthorizationProof,
    descriptor: AuthorizedReadDescriptor,
    obligations: Vec<Obligation>,
    authenticator: ProofAuthenticator,
}

/// Store 重新验证 read capability 时使用的完整、不可替换绑定。
pub struct AuthorizedReadDescriptor {
    tenant_id: TenantId,
    action: PermissionAction,
    resource: ResourceDescriptor,
    expires_at: Timestamp,
}

pub struct AuthorizedQuery<Q> {
    request: RequestContext,
    proof: AuthorizationProof,
    query: Q,
    query_fingerprint: ContentHash,
    coarse_constraints: Vec<CoarseAccessConstraint>,
    budget: QueryBudget,
    obligations: Vec<Obligation>,
    query_authenticator: ProofAuthenticator,
}

pub struct QueryBudget {
    max_items: u32,
    max_depth: u8,
    max_expansions: u32,
    deadline: Timestamp,
}

/// Permission proof 所绑定的逻辑资源；不是 domain::resource::Resource，也不含物理位置。
pub struct ResourceDescriptor {
    tenant_id: TenantId,
    kind: PermissionResourceKind,
    canonical_key: CanonicalResourceKey,
    policy_scope_id: Option<PermissionScopeId>,
}

pub enum PermissionResourceKind {
    Target,
    Collection,
    Traversal,
    Subscription,
    SystemScope,
}

pub struct CanonicalResourceKey(Vec<u8>);

pub(crate) trait CanonicalPermissionResource {
    fn encode_permission_resource(&self) -> Result<CanonicalBytes, PermissionError>;
}

pub(crate) struct ProofNonce([u8; 32]);
pub(crate) struct ProofAuthenticator(Vec<u8>);
pub(crate) struct ProofSigner { /* non-Clone private key handle */ }

pub(crate) struct CapabilityAuthority { /* non-Clone root key handle */ }
pub(crate) struct CapabilityAuthorityHandles {
    pub(crate) query_issuer: QueryIssuer,
    pub(crate) read_issuer: AuthorizedReadIssuer,
    pub(crate) read_verifier: Arc<AuthorizedReadVerifier>,
    pub(crate) operation_proof_issuer: OperationProofIssuer,
    pub(crate) operation_proof_verifier: OperationProofVerifier,
    pub(crate) recovery_issuer: OperationRecoveryCapabilityIssuer,
    pub(crate) projection_issuer: ProjectionCapabilityIssuer,
    pub(crate) projection_verifier: Arc<ProjectionCapabilityVerifier>,
    pub(crate) operation_outbox_issuer: OperationOutboxCapabilityIssuer,
    pub(crate) operation_outbox_verifier: Arc<OperationOutboxCapabilityVerifier>,
    pub(crate) operation_outbox_worker_issuer: OperationOutboxWorkerCapabilityIssuer,
    pub(crate) operation_outbox_worker_verifier: Arc<OperationOutboxWorkerCapabilityVerifier>,
    pub(crate) system_capability_verifier: Arc<SystemCapabilityVerifier>,
    pub(crate) object_maintenance_issuer: ObjectMaintenanceIssuer,
    pub(crate) trust_transition_signer: ProofSigner,
}

pub struct QueryIssuer { /* private signer/verifier material handle */ }
pub(crate) struct AuthorizedReadIssuer { /* PermissionService-side signing authority */ }
pub(crate) struct AuthorizedReadVerifier { /* Store-side verification authority */ }

pub struct OperationProofIssuer { /* private signing authority; Store-side only */ }
pub struct OperationProofVerifier { /* verification authority; TrustGateway-side only */ }
pub(crate) struct OperationRecoveryCapabilityIssuer { /* private signing authority; recovery authorizer only */ }
pub(crate) struct ProjectionCapabilityIssuer { /* private signing authority; ProjectionWorker only */ }
pub(crate) struct ProjectionCapabilityVerifier { /* verification authority; projection/operation Stores only */ }
pub(crate) struct OperationOutboxCapabilityIssuer { /* Gateway-only exact-event issuer */ }
pub(crate) struct OperationOutboxCapabilityVerifier { /* OperationOutbox adapter only */ }
pub(crate) struct OperationOutboxWorkerCapabilityIssuer { /* ProjectionWorker lease-scope issuer */ }
pub(crate) struct OperationOutboxWorkerCapabilityVerifier { /* OperationOutbox adapter only */ }
pub(crate) struct SystemCapabilityVerifier { /* Store-side verifier for scoped system capabilities */ }

pub struct OperationReservationDescriptor {
    tenant_id: TenantId,
    operation_id: OperationId,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
    command_hash: ContentHash,
    target: TargetRef,
    expected_version: Option<AggregateVersion>,
}

pub struct OperationReplayDescriptor {
    tenant_id: TenantId,
    operation_id: OperationId,
    target: TargetRef,
    operation_revision: Revision,
    result_fingerprint: ContentHash,
    allowed_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
    pending_domain_tasks: BTreeMap<PostCommitMarkerKind, DomainPostCommitTaskFingerprint>,
}

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
pub struct DomainPostCommitTaskFingerprint {
    marker: PostCommitMarkerKind,
    schema_version: u32,
    ciphertext_hash: ContentHash,
    payload_fingerprint: ContentHash,
}

pub struct OperationRecoveryResumeDescriptor {
    tenant_id: TenantId,
    operation_id: OperationId,
    target: TargetRef,
    operation_revision: Revision,
    lease: RecoveryLeaseBinding,
    state: OperationState,
    result_fingerprint: Option<ContentHash>,
    pending_domain_tasks: BTreeMap<PostCommitMarkerKind, DomainPostCommitTaskFingerprint>,
    pending_projection_barriers_fingerprint: ContentHash,
}

pub struct OperationRecoveryResumeProof {
    descriptor_fingerprint: ContentHash,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
pub struct ProjectionSourceDescriptor {
    tenant_id: TenantId,
    source_operation_id: OperationId,
    source_target: TargetRef,
    source_stream_id: EventStreamId,
    source_sequence: EventSequence,
}

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
pub struct ProjectionDestinationDescriptor {
    tenant_id: TenantId,
    projection_id: ProjectionId,
    projection_kind: ProjectionKind,
    subject: SubjectRef,
}

pub struct RecoveryLeaseBinding {
    operation_revision: Revision,
    lease_fingerprint: ContentHash,
    lease_until: Timestamp,
}

pub struct OperationReplayProof {
    tenant_id: TenantId,
    operation_id: OperationId,
    target: TargetRef,
    operation_revision: Revision,
    result_fingerprint: ContentHash,
    allowed_post_commit_markers: BTreeSet<PostCommitMarkerKind>,
    pending_domain_tasks: BTreeMap<PostCommitMarkerKind, DomainPostCommitTaskFingerprint>,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct CreateUploadSessionPhase;
pub struct RecordUploadedPhase;

pub struct AuthorizedUploadSessionWrite<P> {
    request: RequestContext,
    proof: AuthorizationProof,
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    object_locator: ObjectLocator,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
    canonical_create_hash: ContentHash,
    identity_key_version: IdentityDerivationKeyVersion,
    expected_revision: Option<Revision>,
    expires_at: Timestamp,
    phase: PhantomData<P>,
}

pub struct UploadSessionTransitionDescriptor {
    tenant_id: TenantId,
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    object_locator: ObjectLocator,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
    canonical_create_hash: ContentHash,
    identity_key_version: IdentityDerivationKeyVersion,
    expected_revision: Option<Revision>,
}

pub struct SystemReadCapability {
    tenant_id: TenantId,
    namespace: SystemNamespace,
    subject: Option<ResourceDescriptor>,
    expires_at: Timestamp,
    nonce: ProofNonce,
    authenticator: ProofAuthenticator,
}

pub struct SystemWriteCapability {
    tenant_id: TenantId,
    namespace: SystemNamespace,
    subject: Option<ResourceDescriptor>,
    source_operation_id: Option<OperationId>,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct ProjectionWriteCapability {
    source: ProjectionSourceDescriptor,
    destination: ProjectionDestinationDescriptor,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct OperationOutboxDescriptor {
    tenant_id: TenantId,
    operation_id: OperationId,
    outbox_event_id: OutboxEventId,
    event_kind: OperationOutboxEventKind,
    source_result_event_id: Option<TrustEventId>,
    schema_version: u32,
    event_fingerprint: ContentHash,
}

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
pub enum OperationOutboxEventKind {
    LifecycleAccepted,
    LifecycleProgress,
    LifecycleFailed,
    TopicChanged,
    EntityChanged,
    ConnectionChanged,
    ConnectionDraftChanged,
    ContextChanged,
    ResourceChanged,
    ResourceBindingChanged,
    ActionExecuted,
}

/// Non-Clone exact-event authority；只能创建/幂等确认一个确定性outbox event。
pub struct OperationOutboxCapability {
    descriptor: OperationOutboxDescriptor,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct OperationOutboxWorkerDescriptor {
    tenant_id: TenantId,
    worker_id: WorkerId,
    partition: OutboxPartitionId,
}

pub struct OperationOutboxWorkerCapability {
    descriptor: OperationOutboxWorkerDescriptor,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub(crate) struct OperationRecoveryCapability {
    tenant_id: TenantId,
    operation_id: OperationId,
    operation_target: TargetRef,
    intent_event_id: TrustEventId,
    command_hash: ContentHash,
    recovery_plan_hash: ContentHash,
    step: RecoveryStepDescriptor,
    lease: RecoveryLeaseBinding,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct RuntimePublishCapability {
    tenant_id: TenantId,
    subject: SubjectRef,
    source_operation_id: Option<OperationId>,
    allowed_event_types: BTreeSet<RuntimeEventType>,
    expires_at: Timestamp,
    authenticator: ProofAuthenticator,
}

pub struct ExpiredSessionBarrierEvidence {
    tenant_id: TenantId,
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    expired_session_revision: Revision,
    locator: ObjectLocator,
    expected_checksum: ContentHash,
    barrier_fingerprint: ContentHash,
}

pub struct ObjectReferenceFenceEvidence {
    tenant_id: TenantId,
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    expired_session_revision: Revision,
    barrier_fingerprint: ContentHash,
    reference_snapshot_revision: Revision,
    retention_policy_revision: Revision,
    legal_hold_revision: Revision,
    deletion_fence_fingerprint: ContentHash,
    observed_at: Timestamp,
    valid_until: Timestamp,
    assessment_fingerprint: ContentHash,
}

pub struct OperationQuiescenceEvidence {
    tenant_id: TenantId,
    targets: BTreeSet<TargetRef>,
    non_terminal_state_set_version: u32,
    observed_at: Timestamp,
    valid_until: Timestamp,
    assessment_fingerprint: ContentHash,
}

pub struct ObjectDeletionDescriptor {
    tenant_id: TenantId,
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    expired_session_revision: Revision,
    locator: ObjectLocator,
    expected_checksum: ContentHash,
    barrier_fingerprint: ContentHash,
    reference_assessment_fingerprint: ContentHash,
    operation_assessment_fingerprint: ContentHash,
    reference_snapshot_revision: Revision,
    retention_policy_revision: Revision,
    legal_hold_revision: Revision,
    deletion_fence_fingerprint: ContentHash,
    expires_at: Timestamp,
}

pub struct AuthorizedObjectDeletion {
    descriptor: ObjectDeletionDescriptor,
    deletion_decision_fingerprint: ContentHash,
    authenticator: ProofAuthenticator,
}

pub struct ObjectMaintenanceIssuer { /* private signer handle */ }

pub struct AuthorizedObjectStaging {
    request: RequestContext,
    proof: AuthorizationProof,
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    object_locator: ObjectLocator,
    tenant_id: TenantId,
    expected_checksum: ContentHash,
    expected_size: Option<u64>,
    expires_at: Timestamp,
}

pub enum SystemNamespace {
    PermissionMetadata,
    SchemaMetadata,
    RuntimeRecovery,
    ProjectionRebuild,
    RegistryReconciliation,
    ObjectMaintenance,
    RuntimeEvents,
}

#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
pub(crate) struct OutboxPartitionId(u16);

pub struct PermissionRequest {
    actor: ActorContext,
    action: PermissionAction,
    resource: ResourceDescriptor,
    context: AccessContext,
}

pub struct PermissionDecision {
    result: DecisionResult,
    reason_codes: Vec<ReasonCode>,
    obligations: Vec<Obligation>,
    policy_revision: Revision,
}

pub struct AuthorizationProof {
    tenant_id: TenantId,
    actor_id: ActorId,
    action: PermissionAction,
    resource_fingerprint: ContentHash,
    policy_revision: Revision,
    expires_at: Timestamp,
    nonce: ProofNonce,
    authenticator: ProofAuthenticator,
}

pub enum CoarseAccessConstraint {
    PermissionScopeIn(Vec<PermissionScopeId>),
    OwnerIs(ActorId),
    TopicIn(Vec<TopicId>),
    TenantPublic,
}
```

- tenant 来自已验证的认证上下文，不接受请求 body 覆盖。
- `ResourceDescriptor` 只由 typed target/query 构造；`CanonicalResourceKey` 使用带 domain/version 的 length-prefixed canonical encoding，不能 hash `Debug`、任意 JSON 字符串或客户端提交的“资源 key”。descriptor tenant 必须与 Actor/Capability tenant 完全一致。
- proof 绑定 actor、action、resource、policy revision 和短期有效期，不能跨请求范围复用。
- deny/warn/obligation 必须有可解释 reason code；API 可对原因做脱敏。
- RoleDefinition/PermissionDefinition 来自 metadata store，不在代码中写死业务角色。
- 读取列表、图遍历和属性级输出必须支持过滤，不只检查入口一次。
- RequestContext 只证明身份已验证，不代表具体资源已授权。Permission 层在 allow proof 后构造 `AuthorizedCommandContext`；它还没有取得某个 operation 的幂等写入所有权。
- `AuthorizedOperationContext` 只能在 OperationStore reservation 成功并返回 `OperationReservationProof` 后由 TrustGateway 构造；相同幂等 key 的非拥有者得不到 proof，不能 append intent。
- `AuthorizedRead` 是 permission-only Store capability；intent 后的 `AuthorizedWrite`/`AuthorizedCommittedWrite` 属于 Trust domain，因为它们组合 permission context 与 durable Trust evidence。adapter 必须校验 capability 的 tenant/resource scope，不能把 Rust 类型名当作普通 marker。
- `AuthorizedRead` 不是“持有该 Rust 类型即可读取”。PermissionService 用 read issuer 把 tenant、精确 action、typed `ResourceDescriptor`、proof/request identity 与短 expiry 一起签入；每个 Store adapter 持有只验证的 `AuthorizedReadVerifier`，用自身 clock 和由实际 key/query 重建的 descriptor 做 exact match。tenant、target、action 或 deadline 任一不一致都拒绝，caller 不能用 access 中的 tenant 替代实际 key 的 tenant。
- `AuthorizedQuery<Q>` 的 authenticator 绑定 canonical typed query、fingerprint、tenant、clamped budget、expiry 和 PermissionEngine 生成的粗过滤约束/obligations；Store 不接受 capability 与另一个可替换 query，也不能放宽 budget。
- `SystemReadCapability` 绑定 tenant、namespace、可选 subject 和 expiry，用于加载 permission/schema/recovery 等控制面数据，不代表跨 tenant 全库 root access；系统内置定义使用明确 system tenant。
- `SystemWriteCapability` 只由 private library bootstrap/TrustGateway 的 scoped signer按 namespace+subject签发；Store只获得由同一authority拆出的 `SystemCapabilityVerifier`，并用自身clock做exact verification。`ProjectionWriteCapability` 只由 ProjectionWorker 持有的 issuer 针对已验证 committed source + 预声明 destination 签发。后台 worker 不获得无范围 root write。
- operation outbox 不使用 `SystemWriteCapability`。Gateway持有的 `OperationOutboxCapabilityIssuer` 只对一个 exact canonical event签发non-Clone capability，descriptor绑定tenant、operation、event ID、typed kind、source result event、schema version与完整event fingerprint；adapter侧verifier用自身clock重建并exact-verify。worker使用另一套tenant/worker/partition-scoped capability lease/ack/fail，永远不能enqueue；producer capability也不能lease/consume。
- `ProjectionCapabilityIssuer` 只注入 ProjectionWorker，并只接受由 committed outbox 校验得到的 source descriptor 与 projector 预先声明的 destination descriptor；`ProjectionCapabilityVerifier` 只注入 projection Store 与 OperationStore adapter。两者由 composition root 从同一 authority 以 domain-separated label 拆出，issuer 没有 verify API，verifier 没有 issue API。签发结果把 source operation/target/stream/sequence 与 destination tenant/projection ID/kind/subject 一起放入 authenticator；Store 使用自身 clock 验 expiry并 exact-verify 实际 write 的两侧 descriptor，不能信任 capability 自验证，也不能把合法来源写到任意同类 projection。
- `ProjectionSourceDescriptor`/`ProjectionDestinationDescriptor` 的 `Clone/Eq/Ord` 只比较全部 versioned canonical fields；所有嵌套 ID/ref/enum同样使用稳定字节顺序。禁止以地址、`Debug` 文本、随机 hash seed 或 BSON/JSON map字段顺序实现相等/排序。若未来字段演进，先增加 descriptor encoding version并提供显式迁移，不能静默改变已持久化 barrier 的排序语义。
- `OperationProofIssuer` 与 `OperationProofVerifier` 是 composition root 从同一私有 authority 拆出的不同能力：issuer 只注入 concrete OperationStore，verifier 只注入 TrustGateway。普通 service、HTTP、worker 和 fake Store 均不持有 issuer；因此 `pub(crate)` 本身不是安全边界。
- library-private bootstrap 从 secret provider 取得一次 `CapabilityAuthority`，以 domain-separated label 拆出各 issuer/verifier/signer并 move 到明确消费者；signing handle 不实现 Clone/Serialize/Debug。只验证handle可包在 `Arc` 分发给多个concrete Store，但不实现 Serialize/Debug、没有issue API。普通模块即使能命名 issuer 类型，也没有 official key handle，不能产生通过已装配 verifier 的 capability。
- `OperationReservationProof`/`OperationReplayProof` 的 private fields 只能由 `OperationProofIssuer` 按 canonical descriptor 签发；TrustGateway 必须用 verifier、当前时间和自己重建的 descriptor 验证，不能只相信 Store 返回了某个 Rust 类型。
- `OperationReplayProof` 额外绑定当前pending marker对应的有序 `DomainPostCommitTaskFingerprint` map；`OperationRecoveryResumeProof` 绑定同一次有效leased read的revision/state/result、lease fingerprint、pending task map与barrier fingerprint。Gateway不能从裸PendingOperation或自己持有的recovery issuer推导这两种Store-observation proof。
- `OperationRecoveryCapability` 只有 TrustGateway 的独立 recovery-authorizer facet 在重新读取有效 lease、原 intent event 并解密验证完整 recovery envelope 后，通过 `OperationRecoveryCapabilityIssuer` 逐 step 签发。每个 grant 同时绑定 operation target、plan hash、一个 `RecoveryStepDescriptor` 的 step ID/实际 target/payload fingerprint、lease revision/fingerprint/deadline；自身 expiry 不得晚于 lease。whole-plan capability 不能直接进入 Store，worker 也不能自行签发或发起新业务 mutation。
- `AuthorizedObjectStaging` 只允许写与 tenant/upload/reserved ResourceId/完整 ObjectLocator/checksum/size 全部匹配的一个 immutable object；它不能写任何 current-state Store 或创建 Resource/Binding。
- `AuthorizedUploadSessionWrite<CreateUploadSessionPhase/RecordUploadedPhase>` 与 object capability 分离，只允许对应 UploadSession runtime transition；它不能写 bytes、Resource 或 Binding。
- `ExpiredSessionBarrierEvidence` 的 versioned canonical fingerprint 覆盖 tenant、UploadId、reserved ResourceId、Expired revision、完整 locator 与 checksum。`ObjectReferenceFenceEvidence` 额外覆盖 barrier fingerprint、reference snapshot revision、retention policy revision、legal-hold revision、durable deletion-fence fingerprint、observed/valid time；`OperationQuiescenceEvidence` 覆盖 tenant、精确 `{Upload, Resource}` target set、non-terminal state-set version 与 observed/valid time。三种 evidence 的 fingerprint 算法和字段顺序是 core 常量，adapter 不得省略字段或自行换版本。
- 只有完整、未截断查询才能构造 `OperationQuiescenceEvidence`。ObjectMaintenanceIssuer 必须重新计算三份 canonical fingerprint，验证 tenant/upload/resource/revision/barrier/target set 完全相等，并令 descriptor expiry 等于 `min(reference.valid_until, operation.valid_until, now + MAX_OBJECT_DELETE_CAPABILITY_TTL)`；caller 不能传入 deadline 或最终 decision hash。
- `deletion_decision_fingerprint` 是 versioned canonical `ObjectDeletionDescriptor` 的 hash，authenticator 同时绑定该 fingerprint 与完整 descriptor。`verify_delete` 先验证 authenticator/deadline，再把实际 request 的 tenant/upload/locator/checksum 与 descriptor 比较；expired revision、assessment/fence revisions 和 fingerprints 即使不进入 S3 request，也始终受签名保护并用于审计。
- ResourceStore 的 deletion fence 是 legal-hold/reference mutation fence，不是缓存 TTL。它有效期间这些 mutation 不得提交；fence 到期后旧 evidence/capability失效，必须重新 assessment。由此 legal hold 不会在 assessment 与 object delete 之间无声越过已签发 capability。

## 接口伪代码

```rust
impl CapabilityAuthority {
    pub(crate) fn from_secret(secret: SecretBytes) -> Result<Self, PermissionError>;
    pub(crate) fn split_domain_separated(self)
        -> Result<CapabilityAuthorityHandles, PermissionError>;
}

impl ActorContext {
    pub(crate) fn from_verified_identity(identity: VerifiedIdentity) -> Self;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn actor_id(&self) -> &ActorId;
}

impl ResourceDescriptor {
    pub(crate) fn for_target(
        tenant: TenantId,
        target: &TargetRef,
        policy_scope_id: Option<PermissionScopeId>,
    ) -> Result<Self, PermissionError>;
    pub(crate) fn for_typed_query<Q: CanonicalPermissionResource>(
        tenant: TenantId,
        kind: PermissionResourceKind,
        query: &Q,
        policy_scope_id: Option<PermissionScopeId>,
    ) -> Result<Self, PermissionError>;
    pub(crate) fn canonical_fingerprint(&self) -> ContentHash;
    pub(crate) fn tenant_id(&self) -> &TenantId;
}

impl OutboxPartitionId {
    pub(crate) fn checked(value: u16, configured_partition_count: u16)
        -> Result<Self, PermissionError>;
}

impl AuthorizationProof {
    pub(crate) fn issue(decision: &PermissionDecision,
                        request: &PermissionRequest,
                        signer: &ProofSigner) -> Result<Self, PermissionError>;
    pub(crate) fn verify_for(&self, expected: &PermissionRequest,
                             now: Timestamp) -> Result<(), PermissionError>;
}

impl AuthorizedCommandContext {
    pub(crate) fn issue(request: RequestContext, proof: AuthorizationProof,
                        idempotency_scope: IdempotencyScope,
                        idempotency_key_hash: ContentHash,
                        command_hash: ContentHash,
                        target: TargetRef,
                        expected_version: Option<AggregateVersion>)
        -> Result<Self, PermissionError>;
    pub(crate) fn tenant_id(&self) -> &TenantId;
    pub(crate) fn correlation_id(&self) -> &CorrelationId;
    pub(crate) fn accepted_at(&self) -> Timestamp; // verified request received_at
}

impl AuthorizedOperationContext {
    pub(crate) fn after_reservation(command: AuthorizedCommandContext,
                        reservation: OperationReservationProof,
                        verifier: &OperationProofVerifier,
                        now: Timestamp)
        -> Result<Self, PermissionError>;
}

impl OperationProofIssuer {
    pub(crate) fn issue_reservation(&self,
                        descriptor: &OperationReservationDescriptor,
                        valid_until: Timestamp)
        -> Result<OperationReservationProof, PermissionError>;
    pub(crate) fn issue_replay(&self,
                        descriptor: &OperationReplayDescriptor,
                        valid_until: Timestamp)
        -> Result<OperationReplayProof, PermissionError>;
    pub(crate) fn issue_recovery_resume(&self,
                        descriptor: &OperationRecoveryResumeDescriptor,
                        valid_until: Timestamp)
        -> Result<OperationRecoveryResumeProof, PermissionError>;
}

impl OperationReservationDescriptor {
    pub(crate) fn from_authorized_command(
        command: &AuthorizedCommandContext,
        winner_operation_id: OperationId,
    ) -> Result<Self, PermissionError>;
}

impl OperationReplayDescriptor {
    pub(crate) fn from_durable_result(
        tenant: TenantId,
        operation: OperationId,
        target: TargetRef,
        operation_revision: Revision,
        result_fingerprint: ContentHash,
        pending_markers: BTreeSet<PostCommitMarkerKind>,
        pending_domain_tasks:
            BTreeMap<PostCommitMarkerKind, DomainPostCommitTaskFingerprint>,
    ) -> Self;
}

impl OperationRecoveryResumeDescriptor {
    pub(crate) fn from_leased_durable_snapshot(/* operation + lease + replay/task/barrier fingerprints */)
        -> Result<Self, PermissionError>;
}

impl DomainPostCommitTaskFingerprint {
    pub(crate) fn checked(marker: PostCommitMarkerKind,
                          schema_version: u32,
                          ciphertext_hash: ContentHash,
                          payload_fingerprint: ContentHash)
        -> Result<Self, PermissionError>;
    pub fn marker(&self) -> PostCommitMarkerKind;
    pub fn schema_version(&self) -> u32;
    pub fn ciphertext_hash(&self) -> &ContentHash;
    pub fn payload_fingerprint(&self) -> &ContentHash;
}

impl OperationProofVerifier {
    pub(crate) fn verify_reservation(&self,
                        proof: &OperationReservationProof,
                        expected: &OperationReservationDescriptor,
                        now: Timestamp) -> Result<(), PermissionError>;
    pub(crate) fn verify_replay(&self,
                        proof: &OperationReplayProof,
                        expected: &OperationReplayDescriptor,
                        now: Timestamp) -> Result<(), PermissionError>;
    pub(crate) fn verify_recovery_resume(&self,
                        proof: &OperationRecoveryResumeProof,
                        expected: &OperationRecoveryResumeDescriptor,
                        now: Timestamp) -> Result<(), PermissionError>;
}

impl AuthorizedReadIssuer {
    pub(crate) fn issue(&self,
                        request: RequestContext,
                        proof: AuthorizationProof,
                        action: PermissionAction,
                        resource: ResourceDescriptor,
                        obligations: Vec<Obligation>,
                        policy_valid_until: Timestamp,
                        now: Timestamp)
        -> Result<AuthorizedRead, PermissionError>;
}

impl AuthorizedReadVerifier {
    pub(crate) fn verify_exact(&self,
                        access: &AuthorizedRead,
                        expected_action: PermissionAction,
                        expected_resource: &ResourceDescriptor,
                        now: Timestamp)
        -> Result<(), PermissionError>;
}

impl AuthorizedRead {
    pub(crate) fn tenant_id(&self) -> &TenantId;
    pub(crate) fn obligations(&self) -> &[Obligation];
}

impl QueryIssuer {
    pub(crate) fn issue<Q>(&self, request: RequestContext, proof: AuthorizationProof,
                        query: Q, coarse_constraints: Vec<CoarseAccessConstraint>,
                        clamped_budget: QueryBudget,
                        obligations: Vec<Obligation>)
        -> Result<AuthorizedQuery<Q>, PermissionError>;
}

impl<Q> AuthorizedQuery<Q> {
    pub fn query(&self) -> &Q;
    pub fn constraints(&self) -> &[CoarseAccessConstraint];
    pub fn budget(&self) -> &QueryBudget;
    pub(crate) fn verify(&self, now: Timestamp) -> Result<(), PermissionError>;
}

impl AuthorizedUploadSessionWrite<CreateUploadSessionPhase> {
    pub(crate) fn issue_create(/* StageResource proof + stable identity + create hash */)
        -> Result<Self, PermissionError>;
}

impl AuthorizedUploadSessionWrite<RecordUploadedPhase> {
    pub(crate) fn issue_record_uploaded(/* same session identity + expected revision */)
        -> Result<Self, PermissionError>;
}

impl<P> AuthorizedUploadSessionWrite<P> {
    pub(crate) fn verify_transition(&self,
        actual: &UploadSessionTransitionDescriptor,
        now: Timestamp) -> Result<(), PermissionError>;
}

impl AuthorizedObjectStaging {
    pub(crate) fn issue(request: RequestContext, proof: AuthorizationProof,
                        upload_id: UploadId, reserved_resource_id: ResourceId,
                        object_locator: ObjectLocator,
                        expected_checksum: ContentHash,
                        expected_size: Option<u64>, expires_at: Timestamp)
        -> Result<Self, PermissionError>;
    pub(crate) fn verify_put(&self, tenant: &TenantId, upload: &UploadId,
                        resource: &ResourceId, locator: &ObjectLocator,
                        checksum: &ContentHash, size: Option<u64>, now: Timestamp)
        -> Result<(), PermissionError>;
}

impl AuthorizedObjectDeletion {
    pub(crate) fn verify_delete(&self, tenant: &TenantId, upload: &UploadId,
                               locator: &ObjectLocator,
                               checksum: &ContentHash,
                               now: Timestamp) -> Result<(), PermissionError>;
}

impl ExpiredSessionBarrierEvidence {
    pub(crate) fn from_durable_expired(
        tenant: TenantId,
        upload: UploadId,
        reserved_resource: ResourceId,
        expired_revision: Revision,
        locator: ObjectLocator,
        checksum: ContentHash,
    ) -> Result<Self, PermissionError>; // computes canonical barrier fingerprint
}

impl ObjectReferenceFenceEvidence {
    pub(crate) fn from_durable_fence(
        refreshed_barrier: &ExpiredSessionBarrierEvidence,
        reference_snapshot_revision: Revision,
        retention_policy_revision: Revision,
        legal_hold_revision: Revision,
        deletion_fence_fingerprint: ContentHash,
        observed_at: Timestamp,
        valid_until: Timestamp,
    ) -> Result<Self, PermissionError>; // computes canonical assessment fingerprint
}

impl OperationQuiescenceEvidence {
    pub(crate) fn from_complete_empty_snapshot(
        tenant: TenantId,
        targets: BTreeSet<TargetRef>,
        non_terminal_state_set_version: u32,
        observed_at: Timestamp,
        valid_until: Timestamp,
    ) -> Result<Self, PermissionError>; // requires exact Upload+Resource targets
}

impl ObjectMaintenanceIssuer {
    pub(crate) fn issue_deletion(&self,
                                barrier: &ExpiredSessionBarrierEvidence,
                                references: &ObjectReferenceFenceEvidence,
                                operations: &OperationQuiescenceEvidence,
                                now: Timestamp)
        -> Result<AuthorizedObjectDeletion, PermissionError>;
}

impl RuntimePublishCapability {
    pub(crate) fn verify_publish(&self, tenant: &TenantId,
                                subject: &SubjectRef,
                                event_type: RuntimeEventType,
                                source_operation_id: Option<&OperationId>,
                                now: Timestamp) -> Result<(), PermissionError>;
}

impl OperationRecoveryCapability {
    pub(crate) fn verify_step(&self, tenant: &TenantId,
                             operation: &OperationId, operation_target: &TargetRef,
                             intent: &TrustEventId, command_hash: &ContentHash,
                             plan_hash: &ContentHash,
                             step: &RecoveryStepDescriptor,
                             now: Timestamp)
        -> Result<(), PermissionError>;
}

impl RecoveryLeaseBinding {
    pub(crate) fn from_durable_lease(
        operation_revision: Revision,
        lease_fingerprint: ContentHash,
        lease_until: Timestamp,
    ) -> Self;
    pub fn operation_revision(&self) -> Revision;
    pub fn lease_fingerprint(&self) -> &ContentHash;
    pub fn lease_until(&self) -> Timestamp;
}

impl OperationRecoveryCapabilityIssuer {
    pub(crate) fn issue_verified_step(&self,
                             tenant: TenantId,
                             operation: OperationId,
                             operation_target: TargetRef,
                             intent: TrustEventId,
                             command_hash: ContentHash,
                             plan_hash: ContentHash,
                             step: RecoveryStepDescriptor,
                             lease: RecoveryLeaseBinding,
                             valid_until: Timestamp)
        -> Result<OperationRecoveryCapability, PermissionError>;
}


impl ProjectionSourceDescriptor {
    pub(crate) fn from_committed_operation(
        tenant: TenantId,
        operation: OperationId,
        target: TargetRef,
        stream: EventStreamId,
        sequence: EventSequence,
    ) -> Self;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn operation_id(&self) -> &OperationId;
    pub fn target(&self) -> &TargetRef;
    pub fn stream_id(&self) -> &EventStreamId;
    pub fn sequence(&self) -> EventSequence;
}

impl ProjectionDestinationDescriptor {
    pub(crate) fn new(
        tenant: TenantId,
        projection_id: ProjectionId,
        kind: ProjectionKind,
        subject: SubjectRef,
    ) -> Self;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn projection_id(&self) -> &ProjectionId;
    pub fn kind(&self) -> ProjectionKind;
    pub fn subject(&self) -> &SubjectRef;
}


impl ProjectionCapabilityIssuer {
    pub(crate) fn issue(&self,
                        source: &ProjectionSourceDescriptor,
                        destination: &ProjectionDestinationDescriptor,
                        valid_until: Timestamp)
        -> Result<ProjectionWriteCapability, PermissionError>;
}

impl ProjectionCapabilityVerifier {
    pub(crate) fn verify_exact(&self,
                        access: &ProjectionWriteCapability,
                        source: &ProjectionSourceDescriptor,
                        destination: &ProjectionDestinationDescriptor,
                        now: Timestamp) -> Result<(), PermissionError>;
}

impl ProjectionWriteCapability {
    pub(crate) fn source(&self) -> &ProjectionSourceDescriptor;
    pub(crate) fn destination(&self) -> &ProjectionDestinationDescriptor;
}

impl OperationOutboxDescriptor {
    pub(crate) fn checked(/* exact event fields + core canonical fingerprint */)
        -> Result<Self, PermissionError>;
}

impl OperationOutboxCapabilityIssuer {
    pub(crate) fn issue_exact(
        &self,
        descriptor: &OperationOutboxDescriptor,
        valid_until: Timestamp,
    ) -> Result<OperationOutboxCapability, PermissionError>;
}

impl OperationOutboxCapabilityVerifier {
    pub(crate) fn verify_exact(
        &self,
        capability: &OperationOutboxCapability,
        actual: &OperationOutboxDescriptor,
        now: Timestamp,
    ) -> Result<(), PermissionError>;
}

impl OperationOutboxWorkerCapabilityIssuer {
    pub(crate) fn issue_partition(
        &self,
        descriptor: OperationOutboxWorkerDescriptor,
        valid_until: Timestamp,
    ) -> Result<OperationOutboxWorkerCapability, PermissionError>;
}

impl OperationOutboxWorkerDescriptor {
    pub(crate) fn checked(tenant: TenantId,
                          worker: WorkerId,
                          partition: u16,
                          configured_partition_count: u16)
        -> Result<Self, PermissionError>;
}

impl OperationOutboxWorkerCapabilityVerifier {
    pub(crate) fn verify_exact(
        &self,
        capability: &OperationOutboxWorkerCapability,
        actual: &OperationOutboxWorkerDescriptor,
        now: Timestamp,
    ) -> Result<(), PermissionError>;
}

impl SystemCapabilityVerifier {
    pub(crate) fn verify_write_exact(
        &self,
        access: &SystemWriteCapability,
        expected_tenant: &TenantId,
        expected_namespace: &SystemNamespace,
        expected_subject: &ResourceDescriptor,
        expected_source_operation: Option<&OperationId>,
        now: Timestamp,
    ) -> Result<(), PermissionError>;
}

pub enum PermissionAction {
    ReadEntity, UpdateEntity, TraverseGraph, CreateConnection,
    ApproveConnectionDraft,
    StageResource, ReadUploadSession, CompleteResourceUpload, ReadResource, BindResource,
    ReadOperationStatus, ReadAudit, RunAction, ManageSchema,
}
```

`PermissionAction` 是稳定的内核操作类别；自定义业务 permission/role 仍由数据定义组合，不等于硬编码角色。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| PermissionRequest/Decision、Actor 只读视图 | `pub` | service 与 port 共用 |
| ResourceDescriptor / typed constructors | `pub` 类型、`pub(crate)` 构造 | proof 的逻辑资源范围；只从 typed target/query canonicalize，不接受客户端任意 key |
| proof 类型 | `pub` | 跨模块传递 |
| RequestContext | `pub`，构造 `pub(crate)` | HTTP adapter 传身份上下文，不能伪造授权 |
| AuthorizedCommandContext | `pub(crate)` | application service 交给 Gateway；不能写 Store/TrustEvent |
| OperationReservationProof | `pub(crate)`，构造受 signer/Store 约束 | 只证明某次 reservation 的短期所有权 |
| AuthorizedOperationContext | `pub(crate)` | reservation 后给 TrustOperationGateway、Trust append 和 Store wrapper |
| AuthorizedRead | `pub` 类型、`pub(crate)` 构造 | permission read port capability；外部不能伪造 |
| AuthorizedReadIssuer / Verifier | `pub(crate)` 类型、private authority 构造 | issuer 仅注入 PermissionService；verifier 仅注入 Store adapter，按实际 tenant/action/resource/expiry exact-verify |
| OperationReplayProof | `pub(crate)` | 只重放原 result 并完成列出的 pending post-commit marker |
| AuthorizedQuery | `pub` 类型、private 构造 | 查询 port 消费；只能由持有 signer-backed QueryIssuer 的 PermissionService 签发 |
| QueryIssuer | `pub(crate)` 类型、private authority 构造 | composition 只注入 PermissionService；普通 service/HTTP/adapter 不持有 |
| CapabilityAuthority / signing handles | `pub(crate)`、non-Clone、secret-backed | 只在 library-private bootstrap 短暂存在并一次性拆分，不进入 service API |
| OperationProofIssuer / Verifier | `pub(crate)` 类型、private authority 构造 | issuer 仅注入 OperationStore adapter；reservation/replay verifier 仅注入 TrustGateway，调用权限与验证权限分离 |
| SystemReadCapability | `pub(crate)` | 仅控制面 bootstrap/permission metadata |
| SystemWriteCapability / ProjectionWriteCapability | `pub(crate)` | 仅 recovery、rebuild、projector 的窄能力 |
| SystemCapabilityVerifier | `pub(crate)` 类型、private authority 构造 | 仅 Store adapter；按实际 tenant/namespace/subject/source operation/expiry exact-verify system capability |
| ProjectionCapabilityIssuer / Verifier | `pub(crate)` 类型、private authority 构造 | issuer 只注入 ProjectionWorker；verifier只注入 projection/operation Store；签名同时绑定 source operation/target/checkpoint 与 destination tenant/key/kind/subject |
| OperationOutbox capability/issuer/verifier | `pub(crate)`，capability non-Clone | exact-event producer authority只在Gateway；partition worker authority只在ProjectionWorker；两类verifier只在OperationOutbox adapter，权限不互换 |
| OperationRecoveryCapability | `pub(crate)` | 仅补齐一个已记录 intent、verified plan 中一个精确 descriptor 对应的 current-state step |
| OperationRecoveryCapabilityIssuer | `pub(crate)` 类型、private authority 构造 | 仅 TrustGateway recovery-authorizer facet 持有并逐 step 签发，worker 不持有 |
| RuntimePublishCapability | `pub(crate)` | 只发布绑定 tenant/subject/type/source operation 的公开 runtime draft |
| ExpiredSessionBarrierEvidence / ObjectReferenceFenceEvidence / OperationQuiescenceEvidence | `pub(crate)`，字段 private | 只由对应 Store 的 durable CAS/完整 snapshot 构造，供 OrphanGc 组合 |
| AuthorizedObjectDeletion | `pub(crate)` | 只删除通过 reference/operation/retention/legal-hold 对账的一个 orphan object |
| ObjectMaintenanceIssuer | `pub(crate)` 类型、private authority 构造 | 只注入 OrphanGcWorker，签发 decision-bound deletion capability |
| AuthorizedObjectStaging | `pub` 类型、`pub(crate)` 构造 | ObjectStore put SPI，客户端不可伪造 |
| AuthorizedUploadSessionWrite<P> | `pub` 类型、`pub(crate)` 构造 | 只写 phase 对应的 UploadSession runtime transition |
| ActorContext 构造、proof issue/verify | `pub(crate)` | 仅认证层/PermissionEngine 使用 |
| proof authenticator、policy内部规则 | private | 禁止伪造和泄露 |

## 依赖允许与禁止

允许依赖 `core/ids`、`core/control`、canonical hash、时间与 opaque crypto primitives。禁止依赖 Trust domain、JWT/HTTP header、Mongo query、具体 IAM SDK；domain 不验证密码/token。API 客户端不得传入 AuthorizationProof。

## 读写流程与并发

认证 adapter 生成 VerifiedIdentity，内部构造 ActorContext。Service 对每个用例构造 PermissionRequest，PermissionEngine 计算 decision/proof；proof 随后约束 Store/Registry 操作。批量读使用候选集粗过滤 + 输出字段精过滤，policy revision 变化使旧 proof 失效。

## 非目标

- 不负责登录、token 签发、密码或 SSO。
- 不在 StorageRegistry 中定义权限规则。
- 不承诺一次入口检查覆盖后续所有子资源。

## TODO

- RBAC + ABAC 的 policy schema、继承和 deny precedence。
- proof 是进程内 capability 还是可验证签名结构。
- policy 查询所需内部 privileged access 如何避免授权递归。
- graph traversal、property、resource 的细粒度过滤语义。
- permission decision cache 与撤销延迟。
