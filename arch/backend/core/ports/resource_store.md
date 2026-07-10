# Resource Store Port

> 对应未来文件：`backend/src/ports/resource_store.rs`
> 状态：架构草案。

## 职责

持久化 UploadSession 运行态、Resource metadata current state 与独立 ResourceBinding current state；不保存 object bytes。

## 数据结构与不变量

```rust
pub struct ResourceSnapshot { /* Resource 可重建状态 */ }
pub struct ResourceBindingSnapshot { /* Binding 可重建状态 */ }
pub struct UploadSessionSnapshot { /* staging session；含 ObjectRef，不含物理 object key */ }
pub struct FailedUploadSessionSnapshot(UploadSessionSnapshot);
pub struct ExpiredUploadSessionSnapshot(UploadSessionSnapshot);
pub struct ExpiredSessionBarrier {
    session: ExpiredUploadSessionSnapshot,
    evidence: ExpiredSessionBarrierEvidence,
    active_deletion_fence: Option<ActiveObjectDeletionFence>,
}
pub struct ActiveObjectDeletionFence {
    fingerprint: ContentHash,
    valid_until: Timestamp,
}
pub struct ResourceCompletionRecovery {
    operation_id: OperationId,
    upload_id: UploadId,
    expected_session_revision: Revision,
    completing_session: UploadSessionSnapshot,
    resource: ResourceSnapshot,
}
pub struct ResourceCompletionCommit {
    recovery: ResourceCompletionRecovery,
    recovery_plan_hash: ContentHash,
}
pub struct ResourceCompletionResult {
    session: UploadSessionSnapshot,
    resource: ResourceSnapshot,
    idempotent_replay: bool,
}

pub struct ResourceBindingQuery {
    tenant_id: TenantId,
    entity_id: Option<EntityId>,
    resource_id: Option<ResourceId>,
    state: Option<BindingState>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct ResourceBatchQuery {
    tenant_id: TenantId,
    resource_ids: BTreeSet<ResourceId>,
    limit: PageLimit,
}

pub struct ExpiredUploadSessionQuery {
    tenant_id: TenantId,
    expires_before: Timestamp,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct UploadSessionIdentityQuery {
    tenant_id: TenantId,
    actor_id: ActorId,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
}

pub enum ObjectReferenceAssessment {
    Clear {
        refreshed_barrier: ExpiredSessionBarrier,
        evidence: ObjectReferenceFenceEvidence,
    },
    Blocked { reasons: BTreeSet<DeletionBlockReason> },
    ManualReview,
}

impl ExpiredSessionBarrier {
    pub(crate) fn evidence(&self) -> &ExpiredSessionBarrierEvidence;
    pub(crate) fn session(&self) -> &ExpiredUploadSessionSnapshot;
    pub(crate) fn revision(&self) -> Revision;
    pub(crate) fn active_deletion_fence(&self) -> Option<&ActiveObjectDeletionFence>;
}

impl ResourceBatchQuery {
    pub(crate) fn exact(
        tenant: TenantId,
        resource_ids: BTreeSet<ResourceId>,
        clamped_limit: PageLimit,
    ) -> Result<Self, ResourceStoreError>;
    pub fn resource_ids(&self) -> &BTreeSet<ResourceId>;
}

impl recovery_step_sealed::Sealed for ResourceCompletionRecovery {}

impl ResourceCompletionRecovery {
    pub(crate) fn new(operation_id: OperationId, upload_id: UploadId,
                      expected_session_revision: Revision,
                      completing_session: UploadSessionSnapshot,
                      resource: ResourceSnapshot)
        -> Result<Self, ResourceStoreError>;
    pub fn operation_id(&self) -> &OperationId;
    pub fn upload_id(&self) -> &UploadId;
    pub fn expected_session_revision(&self) -> Revision;
    pub fn completing_session(&self) -> &UploadSessionSnapshot;
    pub fn resource(&self) -> &ResourceSnapshot;
}

impl ResourceCompletionCommit {
    pub(crate) fn after_plan_sealed(recovery: ResourceCompletionRecovery,
                                    recovery_plan_hash: ContentHash)
        -> Result<Self, ResourceStoreError>;
    pub fn recovery(&self) -> &ResourceCompletionRecovery;
    pub fn recovery_plan_hash(&self) -> &ContentHash;
}

impl RecoveryStepPayload for ResourceCompletionRecovery {
    fn step_id() -> RecoveryStepId; // "resource.upload.complete.v1"
    fn target(&self) -> TargetRef;  // Upload(upload_id)
    fn encode_canonical(&self) -> Result<CanonicalBytes, RecoveryStepError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, RecoveryStepError>;
}
```

- ResourceId 与 ResourceBindingId 不混用。
- UploadId、ResourceId 与 ResourceBindingId 不混用；session 预留的 ResourceId 在 complete 重试中保持稳定。
- insert 不覆盖；replace/revoke 使用各自 revision CAS。
- ObjectRef 是内部不透明值，不转换为公共 URL。
- Store 不验证 object 存在、Entity 存在或业务权限。
- `FailedUploadSessionSnapshot` 只能由 Created.fail 产生；`ExpiredUploadSessionSnapshot` 只能由 Created/Uploaded/Failed.expire 产生。maintenance expiry query 固定只扫描这些 allowed-from states；Completing 必须 recovery，Completed 永不按 session expiry清理或 purge。
- `ExpiredSessionBarrier` 只能由成功的 state/revision CAS、reference-fence CAS 或后续 system-read refresh 返回；其 evidence 绑定 tenant、upload、reserved Resource、locator、checksum、当前 Expired revision 和 barrier fingerprint，optional active fence 绑定 fingerprint/deadline。caller 不能从旧 scan snapshot 自行构造 barrier。
- `ObjectReferenceAssessment::Clear` 必须先在同一 UploadSession/fence record 以 barrier revision CAS 安装短期 deletion fence，再返回包含新 session revision 的 `refreshed_barrier`。orphan retention/legal-hold revision 与 fence 共址并以同一 CAS 仲裁；新的 Resource writer由 Expired state gate阻断，Binding 又只能引用 committed Resource。若未来 hold/reference 迁移到独立 Store，必须提供等价 durable fence evidence，不能用一次跨 collection read 冒充原子 fence。
- `ResourceBatchQuery::exact` 要求非空 ID set、`resource_ids.len() <= clamped_limit` 且不超过 AuthorizedQuery budget；query fingerprint覆盖完整排序后的 ID set。Store 不接受额外 ID，也不把 clamped/truncated response伪装成完整结果。
- `ResourceCompletionRecovery` canonical bytes 不含 outer plan hash；其中 `completing_session` 只是 `state=Completing + ObjectRef + operation_id` 的逻辑目标快照，禁止携带任何 recovery hash/envelope字段。protector seal 后才由 `ResourceCompletionCommit::after_plan_sealed` 组合 outer hash；normal path由adapter把该hash写入独立operational marker，recovery path从sealed wrapper取得同一hash，避免plan hash自引用。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait ResourceStore: Send + Sync {
    async fn find_upload_session_by_idempotency(&self, access: &AuthorizedRead,
                             query: UploadSessionIdentityQuery)
        -> Result<Option<UploadSessionSnapshot>, ResourceStoreError>;
    async fn create_upload_session(&self,
                             access: &AuthorizedUploadSessionWrite<CreateUploadSessionPhase>,
                             snapshot: UploadSessionSnapshot)
        -> Result<UploadSessionSnapshot, ResourceStoreError>;
    async fn get_upload_session(&self, access: &AuthorizedRead,
                             key: &TenantKey<UploadId>)
        -> Result<Option<UploadSessionSnapshot>, ResourceStoreError>;
    async fn record_uploaded(&self,
                             access: &AuthorizedUploadSessionWrite<RecordUploadedPhase>,
                             snapshot: UploadSessionSnapshot,
                             expected: Revision)
        -> Result<(), ResourceStoreError>;
    async fn mark_upload_failed(&self,
                             access: &AuthorizedUploadSessionWrite<RecordUploadedPhase>,
                             snapshot: FailedUploadSessionSnapshot,
                             expected: Revision)
        -> Result<(), ResourceStoreError>;
    async fn begin_upload_completion(&self, access: &AuthorizedWrite,
                             commit: &ResourceCompletionCommit)
        -> Result<(), ResourceStoreError>;
    async fn mark_upload_completed(&self, access: &AuthorizedCommittedWrite,
                             snapshot: UploadSessionSnapshot,
                             expected: Revision)
        -> Result<(), ResourceStoreError>;
    async fn recover_upload_completion(&self,
                             step: &AuthorizedRecoveryStep<ResourceCompletionRecovery>)
        -> Result<ResourceCompletionResult, ResourceStoreError>;
    async fn list_expired_upload_sessions(&self, access: &SystemReadCapability,
                             query: ExpiredUploadSessionQuery)
        -> Result<Page<UploadSessionSnapshot>, ResourceStoreError>;
    async fn mark_upload_expired(&self, access: &SystemWriteCapability,
                             snapshot: ExpiredUploadSessionSnapshot,
                             expected: Revision)
        -> Result<ExpiredSessionBarrier, ResourceStoreError>;
    async fn refresh_expired_session_barrier(&self,
                             access: &SystemReadCapability,
                             barrier: &ExpiredSessionBarrier,
                             now: Timestamp)
        -> Result<ExpiredSessionBarrier, ResourceStoreError>;
    async fn purge_upload_session(&self, access: &SystemWriteCapability,
                             key: &TenantKey<UploadId>, expected: Revision)
        -> Result<(), ResourceStoreError>;
    async fn assess_and_fence_orphan_references(&self,
                             access: &SystemWriteCapability,
                             barrier: &ExpiredSessionBarrier,
                             now: Timestamp)
        -> Result<ObjectReferenceAssessment, ResourceStoreError>;

    async fn get_resource(&self, access: &AuthorizedRead,
                          key: &TenantKey<ResourceId>)
        -> Result<Option<ResourceSnapshot>, ResourceStoreError>;
    async fn get_resources(&self, access: &AuthorizedQuery<ResourceBatchQuery>)
        -> Result<BTreeMap<ResourceId, ResourceSnapshot>, ResourceStoreError>;
    async fn insert_resource(&self, access: &AuthorizedWrite,
                             snapshot: ResourceSnapshot)
        -> Result<(), ResourceStoreError>;

    async fn get_binding(&self, access: &AuthorizedRead,
                         key: &TenantKey<ResourceBindingId>)
        -> Result<Option<ResourceBindingSnapshot>, ResourceStoreError>;
    async fn insert_binding(&self, access: &AuthorizedWrite,
                            snapshot: ResourceBindingSnapshot)
        -> Result<(), ResourceStoreError>;
    async fn replace_binding(&self, access: &AuthorizedWrite,
                             snapshot: ResourceBindingSnapshot,
                             expected: Revision) -> Result<(), ResourceStoreError>;
    async fn list_bindings(&self,
                           access: &AuthorizedQuery<ResourceBindingQuery>)
        -> Result<Page<ResourceBindingSnapshot>, ResourceStoreError>;
}
```

## 可见性

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait/query/snapshots/error | `pub` | adapter 与 ResourceService |
| ResourceCompletionRecovery | `pub` opaque typed payload、checked constructor `pub(crate)` | 只用于 `resource.upload.complete.v1` sealed recovery step |
| ResourceCompletionCommit | `pub` opaque normal-write wrapper、constructor `pub(crate)` | seal 后绑定 outer plan hash；不能进入 canonical step payload |
| snapshot unchecked constructor | `pub(crate)` | domain/persistence mapper |
| ObjectLocator | `pub(crate)` | 内部 object operation；无物理 key |
| Mongo documents | adapter private | 不泄露物理结构 |

## 依赖允许与禁止

允许依赖 Resource domain snapshot、core IDs/ObjectLocator、permission/recovery capability、`ExpiredSessionBarrierEvidence`/`ObjectReferenceFenceEvidence`、分页与 canonical hash 类型。禁止依赖 ObjectStore/S3 SDK、Mongo/BSON、EntityStore、HTTP DTO 或 TrustGateway concrete implementation；跨端校验由 ResourceService/OrphanGc 编排。

## 读写与并发

UploadSession pre-intent transition 使用 phase-specific `AuthorizedUploadSessionWrite<P>`，object bytes 使用单独 `AuthorizedObjectStaging`；任一 capability 都不能借此写 Resource/Binding。begin completion 消费 RecordedIntent 后的 AuthorizedWrite，post-commit marker 消费 `AuthorizedCommittedWrite`；recovery 只能消费绑定 operation/plan/`resource.upload.complete.v1` payload/lease 的 `AuthorizedRecoveryStep<ResourceCompletionRecovery>`，不存在裸 capability overload。create 以 `(tenant, actor, idempotency scope, key hash)` 仲裁：同 key/同 canonical create hash 返回原 session，不同 input 冲突。TrustGateway 记录 intent并签发 AuthorizedWrite 后，ResourceService 构造带 source operation ID 的 Resource/Binding snapshots。相同 operation/ID/content 重试幂等，不同 checksum/target 冲突。列表只接受 AuthorizedQuery；adapter做粗过滤，service做最终 Resource/field policy过滤。

normal `begin_upload_completion` 同时验证 AuthorizedWrite 与 `ResourceCompletionCommit` 的 operation/Upload/expected revision/outer plan hash，再安装 Completing marker；它不能接收一个与已 durable plan 不同的 snapshot 或 caller-supplied standalone hash。

`recover_upload_completion` 首先用 adapter 自身 clock 调 `step.verify_for(now)`，再读取 `step.payload()`；第一项 current-state 动作固定为 session gate：若当前是 Uploaded 且 revision 等于 payload.expected_session_revision，先 CAS 为与 payload operation/object 完全一致的 Completing；若已经是相同 operation 的 Completing 可幂等继续；若已经是匹配的 Completed 可重放。Created、Failed、Expired、不同 operation 的 Completing 或任意 revision/identity 不匹配都必须在插入 Resource 之前返回 terminal conflict/manual review。adapter 不得先 insert Resource 再检查 session；这条顺序是 Expired barrier 的正确性条件，不是实现优化。

`refresh_expired_session_barrier` 只接受 `SystemNamespace::ObjectMaintenance`、同 tenant/upload subject 的短期 capability，并重新读取 state、revision、reserved Resource、locator、checksum 与 active deletion fence；任何变化、fence 过期或 capability 过期都 fail closed。`assess_and_fence_orphan_references` 因为会 CAS 安装 fence，必须使用同 subject 的 SystemWriteCapability，不能伪装成 read。reference assessment 的 canonical evidence 和 fence 规则见 permission contract；adapter 不得自行选择更晚 deadline。

create capability 的安全绑定是 actor/scope/key hash + canonical create hash；candidate identity 仅用于 unique insert。并发 loser 在确认 capability 的 idempotency/create binding 后读取并返回 winner snapshot，即使滚动部署 candidate derivation version不同也不写 loser identity；后续 capability按 winner snapshot重签。

Resource + Binding 是两个 records 和两个 canonical operations；bind 开始前 Resource 必须已 committed，因此不要求跨两者 transaction。Resource complete 内部的 Resource + UploadSession 多记录步骤依靠 recovery plan 补齐。revoke 只改变 Binding，不物理删除 Resource/object。Entity resource list 先分页读取 visible bindings，再由一次 binding-aware PermissionEngine batch 决定 allowed candidates/field obligations并签发只含 allowed distinct ResourceId、受 budget 限制的 `AuthorizedQuery<ResourceBatchQuery>`。Store 返回 map 必须是 exact query ID 集合的可见子集；service 跳过 permission 已拒绝的 binding，但 allowed binding 对应 Resource 缺失时 fail closed。禁止前端、service 或 PermissionEngine 逐项 N+1。

## 非目标

- 不保存 bytes。
- 不把 UploadSession 当作正式 Resource 或公开下载授权。
- 不生成 TrustEvent。
- 不执行引用计数清理或 presigned URL。

## TODO

1. UploadSession retention/GC 的具体时间、batch 和 legal-hold 参数（端口已闭合）。
2. Resource 本身 revision 更新用例（metadata/scan state）。
3. Active binding count 的 projection/GC 查询。
4. Formal Resource purge/legal-hold 管理 API 仍是后续；本端口只评估 Resource/reference/retention/legal-hold，operation quiescence 由 OrphanGc 通过 OperationStore 独立核对。
