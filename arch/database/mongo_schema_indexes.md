# Mongo Schema 与 Index 设计

> 对应未来文件：`backend/src/adapters/mongo_schema_indexes.rs`
>
> 状态：架构草案，待 review。本文件是 MongoDB 物理 collection、基础 validator 和普通 index 的权威定义；各 store 文档中的索引仅为摘要。

## 1. 职责

未来的 `mongo_schema_indexes.rs` 负责：

- 集中声明 collection 名，避免字符串散落在 adapter 中。
- 为每个 collection 声明稳定、带名字的 index specification。
- 幂等创建缺失的 collection 和 index。
- 安装最低限度的 Mongo `$jsonSchema` validator，防止明显损坏的 document 写入。
- 检测实际 index/validator 与应用期望之间的 schema drift。
- 向 migration runner 提供 bootstrap/verify 能力。

Mongo validator 只是物理完整性防线，不替代 Topic Schema、Governance 或 Permission。

## 2. 全局物理约定

### 2.1 Tenant key

除明确标记为 global 的基础设施 document 外，每个 document 必须包含 `tenant_id`，每个逻辑唯一键和查询 index 必须以 `tenant_id` 为首字段。

即使 `EntityId`、`TopicId` 等由系统生成成全局唯一值，adapter 也必须使用：

```text
tenant_id + logical_id
```

进行读取、更新和删除。这是 tenant isolation 的不可省略防御层。

### 2.2 命名与版本

- collection 和物理字段统一使用 `snake_case`。
- API JSON 是否使用 camelCase 与数据库无关，由 API DTO 映射。
- 每个业务 document 包含 `document_schema_version`。
- 领域 `schema_version`、aggregate `version/revision` 与 `document_schema_version` 是三个不同概念。
- `_id` 是 adapter 内部物理 ID；领域唯一性由带 TenantId 的 named unique index 表达。
- ID 与枚举以稳定字符串保存，不使用 Mongo ObjectId 进入 core。

### 2.3 基线能力

Schema/index 设计只依赖：

- 单 document 原子写。
- 普通 unique/compound index。
- 基础 CRUD 和排序分页。

不得要求 transaction、change stream、Atlas Search、vector index 或专用图能力。

## 3. Collection 清单

### MVP metadata

```text
topics
property_definitions          # 非 MVP：未来可选只读 projection/index
connection_types
```

### 后续 metadata 候选

```text
action_definitions
view_definitions
schema_profiles
governance_profiles
workflow_definitions
calculation_definitions
policies
```

### MVP runtime

```text
entities
storage_registry_entries
connections
connection_drafts
context_scopes
context_memberships
upload_sessions
resources
resource_bindings
trust_events
trust_operations
operation_outbox
```

### MVP read model

```text
display_projections
search_documents
```

### Global infrastructure

```text
schema_migrations
migration_lock
```

`schema_migrations` 和 `migration_lock` 是 deployment/database 级 global collection，不包含 TenantId；其余 collection 均为 tenant-scoped。

## 4. Index 定义

所有 index 使用稳定名字。下面字段顺序属于接口的一部分，修改顺序必须通过 migration。

### `topics`

```text
uq_topics_tenant_topic:
  UNIQUE(tenant_id, topic_id)

ix_topics_tenant_status_name:
  (tenant_id, status, name, topic_id)
```

### `property_definitions`

```text
uq_property_defs_tenant_id:
  UNIQUE(tenant_id, property_definition_id)

ix_property_defs_tenant_topic_key:
  (tenant_id, topic_id, key, property_definition_id)
```

该 collection 若启用，只作为从 Topic aggregate 派生的可重建索引；`(tenant_id, topic_id, key)` 应与 Topic schema 的唯一性规则一致，不能成为独立 mutation authority。

### `connection_types`

```text
uq_connection_types_tenant_id:
  UNIQUE(tenant_id, connection_type_id)

ix_connection_types_tenant_source_target:
  (tenant_id, source_topic_id, target_topic_id, connection_type_id)
```

### `entities`

```text
uq_entities_tenant_entity:
  UNIQUE(tenant_id, entity_id)

ix_entities_tenant_topic_lifecycle:
  (tenant_id, topic_id, lifecycle, entity_id)

ix_entities_tenant_topic_status:
  (tenant_id, topic_id, business_status, entity_id)

ix_entities_tenant_schema_profile:
  (tenant_id, schema_profile_id, entity_id)

ix_entities_tenant_permission_scope:
  (tenant_id, permission_scope_id, entity_id)

ix_entities_tenant_updated:
  (tenant_id, updated_at, entity_id)
```

### `storage_registry_entries`

```text
uq_registry_tenant_topic_entity:
  UNIQUE(tenant_id, topic_id, entity_id)

uq_registry_tenant_entity:
  UNIQUE(tenant_id, entity_id)

ix_registry_tenant_database_namespace:
  (tenant_id, database_id, namespace, entity_id)

ix_registry_tenant_updated:
  (tenant_id, updated_at, entity_id)
```

当前提案规定 EntityId 在 tenant 内唯一，因此两项 registry unique index 都必须创建；前者支持 topic shard，后者支持 canonical Entity URL。

### `connections`

```text
uq_connections_tenant_id:
  UNIQUE(tenant_id, connection_id)

uq_connections_tenant_source_draft:
  UNIQUE(tenant_id, source_draft_id)
  PARTIAL_FILTER(source_draft_id exists)

# independent Edge 完全省略 source_draft_id；禁止序列化为 null

uq_connections_tenant_active_endpoint:
  UNIQUE(tenant_id, endpoint_key)
  PARTIAL_FILTER(state = "active")

uq_connections_tenant_active_cardinality_slot:
  UNIQUE MULTIKEY(tenant_id, cardinality_slot_keys)
  PARTIAL_FILTER(state = "active" AND cardinality_slot_keys exists)

# cardinality_slot_keys 为空时必须完全省略该 BSON 字段，禁止写 [] 或 null
# prepared approval Edge 的领域 state 仍是 active，因此同样占用 endpoint/slot

ix_connections_tenant_source_type_state:
  (tenant_id, source_entity_id, connection_type_id, state, write_visibility, connection_id)

ix_connections_tenant_target_type_state:
  (tenant_id, target_entity_id, connection_type_id, state, write_visibility, connection_id)

ix_connections_tenant_type_state:
  (tenant_id, connection_type_id, state, write_visibility, connection_id)
```

### `connection_drafts`

```text
uq_connection_drafts_tenant_id:
  UNIQUE(tenant_id, connection_draft_id)

ix_connection_drafts_tenant_source_status:
  (tenant_id, source_entity_id, status, approval_write_state, created_at, connection_draft_id)

ix_connection_drafts_tenant_target_status:
  (tenant_id, target_entity_id, status, approval_write_state, created_at, connection_draft_id)

ix_connection_drafts_tenant_expiry:
  (tenant_id, status, expires_at, connection_draft_id)
```

不使用 TTL 自动删除未审计 draft；expiration worker 先做显式状态转换，retention 后再清理。

### `context_scopes`

```text
uq_context_scopes_tenant_id:
  UNIQUE(tenant_id, context_scope_id)

ix_context_scopes_tenant_hub:
  (tenant_id, hub_entity_id, context_scope_id)

ix_context_scopes_tenant_permission:
  (tenant_id, permission_scope_id, context_scope_id)
```

### `context_memberships`

```text
uq_context_memberships_tenant_id:
  UNIQUE(tenant_id, membership_id)

uq_context_memberships_tenant_scope_entity:
  UNIQUE(tenant_id, context_scope_id, entity_id)

uq_context_memberships_tenant_source:
  UNIQUE(tenant_id, source_connection_id)

ix_context_memberships_tenant_entity_state_scope:
  (tenant_id, entity_id, state, context_scope_id)

ix_context_memberships_tenant_scope_state:
  (tenant_id, context_scope_id, state, entity_id)

ix_context_memberships_tenant_source_generation_checkpoint:
  (tenant_id, source_connection_id, source_stream_id, generation, source_sequence, membership_id)
```

public `context -> members` 与 `entity -> contexts` query 都固定 `state="active"`；caller 不能要求列表包含 tombstone。`uq_context_memberships_tenant_scope_entity` 约束稳定 projection key，generation 改变时覆盖同一 document；`uq_context_memberships_tenant_source` 保证一条 source Connection 当前只投影到一个 membership。source checkpoint index 将 generation 与完整 source identity 放在 sequence 前，便于 projector/rebuild 诊断，但幂等正确性仍由 point read + conditional update 决定。

若物理保存 `hub_entity_id`，再增加 `(tenant_id, hub_entity_id, state, membership_type, entity_id)`。

### `upload_sessions`

```text
uq_upload_sessions_tenant_id:
  UNIQUE(tenant_id, upload_id)

uq_upload_sessions_tenant_resource:
  UNIQUE(tenant_id, reserved_resource_id)

uq_upload_sessions_tenant_object:
  UNIQUE(tenant_id, object_locator.object_store_id, object_locator.object_id)

uq_upload_sessions_tenant_actor_idempotency:
  UNIQUE(tenant_id, created_by, idempotency_scope, idempotency_key_hash)

ix_upload_sessions_tenant_state_expiry:
  (tenant_id, state, expires_at, upload_id)
```

UploadSession 不使用 TTL 自动删除；expiry worker 先显式转为 Expired，orphan reconciliation 完成后按 retention 清理。

### `resources`

```text
uq_resources_tenant_id:
  UNIQUE(tenant_id, resource_id)

ix_resources_tenant_object:
  UNIQUE(tenant_id, object_ref.locator.object_store_id, object_ref.locator.object_id)

ix_resources_tenant_kind_created:
  (tenant_id, kind, created_at, resource_id)
```

### `resource_bindings`

```text
uq_resource_bindings_tenant_id:
  UNIQUE(tenant_id, binding_id)

ix_resource_bindings_tenant_resource:
  (tenant_id, resource_id, binding_id)

ix_resource_bindings_tenant_entity_created:
  (tenant_id, entity_id, created_at, binding_id)

ix_resource_bindings_tenant_resource_state:
  (tenant_id, resource_id, state, binding_id)
```

### `trust_events`

```text
uq_trust_events_tenant_event:
  UNIQUE(tenant_id, event_id)

uq_trust_events_tenant_stream_sequence:
  UNIQUE(tenant_id, event_stream_id, sequence)

uq_trust_events_tenant_hash:
  UNIQUE(tenant_id, event_hash)

ix_trust_events_tenant_target_created:
  (tenant_id, target_kind, target_id, created_at, event_id)

ix_trust_events_tenant_operation_created:
  (tenant_id, operation_type, created_at, event_id)

ix_trust_events_tenant_operation_phase:
  (tenant_id, operation_id, phase, event_id)
```

TrustEvent 不使用 TTL，不创建允许修改事件语义的特殊索引。

### `trust_operations`

```text
uq_trust_operations_tenant_id:
  UNIQUE(tenant_id, operation_id)

uq_trust_operations_tenant_idempotency:
  UNIQUE(tenant_id, idempotency_scope, idempotency_key_hash)

ix_trust_operations_tenant_recovery:
  (tenant_id, state, updated_at, operation_id)

ix_trust_operations_tenant_target_activity:
  (tenant_id, target_kind, target_id, state, updated_at, operation_id)

ix_trust_operations_tenant_lease:
  (tenant_id, lease_expires_at, operation_id)
```

`trust_operations` 是可变 operation 状态 projection，不能替代 append-only `trust_events`。

recovery step manifest 位于加密 ciphertext 内，不为 step ID/target/fingerprint 建 Mongo 索引，也不复制成可查询明文字段。outer `recovery_plan_kind + recovery_plan_ciphertext + recovery_plan_hash + recovery_plan_schema_version` 必须 all-or-none；大小由应用 `RecoveryPlanLimits` 与 Mongo validator 双重限制。

`trust_operations` validator 还要求 `accepted_at/correlation_id` 存在，并同时保存有界、无重复、使用同一 canonical pair codec 的 `required_projection_barriers`、`pending_projection_barriers`、`acknowledged_projection_barriers`。required 是 result commit 后 immutable 的原始全集；Mongo validator约束三者形状/上限，adapter rehydration 与 CAS update再强制 `required = pending ∪ acknowledged` 且交集为空，因为 `$jsonSchema` 不能可靠表达跨数组集合等式。`domain_post_commit_tasks` 的每项必须包含 marker、schema version、ciphertext 与 typed task fingerprint；其 marker key 与非保留 pending marker exact 对应，密文大小受限。任务、replay response、receipt、result event 字段按 result phase all-or-none，不能留下只有 marker、没有可恢复 payload 的状态。

### `operation_outbox`

```text
uq_operation_outbox_tenant_event:
  UNIQUE(tenant_id, outbox_event_id)

ix_operation_outbox_tenant_partition_pending:
  (tenant_id, partition_id, consumed_at, lease_expires_at, created_at, outbox_event_id)
```

outbox 保存内部 `OperationOutboxEvent`，使用版本化 schema。validator 要求 `partition_id`、typed kind/source、schema version、canonical event fingerprint 所需全部字段存在；committed mutation 的 `required_projection_barriers` 使用与 operation相同的有界 canonical codec。adapter从 `(tenant_id, outbox_event_id, partition_algorithm_version)` 确定性重算 partition，producer document不能任选分区；同一event ID的重放还必须逐项匹配 event fingerprint与immutable barrier全集。已消费记录的清理遵守 retention，不进入 Trust hash chain，也不能直接作为公开 RuntimeEvent 发布。

### `display_projections`

```text
uq_display_proj_tenant_id:
  UNIQUE(tenant_id, projection_id)

uq_display_proj_tenant_kind_subject:
  UNIQUE(tenant_id, projection_kind, subject_id)

ix_display_proj_tenant_permission_updated:
  (tenant_id, permission_scope_id, updated_at, projection_id)

ix_display_proj_tenant_stream_sequence:
  (tenant_id, source_stream_id, source_sequence)
```

### `search_documents`

```text
uq_search_docs_tenant_id:
  UNIQUE(tenant_id, projection_id)

uq_search_docs_tenant_subject:
  UNIQUE(tenant_id, subject_kind, subject_id)

ix_search_docs_tenant_permission_updated:
  (tenant_id, permission_scope_id, updated_at, projection_id)

ix_search_docs_tenant_topic_updated:
  (tenant_id, topic_id, updated_at, projection_id)
```

普通 Mongo text index 属于可选 MVP capability；Atlas Search index 不在本文件的基础保证内。

## 5. Validator 原则

每个 tenant collection 的最低 validator 应检查：

```text
tenant_id 存在且类型正确
对应 logical_id 存在且类型正确
version/revision 类型正确
document_schema_version 存在
created_at/updated_at 的基础类型正确
```

Graph collections 在上述通用字段之外必须安装以下最低 validator；这里的物理 enum 使用 lowercase stable serialization，partial filter 必须使用同一字面值：

```text
connections.required:
  tenant_id, connection_id, connection_type_id,
  connection_type_revision, direction, cardinality,
  source_entity_id, target_entity_id,
  endpoint_key, state, source_kind, source_operation_id,
  write_visibility, version, last_event_sequence,
  created_at, created_by, updated_at, document_schema_version

connections.properties:
  connection_type_revision: int64 >= 0
  direction: non-empty string
  cardinality:
    object required(max_targets_per_source, max_sources_per_target)
    each enum = ["one", "many"]
  endpoint_key: non-empty string
  cardinality_slot_keys?: array(minItems=1, uniqueItems=true, item=non-empty string)
  context_scope_id?: non-empty string
  context_membership_generation?: int64 >= 1
  state: enum ["active", "deprecated", "revoked"]
  write_visibility: enum ["prepared", "visible"]
  source_draft_id?: non-empty string

context_memberships.required:
  tenant_id, membership_id, context_scope_id, entity_id,
  source_connection_id, source_stream_id, source_sequence,
  generation, membership_type, state, source_operation_id,
  version, last_event_sequence, created_at, updated_at,
  document_schema_version

context_memberships.properties:
  source_connection_id: non-empty string
  source_stream_id: non-empty string
  source_sequence: int64 >= 0
  generation: int64 >= 1
  state: enum ["active", "inactive"]
  membership_type: non-empty string
  hub_entity_id?: non-empty string
```

`cardinality_slot_keys` 没有 slot 时必须省略；validator 的 `minItems=1` 阻止空数组进入 partial unique multikey index。Context Edge 的 `context_scope_id + context_membership_generation` 成对存在、非 Context Edge 两者都省略，以及 membership generation/source/sequence 的状态迁移关系，都由 typed snapshot 与 Mongo conditional filter 二次验证；最低 `$jsonSchema` validator 不尝试读取 ConnectionType 或比较旧 document。

TrustEvent validator 额外要求 event ID、stream ID、sequence、operation ID、phase、event hash、created_at；result phase 还要求 outcome。TrustOperation validator 要求 operation ID、idempotency hash、command hash、state 和 timestamps；recovery plan 四个 outer 字段必须 all-or-none 且 ciphertext 是有界 binary。repair operation/fingerprint/deadline 字段同样按 active-fence 形态成组出现；validator 只检查物理形状，fence 与 lease/result transition 的互斥仍由 conditional CAS filter 保证。

UploadSession validator 对 `state="completing"` 额外要求 `state_payload` 同时包含 non-empty `operation_id` 与 `outer_plan_hash`；两者必须成组存在，其他 state 不得携带该 completion marker。它只保证物理形状；operation/upload/revision/object/Resource snapshot 与 durable plan 的一致性仍由 `ResourceCompletionCommit`、sealed recovery step 和 conditional CAS filter 验证。

Validator 不负责：

- PropertyValue 是否符合 Topic 定义。
- ConnectionType 是否允许连接两个 Topic。
- Actor 是否有权限。
- 状态转换是否合法。
- hash 是否通过业务 canonicalization 验证。

Validator 的收紧必须先完成数据 backfill，再通过 migration 修改 validation level。

## 6. 内部接口与可见性

建议接口：

```text
collection_name(CollectionKind) -> &'static str
expected_indexes() -> index specifications
ensure_collections(context)
ensure_indexes(context)
verify_schema(context) -> SchemaDriftReport
```

- collection/index constants：`pub(super)`，仅 Mongo adapter 使用。
- ensure/verify：`pub(crate)`，由 migration 或 startup health 调用。
- 不向 core 或系统外部暴露 Mongo index specification。

## 7. 依赖

- `MongoContext`。
- MongoDB index/validator types。
- adapter 内部 schema version constants。
- tracing/metrics。

不依赖 core service、HTTP handler、MinIO 或权限实现。

## 8. 错误、并发与幂等

- 创建已存在且定义完全一致的 index 是幂等成功。
- 同名 index 的 key/options 不一致时返回 `SchemaDrift`，不能在普通应用启动中自动 drop/recreate。
- 不兼容 index 变更由显式 migration 完成。
- 多实例同时 ensure 时必须容忍“另一个实例已创建”的竞争。
- 安装 validator 失败使 migration 失败，不应让应用假装 schema 已就绪。
- 不自动删除未知 index；先报告，再由 review 决定是否迁移删除。
- Graph key/index migration 必须先 backfill immutable constraint basis、`endpoint_key`、非空 `cardinality_slot_keys`、membership generation/source identity 和 lowercase state，再离线扫描 active endpoint/slot 冲突；存在冲突时停止并进入人工治理，不能让 unique index 创建时随机选择胜者。
- `ix_context_memberships_tenant_entity_scope` 与旧 source checkpoint index 必须由显式 migration 替换为新的 state/generation-aware named indexes；startup `ensure_indexes` 只报告 drift，不自动 drop/recreate。validator 收紧和 partial unique indexes 只能在 backfill/冲突审计完成后启用。

## 9. 非目标

- 不实现数据 backfill。
- 不管理 Atlas Search/vector/图数据库索引。
- 不定义领域 schema。
- 不为所有动态 property 自动创建索引。
- 不提供 tenant 之外的授权隔离机制。
- 不创建 TTL 清理正式业务或可信数据。

## 10. TODO / 待 review

- 确认 PropertyDefinition 独立 collection 还是嵌入 Topic，并据此删减索引。
- 确认 global system Topic 如何与 tenant Topic 共存；建议单独 collection/显式 scope，禁止用空 TenantId。
- 确认 EntityId 的唯一作用域。
- 确认基础 Mongo text search 是否进入 MVP。
- 根据真实 query explain/benchmark 调整索引，而不是提前添加大量低价值索引。
- 设计 index 数量和动态 property 索引的 tenant 配额。
- 为每个 index 记录对应的 query contract，防止无人使用的索引长期存在。
