# Resource / ResourceBinding 领域模型

> 对应未来文件：`backend/src/domain/resource.rs`
> 状态：架构草案；明确区分资源本身与 Entity 绑定关系。

## 职责

- `Resource` 表达文件、URL、对象或外部记录的稳定 metadata/locator。
- `ResourceBinding` 表达某个 Entity 与 Resource 的受治理关联。
- `UploadSession` 表达完成 Resource 之前的、有期限的 staging 状态。
- 文件正文由 ObjectStore 管理，不进入这两个聚合。

## 数据结构与不变量

```rust
pub struct Resource {
    tenant_id: TenantId,
    id: ResourceId,
    kind: ResourceKind,
    locator: ResourceLocator,
    metadata: ResourceMetadata,
    source_operation_id: OperationId,
    created_at: Timestamp,
    created_by: ActorId,
    revision: Revision,
}

pub struct ResourceMetadata {
    fields: BTreeMap<ResourceMetadataFieldId, CanonicalJsonValue>,
}

pub struct ResourceMetadataFieldId(String);

pub enum ResourceMetadataVisibility {
    All,
    AllowList(BTreeSet<ResourceMetadataFieldId>),
    None,
}

impl ResourceMetadataFieldId {
    pub fn as_str(&self) -> &str;
}

impl ResourceMetadata {
    pub(crate) fn retain_fields(
        &self,
        visibility: &ResourceMetadataVisibility,
    ) -> (ResourceMetadata, BTreeSet<ResourceMetadataFieldId>);
    pub(crate) fn into_canonical_json(self) -> CanonicalJsonValue;
}

pub struct ResourceBinding {
    tenant_id: TenantId,
    id: ResourceBindingId,
    entity_id: EntityId,
    resource_id: ResourceId,
    role: BindingRole,
    policy_id: Option<PolicyId>,
    state: BindingState,
    source_operation_id: OperationId,
    created_at: Timestamp,
    created_by: ActorId,
    revision: Revision,
}

pub struct UploadSession<S> {
    tenant_id: TenantId,
    id: UploadId,
    reserved_resource_id: ResourceId,
    object_locator: ObjectLocator,
    filename_hint: Option<String>,
    media_type: String,
    expected_size: Option<u64>,
    expected_checksum: ContentHash,
    idempotency_scope: IdempotencyScope,
    idempotency_key_hash: ContentHash,
    canonical_create_hash: ContentHash,
    identity_key_version: IdentityDerivationKeyVersion,
    state: S,
    created_by: ActorId,
    expires_at: Timestamp,
    revision: Revision,
}

pub struct Created;
pub struct Uploaded { object: ObjectRef }
pub struct Completing { object: ObjectRef, operation_id: OperationId }
pub struct Completed { resource_id: ResourceId, receipt_event_id: TrustEventId }
pub struct Failed { code: UploadFailureCode }
pub struct Expired;

pub struct UploadExpiryDecision {
    observed_at: Timestamp,
    reason: UploadExpiryReason,
}

pub enum UploadStateSnapshot {
    Created,
    Uploaded { object: ObjectRef },
    Completing { object: ObjectRef, operation_id: OperationId },
    Completed { resource_id: ResourceId, receipt_event_id: TrustEventId },
    Failed { code: UploadFailureCode },
    Expired,
}

pub enum UploadStateKind { Created, Uploaded, Completing, Completed, Failed, Expired }

pub enum ResourceLocator {
    Object(ObjectRef),
    ExternalUrl(ValidatedUrl),
    ExternalRecord { system_id: ExternalSystemId, opaque_id: String },
}

pub struct ObjectRef {
    locator: ObjectLocator,
    checksum: ContentHash,
    size_bytes: u64,
    media_type: String,
}
```

- Resource 和 Binding 是两个稳定 ID、两个生命周期；一个 Resource 可以绑定多个 Entity。
- Resource/Binding/Entity/ObjectRef 必须在同一 tenant。
- ObjectRef 不包含 bucket、credential 或公开 URL；原始文件名只在 metadata。
- `ResourceMetadataFieldId` 是经过长度/字符集校验的稳定 wire field ID；`ResourceMetadata` 使用 canonical JSON values，但禁止包含 ObjectLocator、credential、policy document 或 actor token。字段级 permission obligation 只按该 ID allow/redact，不接受任意 JSONPath/query expression。
- ObjectRef 的 versioned `ObjectLocator` 保存 object store ID、reserved ResourceId、ObjectId 和 key-policy version；adapter 可稳定定位旧对象，但物理 bucket/key 仍不进入 core/API。
- canonical MVP 中 Resource complete 与 Binding create 是两个 operation、两个稳定 ID/生命周期；Binding 只能引用已经 committed 的 Resource。
- Binding revoke 不删除 Resource 或 object；物理清理必须先确认没有 active binding/hold。
- source operation、actor 和审计时间来自 RecordedIntent/可信上下文，客户端不能声明。
- UploadSession 不是已完成 Resource，也不能被绑定或显示；它只接受与 tenant/upload/checksum/size/actor 绑定的 staging capability，过期后不能 complete。
- 只有 ObjectStore 返回已校验的 `VerifiedObject` 并映射为相同 locator 的 ObjectRef 后，`UploadSession<Created>` 才能变成 `UploadSession<Uploaded>`；RecordedIntent 产生 `Completing`，TrustReceipt 产生 `Completed`。
- runtime 使用泛型 typestate；持久化使用 `UploadStateSnapshot`。rehydrate 后必须通过 checked `try_into_created/uploaded/completing` 收窄，不能在普通 enum 上调用任意 transition。

## 接口伪代码

```rust
impl Resource {
    pub(crate) fn create(cmd: CreateResource,
                         object: &ObjectRef,
                         intent: &RecordedIntent) -> Result<Self, ResourceError>;
}

impl UploadSession<Created> {
    pub(crate) fn create(cmd: CreateUploadSession,
                         access: &AuthorizedUploadSessionWrite<CreateUploadSessionPhase>)
        -> Result<Self, ResourceError>;
    pub(crate) fn record_uploaded(self, object: ObjectRef,
                         access: &AuthorizedUploadSessionWrite<RecordUploadedPhase>)
        -> Result<UploadSession<Uploaded>, ResourceError>;
    pub(crate) fn fail(self, code: UploadFailureCode,
                         access: &AuthorizedUploadSessionWrite<RecordUploadedPhase>)
        -> Result<UploadSession<Failed>, ResourceError>;
    pub(crate) fn expire(self, decision: &UploadExpiryDecision)
        -> Result<UploadSession<Expired>, ResourceError>;
}

impl UploadSession<Uploaded> {
    pub(crate) fn expire(self, decision: &UploadExpiryDecision)
        -> Result<UploadSession<Expired>, ResourceError>;
}

impl UploadSession<Failed> {
    pub(crate) fn expire(self, decision: &UploadExpiryDecision)
        -> Result<UploadSession<Expired>, ResourceError>;
}

impl UploadSession<Uploaded> {
    pub(crate) fn begin_completion(self, intent: &RecordedIntent)
        -> Result<UploadSession<Completing>, ResourceError>;
}

impl UploadSession<Completing> {
    pub(crate) fn mark_completed(self,
                         resource: &Resource,
                         committed: &AuthorizedCommittedWrite)
        -> Result<UploadSession<Completed>, ResourceError>;
}

impl ResourceBinding {
    pub(crate) fn bind(cmd: BindResource,
                       resource: &Resource,
                       entity: &Entity,
                       intent: &RecordedIntent) -> Result<Self, ResourceError>;
    pub(crate) fn revoke(self, expected: Revision,
                         intent: &RecordedIntent) -> Result<ResourceBindingChanged, ResourceError>;
}
```

## 可见性

| 内容 | 可见性 | 原因 |
|---|---|---|
| Resource/Binding summary/metadata | `pub` | Store、query、Display 使用 |
| UploadSession 的受控 view | `pub` | HTTP 上传流程使用；不含 object key |
| Create/Bind command | `pub` | ResourceService 输入；不含可信字段 |
| ObjectRef/ObjectLocator | `pub(crate)` | ResourceService 与 ObjectStore 协作；无物理 key |
| create/bind/revoke mutation | `pub(crate)` | 只在 TrustGateway intent 后调用 |
| fields/provenance setters | private | 防止伪造 |

## 依赖

允许依赖 core IDs/storage、RecordedIntent/TrustReceipt、受限 permission capability、Entity 只读引用和 canonical metadata。禁止依赖 S3/MinIO SDK、Mongo BSON、HTTP multipart 或 presigned URL。

## 读写流程

上传：创建可过期 UploadSession → 通过后端流式代理写 immutable object并校验 → CAS 记录 Uploaded → TrustGateway intent/recovery plan → 将 session 标记 Completing并 Create Resource → append committed result/outbox → 消费 `AuthorizedCommittedWrite` 将 session CAS 为 Completed。最后一步失败不撤销已 committed Resource，由 recovery 补齐。绑定是随后独立 Trust operation。

读取：先授权 Binding/Entity，再读取 Resource metadata；需要正文时再次授权 object read，由 ObjectStore 流式返回或生成受控短期 grant。

## 非目标

- 不做 OCR、全文索引、病毒扫描实现。
- 不把 Resource 列表嵌入 Entity。
- 不让前端遍历 bucket。

## TODO

1. Complete Resource 与随后独立 Binding operation 的 recovery marker 细节。
2. BindingRole/metadata schema 与同一 Resource 的共享策略。
3. Virus scan/quarantine 状态属于 Resource 还是独立 processing projection。
4. ExternalUrl SSRF/allowlist。
5. Retention、legal hold、引用计数和物理清理。
