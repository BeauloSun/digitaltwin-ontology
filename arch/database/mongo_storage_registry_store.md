# MongoStorageRegistryStore 设计

> 对应未来文件：`backend/src/adapters/mongo_storage_registry_store.rs`
>
> 状态：架构草案。与 core port 统一采用 entry-level CAS；旧“整表 load/store”已不属于 MVP 契约。

## 1. 职责

`MongoStorageRegistryStore` 只持久化 Entity 主体的逻辑到物理寻址关系：

```text
TenantId + TopicId + EntityId -> StoragePointer
```

它负责：

- 插入、读取、CAS 替换和删除单条 StoragePointer。
- 通过彼此隔离的 authorized/maintenance 入口按 Tenant/Topic 分页加载 registry entries，用于显式用户管理查询或后台缓存预热/对账。
- 保持逻辑 ID 与物理 database、namespace、primary key、storage kind 分离。
- 为未来多数据库路由保留 `DatabaseId`。

它不读取或修改 Entity 正文。

## 2. 物理结构

Collection：`storage_registry_entries`。

建议 document：

```text
_id
tenant_id
topic_id
entity_id
database_id
namespace
primary_key
storage_kind
revision
source_operation_id
source_allocation_id
placement_fingerprint
created_at
updated_at
document_schema_version
```

`namespace` 和 `primary_key` 是 adapter 内的物理数据；core 只通过数据库无关的 `StoragePointer` 使用，不出现 Mongo collection、ObjectId 或 MinIO bucket 类型。

## 3. 索引摘要

```text
UNIQUE(tenant_id, topic_id, entity_id)
UNIQUE(tenant_id, entity_id)
UNIQUE(tenant_id, source_operation_id, source_allocation_id)
(tenant_id, topic_id, entity_id)
(tenant_id, database_id, namespace)
(tenant_id, updated_at, entity_id)
```

三条唯一索引都是当前 MVP 的基本一致性约束：EntityId 在 tenant 内唯一，TopicId 用于双层 cache/shard，operation/allocation identity 在 active addressing records 中不能被复用于另一个 decision。entry 删除后，历史 identity 绑定仍由 operation recovery plan/未来 allocation ledger 仲裁；Mongo registry 索引不是永久幂等账本。

## 4. 接口映射

实现 core 已定义的 entry-level port：

```text
get(tenant_id, topic_id, entity_id)
find_by_entity(tenant_id, entity_id)
insert(tenant_id, entry)
recover_insert(AuthorizedRecoveryStep<StorageRegistryInsertRecovery>)
replace(tenant_id, entry, expected_revision)
delete(tenant_id, topic_id, entity_id, expected_revision)
list_topic_authorized(AuthorizedQuery<RegistryTopicQuery>)
list_topic_for_maintenance(SystemReadCapability, RegistryMaintenanceQuery)
```

两个 list 使用独立 filter builder 和调用入口。Authorized 版本验证 query authenticator、tenant/topic 和 budget；maintenance 版本验证 `SystemNamespace::RegistryReconciliation`、tenant、subject topic、purpose、expiry 与 server-clamped page limit。禁止把 system capability 转成伪 AuthorizedQuery，也禁止用用户 query 启动后台全量 prewarm。

## 5. 可见性

- `MongoStorageRegistryStore`：`pub(crate)`。
- RegistryEntryDocument 和 BSON codec：私有。
- 只实现 core `StorageRegistryStore`，不向 API 暴露物理指针。
- `StoragePointer` 中敏感的 namespace/primary key 不直接返回前端或 MCP。
- maintenance list 的 document/result 只交给 registry maintenance worker；reconciliation 对外仅输出脱敏 report/candidate ID，不输出 pointer。

## 6. 依赖

- core `StorageRegistryStore` port。
- `TenantId`、`TopicId`、`EntityId`、`DatabaseId`、`StoragePointer`、revision。
- `MongoContext` 和 schema/index 常量。
- MongoDB driver、serde。

不依赖 EntityStore 正文读取、GraphStore、ObjectStore 或权限角色实现。

## 7. 错误、并发与幂等

- insert 唯一键冲突映射为 `AlreadyExists`。
- insert/recover_insert 同时验证 source operation、allocation ID、placement fingerprint 与 pointer。相同 allocation/decision 为幂等成功；同一 allocation identity 指向不同 pointer/fingerprint 为 IntegrityConflict。
- recover_insert 只接受 sealed `AuthorizedRecoveryStep<StorageRegistryInsertRecovery>`：adapter 先用自身 clock 验证 lease、outer plan hash、`entity.registry.insert.v1`、Entity target 与完整 entry fingerprint，再从 wrapper 读取 entry。它只补齐 matching entity-create plan，使用 plan 中已 durable 的 placement decision；不得调用 Planner、接受裸 capability，也不允许借 recovery relocation。
- replace/delete 必须包含 `tenant_id + topic_id + entity_id + expected_revision`。
- revision 冲突返回 `Conflict`，不得 last-write-wins。
- 由 TrustGateway/recovery 创建 registry entry 时，重复应用同一 operation/event marker 应视为幂等；内容不同则为完整性冲突。
- Entity current document 与 registry entry 是两个 document，不依赖跨 collection transaction；二者由同一 operation ID、幂等 marker 和 recovery worker 最终收敛。
- 读取到 registry pointer 但正文不存在时返回或记录 `DanglingPointer`，交给 repair/replay 流程处理。
- 正文存在但 pointer 缺失时可由可信事件重放或 reconciliation 修复，adapter 不自行猜测位置。
- register/replace/delete 成功本身不允许 adapter直接发布未提交 invalidation；TrustGateway 在 result durable、operation committed 后用 outbox 产生 `RegistryCacheInvalidationEvent`。同实例 service 可立即 evict，其他实例由 committed event + TTL 收敛。
- list maintenance timeout 使用 cursor 幂等续扫；它只读，不获得 repair/write capability。

## 8. 非目标

- 不存 Entity body、Connection adjacency、Resource index、TrustEvent stream 或 schema version。
- 不选择新 Entity 应分配到哪个数据库；这是 storage planner/configuration 的职责。
- 不求值 permission policy或生成可信日志；用户路径必须验证 AuthorizedRead/Write/Query 的 tenant、target/query fingerprint，maintenance 路径必须独立验证 scoped SystemReadCapability，不能互相降级替代。
- 删除 pointer 不级联删除正文。
- 不把整个 Registry 暴露为外部 API。
- 不维护内存 cache generation/TTL；它们属于 core registry service，Mongo revision 仍是 durable 并发事实。

## 9. TODO / 待 review

- 确认 registry cache 的 TTL、generation tombstone retention、按 topic 预热与内存预算参数。
- 确认 pointer 更新是否允许迁移中双写/双读，以及数据库切换状态如何表达。
- 大规模后评估 storage location 去重表：`StorageLocationId -> database/namespace/kind`。
- 设计 dangling pointer reconciliation，但该任务不应偷偷删除数据。
- 定义 maintenance report/candidate collection 是否需要单独持久化；不能复用 registry entry collection 写临时扫描状态。

entry-level port 与 tenant 内 EntityId 唯一已经固定为当前基线；改变它们需要跨 core、OpenAPI、索引和 migration 的新 ADR。
