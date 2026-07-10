# Object Store Port

> 对应未来文件：`backend/src/ports/object_store.rs`

## 职责

提供 S3-compatible 但供应商无关的大对象流式读写能力。MinIO 是 MVP adapter，不得出现在核心接口命名中。

## 数据结构与不变量

```rust
pub struct PutObjectRequest {
    tenant_id: TenantId,
    locator: ObjectLocator,
    media_type: String,
    expected_size: Option<u64>,
    expected_checksum: ContentHash,
}

pub struct TenantObjectLocator {
    tenant_id: TenantId,
    locator: ObjectLocator,
}

pub struct VerifiedObject {
    locator: ObjectLocator,
    size: u64,
    checksum: ContentHash,
    media_type: String,
}

pub struct DeleteObjectRequest {
    key: TenantObjectLocator,
    expected_checksum: ContentHash,
}

pub struct OrphanDeleteRequest {
    upload_id: UploadId,
    key: TenantObjectLocator,
    expected_checksum: ContentHash,
}

pub struct StagingObjectStatus {
    upload_id: UploadId,
    locator: ObjectLocator,
    state: StagingObjectState,
    observed_size: Option<u64>,
    observed_checksum: Option<ContentHash>,
}

pub struct ObjectMetadata {
    locator: ObjectLocator,
    size: u64,
    checksum: ContentHash,
    media_type: String,
    etag: Option<String>,
}

pub type ByteStream = /* runtime-neutral bounded async stream */;

impl OrphanDeleteRequest {
    pub fn upload_id(&self) -> &UploadId;
    pub fn key(&self) -> &TenantObjectLocator;
    pub fn expected_checksum(&self) -> &ContentHash;
}

impl TenantObjectLocator {
    pub fn tenant_id(&self) -> &TenantId;
    pub fn locator(&self) -> &ObjectLocator;
}
```

- core 只传 `ObjectLocator`；adapter 按 tenant + versioned key policy 推导物理 key，且不可由原始文件名直接拼接。
- `AuthorizedObjectStaging` 必须与 request 的 upload ID、reserved ResourceId、完整 locator、checksum/size 完全匹配，不能用于另一个 ObjectId 或 store。
- put 流式处理并校验 size/checksum；失败对象不可成为 VerifiedObject。
- 默认写 immutable key；覆盖必须使用新 key/version。
- range/head/get/delete 均需授权上下文。
- stream 必须施加大小、时间和背压限制。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait ObjectStore: Send + Sync {
    async fn put(&self, access: &AuthorizedObjectStaging,
                 request: PutObjectRequest, body: ByteStream)
        -> Result<VerifiedObject, ObjectStoreError>;
    async fn get(&self, access: &AuthorizedRead,
                 key: &TenantObjectLocator, range: Option<ByteRange>)
        -> Result<ObjectDownload, ObjectStoreError>;
    async fn head(&self, access: &AuthorizedRead, key: &TenantObjectLocator)
        -> Result<Option<ObjectMetadata>, ObjectStoreError>;
    async fn head_for_maintenance(&self, access: &SystemReadCapability,
                 key: &TenantObjectLocator)
        -> Result<Option<ObjectMetadata>, ObjectStoreError>;
    async fn inspect_staging(&self, access: &SystemReadCapability,
                 upload_id: &UploadId, key: &TenantObjectLocator)
        -> Result<StagingObjectStatus, ObjectStoreError>;
    async fn abort_staging(&self, access: &SystemWriteCapability,
                 upload_id: &UploadId, key: &TenantObjectLocator)
        -> Result<(), ObjectStoreError>;
    async fn delete(&self, access: &AuthorizedWrite,
                    request: DeleteObjectRequest)
        -> Result<(), ObjectStoreError>;
    async fn delete_orphan(&self, access: &AuthorizedObjectDeletion,
                           request: OrphanDeleteRequest)
        -> Result<(), ObjectStoreError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait/request/metadata/error | `pub` | MinIO/S3 adapter 实现 |
| ObjectLocator / logical key policy version | `pub`/`pub(crate)` | core 协作；物理 key 仍为 adapter private |
| bucket、endpoint、credential | adapter private | 不泄漏部署信息 |
| raw S3 client/request | adapter private | 核心供应商无关 |

## 依赖允许与禁止

允许依赖 IDs、权限 wrapper、异步 stream 抽象。禁止依赖 MinIO 名称、AWS SDK 类型、HTTP multipart、Mongo；domain 不解析 presigned URL。

## 读写流程与并发

上传按 chunk 背压并增量 hash，完成后返回与 request locator 完全相同的 VerifiedObject。取消/超时必须终止或 abort multipart upload。相同 immutable locator 的幂等重试仅在 checksum 相同才可成功；并发不同内容写同 locator 必须冲突。下载遵守 range/速率/并发限制。maintenance head/inspect/abort 接受 tenant/subject scoped `SystemReadCapability`/`SystemWriteCapability`；`delete_orphan` 不接受 SystemWrite，必须在任何 SDK delete 前调用 `AuthorizedObjectDeletion::verify_delete`，核对 authenticator、deadline、tenant/upload/完整 locator/checksum 与实际 request。

## 非目标

- 不保存 ResourceBinding metadata。
- 不定义 bucket bootstrap、replication、versioning 运维策略。
- 不提供匿名公共 bucket 访问。

## TODO

- 选择 runtime-neutral stream 具体类型。
- multipart threshold、最大对象大小和 checksum algorithm。
- MVP 上传采用 Rust API streaming proxy；presigned upload/download 仅为未来显式 contract 扩展。
- abort multipart 和 orphan cleanup 可观测性。
- orphan GC 使用绑定完整 `ObjectDeletionDescriptor`（tenant/upload/reserved Resource/Expired revision、barrier/reference/operation/fence fingerprints、policy/hold revisions、locator/checksum/deadline）的 `AuthorizedObjectDeletion`，不能持有无范围删除权限。
- 对象加密与正式 Resource 删除/retention 管理接口后续设计；orphan delete 的 retention/legal-hold/reference fence 与 operation quiescence 已由 ResourceStore + OperationStore evidence + AuthorizedObjectDeletion 前置闭合。
