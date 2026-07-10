# Mongo Resource Store

> 对应未来文件：`backend/src/adapters/mongo_resource_store.rs`
> 状态：架构草案；实现 ResourceStore，明确分离 Resource 与 ResourceBinding。

## 职责

- 在 `resources` 保存 Resource metadata/locator current state。
- 在 `resource_bindings` 保存 Entity 与 Resource 的关联 current state。
- 在 `upload_sessions` 保存可过期 staging workflow state；不把它当作 Resource。
- 提供 Resource/Binding 的单条 CAS 与 AuthorizedQuery 分页。
- 不保存 object bytes，不生成下载 URL。

## `resources` document

```text
tenant_id
resource_id
kind
locator_kind
object_ref?              # ObjectLocator(store/resource/object/key_policy_version)+checksum/size/media；无 bucket/key
external_url?            # validated canonical form
external_record_ref?
metadata
source_operation_id
revision
created_at / created_by
updated_at
document_schema_version
```

## `upload_sessions` document

```text
tenant_id
upload_id
reserved_resource_id
object_locator               # store/resource/object/key_policy_version；无 bucket/key
filename_hint?
media_type
expected_size?
expected_checksum
idempotency_scope
idempotency_key_hash
canonical_create_hash
identity_key_version
state
state_payload?               # Uploaded ObjectRef / Completing {operation_id, outer_plan_hash} / Completed receipt ref / allowlisted Failed code
created_by
expires_at
orphan_retention_policy_revision
orphan_legal_hold_revision
orphan_legal_hold_state
orphan_deletion_fence?       # fingerprint + reference/retention/legal-hold revisions + valid_until
revision
created_at / updated_at
document_schema_version
```

## `resource_bindings` document

```text
tenant_id
binding_id
entity_id
resource_id
role
policy_id?
state
source_operation_id
revision
created_at / created_by
updated_at
document_schema_version
```

## 索引

```text
resources:
  UNIQUE(tenant_id, resource_id)
  UNIQUE(tenant_id, object_ref.locator.object_store_id, object_ref.locator.object_id)
  (tenant_id, kind, created_at, resource_id)

resource_bindings:
  UNIQUE(tenant_id, binding_id)
  (tenant_id, entity_id, state, created_at, binding_id)
  (tenant_id, resource_id, state, binding_id)

upload_sessions:
  UNIQUE(tenant_id, upload_id)
  UNIQUE(tenant_id, reserved_resource_id)
  UNIQUE(tenant_id, object_locator.object_store_id, object_locator.object_id)
  UNIQUE(tenant_id, created_by, idempotency_scope, idempotency_key_hash)
  (tenant_id, state, expires_at, upload_id)
```

是否禁止同一 Entity 重复绑定同一 Resource/role 由领域规则决定后再增加唯一索引。

## 接口映射

实现 ResourceStore 蓝图的 idempotency lookup、phase-specific session API、`begin_upload_completion(&ResourceCompletionCommit)`、`recover_upload_completion(&AuthorizedRecoveryStep<ResourceCompletionRecovery>)`、typed Expired barrier/refresh、`assess_and_fence_orphan_references`、有界 `ResourceBatchQuery`，以及 Resource/Binding CRUD/query。batch 使用 tenant + `$in` exact ID 白名单并强制 clamped limit，返回 typed map而不是 Mongo cursor。assessment 使用 subject-scoped SystemWriteCapability，在本 adapter 的 tenant snapshot 中对账 Resource、active/pending Binding、retention/legal-hold metadata；Clear 以前一 barrier revision CAS 安装 `orphan_deletion_fence`、增加 session revision，并返回 refreshed barrier + canonical `ObjectReferenceFenceEvidence`。它不读取 `trust_operations`；operation quiescence 由 OrphanGc 单独调用 OperationStore，任一依赖不可用则 ManualReview。AuthorizedObjectStaging 从不被本 adapter 接受。

## 并发与幂等

- Resource 与 Binding insert 各自使用唯一 key + source operation ID 判断幂等。
- Binding replace/revoke 使用 revision CAS。
- UploadSession insert 以 upload ID、reserved ResourceId、ObjectLocator 和 actor-scoped idempotency hash 唯一；同 key 冲突后比较持久化的 `canonical_create_hash`，state/revision CAS，过期不自动 TTL 删除，complete 重试保持同一 identity。
- `mark_upload_expired` 的 find-and-update filter 固定为 allowed source state + expected revision，并返回更新后的 Expired document；adapter 从该 durable winner 构造 `ExpiredSessionBarrier`。`refresh_expired_session_barrier` 重新匹配 tenant/upload/Expired state/revision/reserved Resource/locator/checksum/fence fingerprint/deadline，不能以 caller snapshot充当 read。
- 三 collection 不要求 transaction；complete 的 encrypted recovery envelope 足以重建 Resource + session marker。normal path 从 `ResourceCompletionCommit` 取得 checked payload + outer hash；recovery 入口先以 adapter clock 调 `step.verify_for(now)`，验证 operation/Upload target、outer plan hash、`resource.upload.complete.v1` fingerprint 和 lease，再读取同形 typed payload。两条路径都必须先把 Uploaded/expected revision CAS 为匹配 operation/outer hash 的 Completing，或确认已是同 operation+hash Completing，之后才能 insert Resource。Expired、Created、Failed、不同 operation/hash 或 revision mismatch 在任何 Resource insert 前终止；adapter 禁止先 upsert Resource 再验证 session，也不提供裸 capability overload。
- orphan staging 的 retention/legal-hold revision/state 与 deletion fence 保存在同一 UploadSession document，相关管理写入使用同一 revision CAS 并要求无 active fence。Resource 创建只能经过该 session 的 Uploaded->Completing gate，Binding 又只能引用已 committed Resource，因此 Expired barrier 已阻断新的合法 reference writer；不假装用一次跨 collection 读取提供全局 transaction。若未来把 hold 放到独立 Store，该 Store 必须提供等价的 durable fence evidence，不能复用当前 Clear 类型。assessment fingerprint 按 core versioned descriptor生成，deadline 不超过服务端上限。
- Resource 存在但 Binding 不存在不等于 orphan object；只有 Expired session barrier、OperationStore quiescence 与 retention/references 两份 assessment 都通过后才能清理。
- Binding 指向不存在 Resource 是完整性错误并触发 reconciliation。

## 可见性与依赖

- `MongoResourceStore`/构造器 `pub(crate)`；documents/codecs/filters private。
- 依赖 ResourceStore port、MongoContext、schema constants、Mongo driver。
- 禁止依赖 ObjectStore concrete、HTTP DTO 或 Permission implementation。

## 非目标

- 不读取/删除 S3 object。
- 不做 OCR、scan、index。
- 不把 bucket/key 返回 core。

## TODO

1. UploadSession expiry/retention 与 orphan reconciliation 的批处理参数（接口已定义）。
2. Resource metadata 更新/scan quarantine 的 revision 规则。
3. Active binding count/reference projection 和 GC 对账。
4. External URL 敏感字段加密与查询限制。
