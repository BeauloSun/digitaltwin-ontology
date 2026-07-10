# S3ObjectStore 设计

> 对应未来文件：`backend/src/adapters/s3_object_store.rs`
>
> 状态：架构草案，待 review。第一批部署使用 MinIO，但实现和 core port 使用 S3-compatible / ObjectStore 语义。

## 1. 职责

`S3ObjectStore` 实现 core 定义的数据库无关 `ObjectStore` port，负责：

- 流式写入和读取文件/大对象。
- 支持 range read、head metadata 和受控删除。
- 校验 byte length 与 checksum。
- 使用不可变 object key 和 stable operation/object ID 提供幂等上传。
- 管理 multipart upload 的创建、完成和失败清理。
- 将 S3/MinIO SDK 错误映射为通用 ObjectStore error。
- 使用 TenantId 构造和校验每个非全局 object key。

MinIO 只是 endpoint、credential 和 bucket 的一种部署配置；core 不得出现 `MinioObjectStore`、MinIO URL 或 S3 SDK 类型。

## 2. 内部配置

建议 adapter 配置：

```text
object_store_id
endpoint
region
bucket
credential_secret_ref
path_style_access
connect_timeout
operation_timeout
multipart_threshold
multipart_part_size
server_side_encryption?
```

配置和日志不得包含明文 secret。bucket 是 adapter 内部 namespace，不作为前端或领域 URI。

## 3. Object key 规则

所有 tenant 对象 key 必须包含 TenantId，建议：

```text
tenants/{tenant_id}/resources/{resource_id}/objects/{object_id}
```

MVP `key_policy_version=1` 固定使用上述格式，不追加 locator 中不存在的 content hash。未来 key policy 若需要其他材料，必须先扩展稳定 locator 或增加 adapter-private durable mapping并提升 policy version。

规则：

- `tenant_id`、`resource_id`、`object_id` 必须经过严格编码，禁止 `..`、路径分隔符注入和未规范化输入。
- object key 一旦提交不可改变，也不覆盖不同内容。
- 原始文件名、display name、media type 属于 Mongo Resource metadata；ResourceBinding 只保存 Entity 与 Resource 的受治理关联，不复制这组资源自身字段。
- core 持有稳定 `ObjectLocator(ObjectStoreId, ResourceId, ObjectId, key_policy_version)`；adapter 按 locator 中的版本选择 key policy 并映射物理 key。新版本不能改变旧 locator 的解析。
- 每次 get/head/delete 都显式带 TenantId，并验证解析出的 key tenant 一致。

## 4. 接口映射

最终方法服从 core ObjectStore port，预期能力：

```text
put(AuthorizedObjectStaging, PutObjectRequest, byte_stream)
get(AuthorizedRead, TenantObjectLocator, optional_range)
head(AuthorizedRead, TenantObjectLocator)
head_for_maintenance(SystemReadCapability, TenantObjectLocator)
inspect_staging(SystemReadCapability, upload_id, TenantObjectLocator)
abort_staging(SystemWriteCapability, upload_id, TenantObjectLocator)
delete(AuthorizedWrite, DeleteObjectRequest)
delete_orphan(AuthorizedObjectDeletion, OrphanDeleteRequest)
```

`PutObjectRequest` 服从 core port，包含 tenant、locator、expected length/checksum 和 media type。adapter 必须验证 staging capability 与 request 的 tenant/upload/reserved ResourceId/完整 locator/checksum/size 全匹配；调用方不能传物理 key。put 返回数据库无关 `VerifiedObject`，其他读取返回 core metadata/download，不能返回 SDK response、bucket URL 或永久公开 URL。

预签名访问若进入后续版本，应由受权限控制的 resource access service 请求短期 read grant；它不是 core 的基础存储语义。

## 5. 物理对象 metadata

对象 metadata 可保存：

```text
tenant_id
object_store_id
resource_id
object_id
key_policy_version
checksum_algorithm
checksum
content_length
media_type
created_at
```

metadata 只用于完整性与运维，不是 ResourceBinding 的 source of truth。不要把 actor token、策略全文或业务敏感内容放入 S3 metadata/header。

## 6. 可见性

- `S3ObjectStore` 与构造器：`pub(crate)`，由 library-private bootstrap 注入 resource service；binary main 不可见。
- S3 client、bucket、physical key、multipart upload ID：私有。
- core 和 API 不出现 MinIO/S3 SDK 类型；bucket/physical key/multipart upload ID 始终 adapter private。
- 前端/MCP 不直接持有 adapter；所有访问先经过后端权限边界。

## 7. 依赖

允许依赖：

- core ObjectStore port、TenantId、ResourceId、ObjectId、ObjectMetadata。
- S3-compatible Rust SDK。
- async byte stream / bytes。
- checksum、tracing、metrics 和 secret-backed config。

禁止依赖：

- MongoResourceBindingStore 的具体类型。
- HTTP upload DTO。
- MinIO 专有管理 API，除非只存在于可选部署 bootstrap。
- core Topic/Graph semantics。

## 8. 错误、并发与幂等

- 同 tenant/ObjectLocator、相同 checksum 的重复 put 返回幂等成功。
- 同 locator、不同 checksum 返回 Conflict，禁止覆盖。
- put 超时且结果未知时先执行 head/checksum 确认，再决定重试。
- multipart retry 复用明确 upload state；失败或过期 upload 由受控 cleanup 中止。
- get/head 不存在映射为 NotFound；checksum 不符映射为 IntegrityViolation。
- delete 使用 `DeleteObjectRequest.expected_checksum` 防止错误删除；正常模型中对象不可变，替换应创建新 ObjectLocator。
- `delete_orphan` 只接受 `AuthorizedObjectDeletion`。adapter 在解析 physical key 或调用 S3 delete 之前执行 `verify_delete(request.key().tenant_id(), request.upload_id(), request.key().locator(), request.expected_checksum(), now)`；authenticator、descriptor deadline 或任一 request binding 不匹配都拒绝。验证通过后仍先 head 并比较 checksum；NotFound 作为幂等已完成，checksum 不同进入 IntegrityViolation/manual review，不能删除。
- 不假设 ObjectStore 与 MongoDB 可共同 commit。

## 9. MongoDB + S3 一致性

推荐资源写入流程：

```text
upload immutable object
  -> verify checksum
  -> CAS UploadSession = Uploaded
  -> TrustGateway append intent
  -> ResourceStore 幂等写 Resource current state
  -> append committed/failed result + outbox
  -> CAS UploadSession = Completed
  -> optional later ResourceBinding operation
```

对象上传成功但未形成 committed Resource 时，由 orphan reconciliation 在 UploadSession 过期、安全保留期、reference/legal-hold fence 和 operation quiescence 全部满足后，使用 descriptor-bound `AuthorizedObjectDeletion` 清理；普通 `SystemWriteCapability` 永远不能调用 S3 delete。已形成 Resource 但尚未绑定不等于 orphan。Mongo Resource/Binding 指向不存在对象时报告 dangling resource，并优先修复/重放，不能静默返回空文件。

解绑不等于立即删除对象。物理删除必须确认没有其他 binding/reference，并产生独立可信操作。

## 10. 非目标

- 不保存 ResourceBinding metadata source of truth。
- 不执行 OCR、预览生成、病毒扫描、压缩或内容抽取。
- 不按用户原始文件名覆盖对象。
- 不通过 list bucket 实现业务资源查询。
- 不默认生成永久公开 URL。
- 不要求 bucket-per-tenant；tenant isolation 由 key、adapter filter、权限和部署策略共同完成。
- 不把 MinIO 生命周期规则写进 core。

## 11. TODO / 待 review

- 选定 S3-compatible Rust SDK，并验证 MinIO 的 conditional put/checksum/multipart 行为。
- 确认是否启用 bucket versioning；core 正确性不能依赖它。
- 定义 server-side encryption、KMS 和企业 on-prem 配置。
- 定义 orphan object 的保留期、扫描清单和删除审批。
- 定义大文件分片大小、并发度、backpressure 和上传限制。
- 定义短期访问 grant/预签名 URL 的权限、有效期和审计方式。
- 评估 content-addressed dedup；启用前必须解决跨 tenant 信息泄漏与引用计数。
- 定义 bucket/bootstrap 由部署工具负责还是 adapter health 流程只验证存在；建议部署创建、应用验证。
