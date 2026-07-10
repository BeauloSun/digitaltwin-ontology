# Resource Service

> 对应未来文件：`backend/src/services/resource_service.rs`

## 职责

实现资源上传、绑定、列出、读取和撤销用例，协调 Entity 存在性、Permission、ObjectStore、ResourceStore 与 TrustOperationGateway，并处理 Mongo/MinIO 无分布式事务的恢复问题。

## 数据结构与不变量

```rust
use std::future::Future;

pub(crate) struct ResourceService<E, B, O, P, W, R, Q> {
    entities: Arc<E>,
    resources: Arc<B>,
    objects: Arc<O>,
    permission: Arc<P>,
    trust_gateway: Arc<W>,
    registry: Arc<R>,
    operations: Arc<Q>,
    upload_identity: Arc<dyn UploadIdentityFactory>,
}

pub(crate) trait UploadIdentityFactory: Send + Sync {
    fn derive(&self, tenant: &TenantId, actor: &ActorId,
              scope: &IdempotencyScope, key_hash: &ContentHash)
        -> UploadIdentity; // stable UploadId + ResourceId + ObjectLocator
}

// Factory 持有 versioned key ring；滚动部署 active version 必须一致。
// 既有 session 先 lookup，不用当前 key 重算；旧 key 保留到最长 create-race/retry window。

pub struct UploadIdentity {
    upload_id: UploadId,
    reserved_resource_id: ResourceId,
    object_locator: ObjectLocator,
    identity_key_version: IdentityDerivationKeyVersion,
}

pub(crate) trait ResourceApplicationService: Send + Sync {
    fn create_upload_session(&self, req: CreateUploadSessionRequest)
        -> impl Future<Output = Result<UploadSessionView, ResourceServiceError>> + Send;
    fn get_upload_session(&self, query: GetUploadSession)
        -> impl Future<Output = Result<UploadSessionView, ResourceServiceError>> + Send;
    fn upload_content(&self, req: UploadContentRequest)
        -> impl Future<Output = Result<UploadSessionView, ResourceServiceError>> + Send;
    fn complete_upload(&self, req: CompleteUploadRequest)
        -> impl Future<Output = Result<CompleteUploadOutcome, ResourceServiceError>> + Send;
    fn bind_resource(&self, req: BindResourceRequest)
        -> impl Future<Output = Result<ResourceBindingMutationOutcome, ResourceServiceError>> + Send;
    fn list_for_entity(&self, query: ListResources)
        -> impl Future<Output = Result<EntityResourcePageView, ResourceServiceError>> + Send;
    fn get_resource(&self, query: GetResource)
        -> impl Future<Output = Result<ResourceView, ResourceServiceError>> + Send;
    fn get_binding(&self, query: GetResourceBinding)
        -> impl Future<Output = Result<ResourceBindingView, ResourceServiceError>> + Send;
    fn open(&self, query: OpenResource)
        -> impl Future<Output = Result<ResourceAccess, ResourceServiceError>> + Send;
    fn revoke(&self, req: RevokeResourceRequest)
        -> impl Future<Output = Result<ResourceBindingMutationOutcome, ResourceServiceError>> + Send;
}

pub struct CreateUploadSessionRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    filename_hint: Option<String>,
    media_type: String,
    expected_size: Option<u64>,
    checksum: ContentHash,
    idempotency_key: IdempotencyKey,
}

pub struct UploadContentRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    upload_id: UploadId,
    expected_revision: Revision,
    body: ByteStream,
}

pub struct CompleteUploadRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    upload_id: UploadId,
    expected_revision: Revision,
    idempotency_key: IdempotencyKey,
}

pub struct BindResourceRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    entity_id: EntityId,
    resource_id: ResourceId,
    role: BindingRole,
    policy_id: Option<PolicyId>,
    idempotency_key: IdempotencyKey,
}

pub struct RevokeResourceRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    binding_id: ResourceBindingId,
    expected_revision: Revision,
    idempotency_key: IdempotencyKey,
}

pub struct ResourceAccess {
    summary: ResourceView,
    download: ControlledDownload,
}

pub struct ResourceView {
    resource_id: ResourceId,
    kind: ResourceKind,
    metadata: ResourceMetadata,
    redacted_field_ids: BTreeSet<ResourceMetadataFieldId>,
    revision: Revision,
    created_at: Timestamp,
}

pub struct ResourceBindingView {
    binding_id: ResourceBindingId,
    entity_id: EntityId,
    resource_id: ResourceId,
    role: BindingRole,
    state: BindingState,
    revision: Revision,
}

pub struct EntityResourceItemView {
    binding: ResourceBindingView,
    resource: ResourceView,
}

pub struct EntityResourcePageView {
    items: Vec<EntityResourceItemView>,
    next_cursor: Option<Cursor>,
}

impl ResourceView {
    pub(crate) fn from_snapshot_with_obligations(
        snapshot: ResourceSnapshot,
        obligations: &ResourceReadObligations,
    ) -> Result<Self, ResourceServiceError>;
    pub(crate) fn into_wire_parts(self)
        -> (ResourceId, ResourceKind, ResourceMetadata,
            BTreeSet<ResourceMetadataFieldId>, Revision, Timestamp);
}

impl ResourceBindingView {
    pub(crate) fn from_snapshot(snapshot: ResourceBindingSnapshot) -> Self;
    pub(crate) fn into_wire_parts(self)
        -> (ResourceBindingId, EntityId, ResourceId,
            BindingRole, BindingState, Revision);
}

impl EntityResourceItemView {
    pub(crate) fn into_parts(self) -> (ResourceBindingView, ResourceView);
}

impl EntityResourcePageView {
    pub(crate) fn into_parts(self) -> (Vec<EntityResourceItemView>, Option<Cursor>);
}

/// Resource formal mutation 的统一 public use-case outcome。
/// durable business failure 由外层 `Result::Err(ResourceServiceError)` 承载。
pub enum ResourceMutationOutcome<R> {
    Completed(OperationReceipt<R>),
    InProgress(OperationStatusView),
}

/// `*MutationResult` 只代表已经 committed 的 receipt；`*MutationOutcome`
/// 才是 handler 必须穷举的完整返回类型。
pub type ResourceMutationResult = OperationReceipt<ResourceView>;
pub type ResourceBindingMutationResult = OperationReceipt<ResourceBindingView>;
pub type CompleteUploadOutcome = ResourceMutationOutcome<ResourceView>;
pub type ResourceBindingMutationOutcome = ResourceMutationOutcome<ResourceBindingView>;

/// 唯一允许对应 UploadSessionCompleted domain marker 的 sealed payload。
pub(crate) struct UploadSessionCompletedPayload {
    completed_snapshot: UploadSessionSnapshot,
    expected_completing_revision: Revision,
}

impl UploadSessionCompletedPayload {
    pub(crate) fn checked(
        commit: &ResourceCompletionCommit,
        completed_snapshot: UploadSessionSnapshot,
    ) -> Result<Self, ResourceServiceError>;
    pub(crate) fn completed_snapshot(&self) -> &UploadSessionSnapshot;
    pub(crate) fn expected_completing_revision(&self) -> Revision;
}

impl domain_post_commit_sealed::Sealed for UploadSessionCompletedPayload {}
impl DomainPostCommitPayload for UploadSessionCompletedPayload {
    fn marker() -> PostCommitMarkerKind {
        PostCommitMarkerKind::UploadSessionCompleted
    }
    fn encode_canonical(&self) -> Result<CanonicalBytes, TrustGatewayError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, TrustGatewayError>;
}
```

- tenant/actor/entity/object/binding 必须一致。
- bytes 只有 checksum/size 校验完成后才成为 VerifiedObject。
- API 结果不暴露 bucket、credential、内部 namespace；短期 URL 受 policy/expiry 约束。
- 正式 Resource/Binding mutation 必须消费 RecordedIntent/AuthorizedWrite，并在 committed result 后返回 TrustReceipt；只有未形成 committed Resource 的过期 staging object 才是 orphan candidate，已形成 Resource 即使尚无 Binding 也绝不能清理。
- formal mutation 的 committed receipt 只出现在 `ResourceMutationOutcome::Completed`；`InProgress` 必须来自 durable operation status。`TrustExecutionOutcome::Failed` 通过 stable code穷举映射为外层 `ResourceServiceError`，不能被当成 Gateway transport error。
- upload completion recovery envelope 恰好包含一个 `resource.upload.complete.v1 -> ResourceCompletionRecovery` step；descriptor target 是该 Upload，fingerprint 覆盖 operation/upload/expected session revision/completing session/Resource snapshot。缺少、重复或额外 step 均 fail closed。
- download/list 需要 Entity + Resource policy 双重授权。

## 接口伪代码

```rust
impl<E, B, O, P, W, R, Q> ResourceService<E, B, O, P, W, R, Q>
where E: EntityStore, B: ResourceStore, O: ObjectStore,
      P: PermissionEngine, W: TrustOperationGateway, R: StorageRegistryAccess,
      Q: OperationApplicationService {
    pub(crate) fn new(
        entities: Arc<E>,
        resources: Arc<B>,
        objects: Arc<O>,
        permission: Arc<P>,
        trust_gateway: Arc<W>,
        registry: Arc<R>,
        operations: Arc<Q>,
        upload_identity: Arc<dyn UploadIdentityFactory>,
    ) -> Self;

    pub(crate) async fn create_upload_session(&self, req: CreateUploadSessionRequest)
        -> Result<UploadSessionView, ResourceServiceError>;
    pub(crate) async fn get_upload_session(&self, query: GetUploadSession)
        -> Result<UploadSessionView, ResourceServiceError>;
    pub(crate) async fn upload_content(&self, req: UploadContentRequest)
        -> Result<UploadSessionView, ResourceServiceError>;
    pub(crate) async fn complete_upload(&self, req: CompleteUploadRequest)
        -> Result<CompleteUploadOutcome, ResourceServiceError>;
    pub(crate) async fn bind_resource(&self, req: BindResourceRequest)
        -> Result<ResourceBindingMutationOutcome, ResourceServiceError>;
    pub(crate) async fn list_for_entity(&self, query: ListResources)
        -> Result<EntityResourcePageView, ResourceServiceError>;
    pub(crate) async fn get_resource(&self, query: GetResource)
        -> Result<ResourceView, ResourceServiceError>;
    pub(crate) async fn get_binding(&self, query: GetResourceBinding)
        -> Result<ResourceBindingView, ResourceServiceError>;
    pub(crate) async fn open(&self, query: OpenResource)
        -> Result<ResourceAccess, ResourceServiceError>;
    pub(crate) async fn revoke(&self, req: RevokeResourceRequest)
        -> Result<ResourceBindingMutationOutcome, ResourceServiceError>;
}

impl<E, B, O, P, W, R, Q> ResourceApplicationService
    for ResourceService<E, B, O, P, W, R, Q>
where
    E: EntityStore + Send + Sync,
    B: ResourceStore + Send + Sync,
    O: ObjectStore + Send + Sync,
    P: PermissionEngine + Send + Sync,
    W: TrustOperationGateway + Send + Sync,
    R: StorageRegistryAccess + Send + Sync,
    Q: OperationApplicationService + Send + Sync,
{
    fn create_upload_session(&self, req: CreateUploadSessionRequest)
        -> impl Future<Output = Result<UploadSessionView, ResourceServiceError>> + Send
        { ResourceService::create_upload_session(self, req) }
    fn get_upload_session(&self, query: GetUploadSession)
        -> impl Future<Output = Result<UploadSessionView, ResourceServiceError>> + Send
        { ResourceService::get_upload_session(self, query) }
    fn upload_content(&self, req: UploadContentRequest)
        -> impl Future<Output = Result<UploadSessionView, ResourceServiceError>> + Send
        { ResourceService::upload_content(self, req) }
    fn complete_upload(&self, req: CompleteUploadRequest)
        -> impl Future<Output = Result<CompleteUploadOutcome, ResourceServiceError>> + Send
        { ResourceService::complete_upload(self, req) }
    fn bind_resource(&self, req: BindResourceRequest)
        -> impl Future<Output = Result<ResourceBindingMutationOutcome, ResourceServiceError>> + Send
        { ResourceService::bind_resource(self, req) }
    fn list_for_entity(&self, query: ListResources)
        -> impl Future<Output = Result<EntityResourcePageView, ResourceServiceError>> + Send
        { ResourceService::list_for_entity(self, query) }
    fn get_resource(&self, query: GetResource)
        -> impl Future<Output = Result<ResourceView, ResourceServiceError>> + Send
        { ResourceService::get_resource(self, query) }
    fn get_binding(&self, query: GetResourceBinding)
        -> impl Future<Output = Result<ResourceBindingView, ResourceServiceError>> + Send
        { ResourceService::get_binding(self, query) }
    fn open(&self, query: OpenResource)
        -> impl Future<Output = Result<ResourceAccess, ResourceServiceError>> + Send
        { ResourceService::open(self, query) }
    fn revoke(&self, req: RevokeResourceRequest)
        -> impl Future<Output = Result<ResourceBindingMutationOutcome, ResourceServiceError>> + Send
        { ResourceService::revoke(self, req) }
}
```

facade 使用 Rust 1.75+ RPITIT 并显式返回 `Future + Send`，使所有 handler future 可由 Tokio multi-thread runtime 调度；它有意不支持 `dyn ResourceApplicationService`，Router 用静态泛型分发。具体 service 与构造器均为 crate 内部，公开 command/view 不携带任何 `pub(crate)` generic bound。

formal mutation 查询长操作时的依赖错误固定映射如下；原始 Store/Permission 错误不能穿透：

```rust
impl ResourceServiceError {
    fn from_operation_status(error: OperationServiceError) -> Self {
        match error {
            OperationServiceError::NotFound => Self::OperationStatusNotVisible,
            OperationServiceError::TemporarilyUnavailable => Self::DependencyUnavailable,
            OperationServiceError::IntegrityViolation => Self::IntegrityViolation,
        }
    }
}
```

HTTP 分别映射 404、503、500。complete/bind/revoke 共用 exhaustive mapper：只有 `TrustExecutionOutcome::Completed(receipt)` 可产生 `ResourceMutationOutcome::Completed(receipt)`；`InProgress(progress)` 必须用 `progress.into_parts()` 取得 durable `status + committed`，验证 `committed`（若存在）的 operation/target/result identity 与 status/command 一致，再用 `status.operation_id()` 构造 checked `GetOperationStatusRequest`，经统一 status facade产生 `ResourceMutationOutcome::InProgress`；`Failed(failure)` 使用 Gateway 的 durable stable error code/retryable映射为 `ResourceServiceError`。即使 Resource result 已 durable，只要 UploadSession domain marker/outbox 未收敛，complete也不能提前返回 Completed。禁止从 reservation、UploadSession/Binding时间戳或 raw source拼装 status。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| request/result/error | `pub` | HTTP/MCP adapter 用例边界 |
| concrete `ResourceService<...>`、构造器与 facade | `pub(crate)` | bootstrap/router 静态组合；不把 crate-private operation facade 泄漏为公开 generic bound |
| ResourceView/ResourceBindingView/EntityResourcePageView 只读 accessor | `pub(crate)` | crate 内 wire mapper 读取；字段仍由 checked mapper 构造 |
| VerifiedObject/ObjectLocator | `pub(crate)` | object/binding 内部协作；无物理 key |
| bucket/client/credential | adapter private | 不泄露基础设施 |
| orphan reconciliation helper | `pub(crate)`/运维 | 不暴露普通 API |

## 依赖允许与禁止

允许依赖 Resource/Entity只读模型、Entity/Resource/Object ports、Permission、TrustOperationGateway、只读`OperationApplicationService`和Registry。禁止依赖raw TrustEventStore/OperationStore、MinIO SDK、Mongo/BSON、HTTP multipart；service接收抽象stream，不解析transport。

## 读写流程与并发

formal Resource mutation 仅指 complete upload、bind resource、revoke binding；三者共享固定入口：认证后只对 request 中精确 Upload/Entity/Resource/Binding target ID与action做目标级授权，并执行不访问 Store 的 syntax/size/ID/enum/set-order canonicalization，随后立即调用 `TrustOperationGateway::execute`。在 `execute` 前禁止读取 UploadSession、Entity、Resource、Binding、policy/object metadata，禁止检查 If-Match、引用存在性、active/scan state、binding uniqueness或治理规则。若细粒度授权依赖当前 owner/policy，Acquired closure在读取快照后必须再次校验。

Gateway 只有对 `ReservationResult::Acquired` append intent并执行 `apply_after_intent` closure；所有 mutable reads、If-Match、active/uniqueness/governance判断、recovery plan固化与 CAS 都在 closure 内。`ExistingInProgress`、`ExistingPostCommit`、`ExistingCompleted`、`ExistingFailed` 不执行 closure，分别由 Gateway验证后返回status、补齐post-commit、重放receipt或重放durable failure。expected revision必须进入canonical command hash；因此响应丢失后以同key、同command、同旧ETag重试会先命中winner，不会因为session/binding已经前进而在reserve前误报412。closure内的precondition/not-found/conflict/governance拒绝使用 `MutationApplyError::Rejected` 写入稳定failed result；要基于新状态重试必须使用新的idempotency key/command。

create session：authorize StageResource → canonicalize input → 先按 actor/idempotency scope+key hash 查询 durable session；存在则比较 canonical_create_hash并返回其 identity/ETag。不存在才用当前 versioned HMAC key 派生 candidate UploadId/ResourceId/ObjectLocator，持久化 identity key version并 create。并发 create 的 unique idempotency winner 为准；loser 若 input hash相同读取 winner并重新签后续 capability，不要求 candidate IDs相同。Completed session 至少保留到 Resource 删除且 idempotency retention 到期；不能 purge 后丢失 replay identity。create session 与 upload content 是 formal Resource 建立前的 staging lifecycle，不经过 TrustGateway formal-operation reservation；它们仍使用各自 Store idempotency/CAS，不得被 bind/complete 的规则误当作可绕过 formal gateway 的写入口。

upload content：以普通 read capability 读取并验证 session owner/tenant/expiry，然后先按持久状态分支。Created + revision match 时分别签发 exact-locator `AuthorizedObjectStaging` 与 `AuthorizedUploadSessionWrite<RecordUploadedPhase>` → `ObjectStore::put` 流式写入并校验 checksum/size → 将 VerifiedObject 映射为 ObjectRef → ResourceStore CAS 记录 Uploaded。若已 Uploaded 且 locator/checksum/size 相同，重复 PUT 返回当前 session；若 Completing/Completed，拒绝覆盖并返回当前状态；不同内容冲突。MVP 固定由 Rust API 代理字节流，物理 key/S3 multipart 是 adapter 私有。

complete upload：外层只对 UploadId 的 complete action授权，并把 expected session revision、UploadId与idempotency scope纳入canonical command；不得预读session。Acquired closure内才读取UploadSession/Object verification state，执行If-Match、owner/expiry/Uploaded/scan/governance检查。新owner随后构造`ResourceCompletionRecovery`，将其作为唯一step插入versioned`RecoveryPlanEnvelope`，由protector内部计算step fingerprint/outer plan hash并加密；在首个current-state side effect前CAS持久化plan。seal后用同一recovery payload + outer hash构造`ResourceCompletionCommit`，先调用`begin_upload_completion` CAS session Completing、再按commit中同一Resource snapshot insert Resource，并返回声明唯一`UploadSessionCompletedPayload`的`AppliedMutation`。Gateway append/commit result 后用 HRTB post-commit callback 对`DomainPostCommitTask`执行`decode::<UploadSessionCompletedPayload>()`，再调用`mark_upload_completed(task.access(), snapshot, expected_completing_revision)`；normal、verified replay 与 recovery 使用同一 payload constructor/callback，领域写成功但 marker ack 前 crash 可安全重放。随后Gateway durable enqueue outbox并ack基础marker，无required projection时operation进入Completed。恢复worker只能调用`decode_step<ResourceCompletionRecovery>`并把sealed wrapper交给Store，不能传裸capability/plan。Existing*分支不重新读取session或重跑If-Match；旧ETag同key retry不会误报冲突。

bind resource：外层只对 EntityId/ResourceId 的 `BindResource` action授权，并canonicalize role/policy ID；不得先读Entity/Resource。Acquired closure内才并行读取active Entity、committed Resource与optional policy，复核tenant/visibility/scan/governance，构造独立ResourceBinding并由Graph-independent binding slot/Store unique index原子仲裁后insert CAS，返回无domain marker的`AppliedMutation`与outbox。complete 与 bind 是两个明确operation；绑定失败不否定已完成Resource，也不立即删除object。Gateway outcome返回`ResourceBindingMutationOutcome`。

revoke binding：外层只对BindingId的revoke action授权，并把expected binding revision纳入canonical command；不得预读Binding。Acquired closure内才读取Binding及授权所需的Entity/Resource policy快照，执行If-Match、active-state/tenant/governance复核，在领域对象上产生保留immutable identity的Revoked transition并CAS。revoke不删除Resource或Object，也不触发orphan判定；Gateway outcome返回`ResourceBindingMutationOutcome`。

读取：list_for_entity 先授权/分页取得 active visible Binding page，把该页 snapshots 转为有界 `EntityResourceBindingCandidate`，一次调用 `authorize_entity_resource_batch`。PermissionEngine 返回 allowed BindingId 对应的字段 obligations 及只含其 distinct ResourceId 的 exact `AuthorizedQuery<ResourceBatchQuery>`；全部拒绝时 query 为 None 并跳过 Store，否则 Store 只执行一次 `$in` 批量读取。service 按原 Binding page 顺序遍历 allowed bindings，用同一 Resource snapshot + 该 Binding 的 obligation 构造 `ResourceView`，并组合 `EntityResourceItemView { binding, resource }`。permission-denied candidate 被跳过；已经 allowed 的 candidate 若 batch map 缺少 Resource 才是完整性错误。`EntityResourcePageView.next_cursor` 原样复制 Binding page cursor，不按过滤后的 items 重算，因此不会重复或跳过 source page。整个流程只有一次 Binding query、一次 permission batch 和最多一次 Resource query，禁止逐项 authorize/get。get_binding 授权 Binding + Entity 后返回 metadata；get_resource 对普通用户先签发 `AuthorizedQuery<ResourceBindingQuery{resource_id}>` 并确认至少一个 active visible Binding（或显式 resource-audit permission），再返回过滤后的 Resource metadata。content/open 必须包含 ResourceBindingId，授权该 active Binding/Entity 后读取 Resource，再授权 exact ObjectLocator。不能只凭 ResourceId 下载。revoke 同样输入 BindingId。

`ResourceBindingView::from_snapshot` 只映射 OpenAPI 允许的 binding ID/entity ID/resource ID/role/state/revision，明确丢弃 policy/source operation/actor。`ResourceView::from_snapshot_with_obligations` 永不映射 locator/source operation/actor；它按 `ResourceMetadataVisibility` 过滤 metadata，并把实际移除的稳定 field IDs 与 obligation 的 `redacted_field_ids` 合并。`EntityResourcePageView -> EntityResourcePageDto` 逐项映射为 `{ binding, resource }`，并把 opaque cursor 原样编码为 `next_cursor`。

## 非目标

- 不做文档解析、全文索引、缩略图或 AI ingestion。
- 不提供匿名永久 URL。
- 不因 revoke binding 立即删除共享 object。

## TODO

- presigned upload 仅作为未来 adapter/API 扩展；MVP 已选择后端 streaming proxy。
- orphan journal/GC 和跨 store 对账。
- 病毒扫描完成前 binding 状态。
- object retention、引用计数、legal hold。
- ExternalUrl SSRF、重定向和 domain allowlist。
