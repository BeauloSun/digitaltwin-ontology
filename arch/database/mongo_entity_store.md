# MongoEntityStore 设计

> 对应未来文件：`backend/src/adapters/mongo_entity_store.rs`
>
> 状态：架构草案，待 review。它实现 core `EntityStore`，不定义 Entity 的领域规则。

## 1. 职责

`MongoEntityStore` 负责 Entity 当前状态的物理持久化：

- 按 `TenantId + EntityId` 读取 Entity snapshot。
- 插入新的 Entity current snapshot。
- 使用 EntityVersion 做 CAS 替换。
- 提供受限、数据库无关的 Entity 查询和 cursor pagination。
- 保存最后已应用的 TrustEvent stream position，支持幂等投影重放。
- 把 typed Mongo document 转换为 core Entity snapshot。

它保存的是当前状态，不是完整事件历史；事件历史由 `MongoTrustEventStore` 保存。

## 2. 物理结构

Collection：`entities`。

建议 document：

```text
_id
tenant_id
entity_id
topic_id
schema_version
schema_profile_id?
title
business_status
lifecycle
properties                   # 有界、当前、常用属性 snapshot；方案待 review
permission_scope_id?
version
last_operation_id?
last_applied_event_sequence?   # 仅用于幂等/恢复标记，不表示完整 Event Sourcing
created_at
created_by
updated_at
updated_by
document_schema_version
```

不应嵌入：

```text
全部 connections
全部 trust events
大附件正文
持续增长的 resource list
搜索或显示 projection
Mongo/MinIO 物理连接信息
```

当前建议将“有界且与 Entity 当前状态同生命周期”的属性 snapshot 嵌入 `entities`，把历史放入 TrustEvent；`design.md` 中独立 `property_values` collection 的方案仍需 review。无论最终选择哪一种，core `EntityStore` 都应面向 Entity snapshot，隐藏物理拆分。

## 3. 索引摘要

```text
UNIQUE(tenant_id, entity_id)
(tenant_id, topic_id, lifecycle)
(tenant_id, topic_id, business_status)
(tenant_id, schema_profile_id)
(tenant_id, permission_scope_id)
(tenant_id, updated_at, entity_id)
```

所有查询必须显式包含 `tenant_id`。禁止仅凭 `entity_id` 执行读写。

任意属性的动态索引不由本 adapter 自动创建；高价值字段应由明确的 projection/index plan 管理。

## 4. 接口映射

预期操作：

```text
get(tenant_id, entity_id)
insert(tenant_id, entity_snapshot)
recover_insert(AuthorizedRecoveryStep<EntityInsertRecovery>)
replace(tenant_id, entity_snapshot, expected_version)
archive_or_replace(tenant_id, entity_snapshot, expected_version)
query(AuthorizedQuery<EntityQuery>)
```

`EntityQuery` 只允许 core 明确定义的过滤项，例如 topic、lifecycle、business status、更新时间范围和排序。不得接受 BSON document 或 Mongo expression。

正式业务删除优先表达为 Entity lifecycle archive；物理删除只用于经过单独批准的数据清理或 tenant teardown。

## 5. 可见性

- `MongoEntityStore`：`pub(crate)`。
- 物理 EntityDocument、property BSON codec：私有。
- core 只看 EntitySnapshot、EntityQuery、EntityVersion、StoreError。
- API handler、MCP 和前端不得直接持有该 adapter。

## 6. 依赖

- core `EntityStore` port 和 Entity snapshot/query 类型。
- `TenantId`、`EntityId`、`TopicId`、`EntityVersion`。
- `MongoContext`。
- collection/index 常量。
- MongoDB driver、BSON、serde。

不依赖 GraphStore、ObjectStore、HTTP DTO 或具体权限策略。

## 7. 错误、并发与幂等

- insert 的唯一键冲突映射为 `AlreadyExists`。
- recover_insert 仅接受 sealed `AuthorizedRecoveryStep<EntityInsertRecovery>`。adapter 先用自身 clock 执行 `verify_for`，再读取 wrapper 中 location/snapshot；验证覆盖 lease、outer plan hash、`entity.body.insert.v1`、Entity target 与 location+snapshot fingerprint。不存在裸 capability overload。
- 重试读到既有 document 时，adapter 将既有 snapshot 按同一 versioned codec 重算 step fingerprint：相同 operation/step/payload 为幂等成功，不同内容为 integrity conflict；不能只因 EntityId 相同就吞掉差异。
- replace filter 使用 `tenant_id + entity_id + expected_version`；零匹配时区分 NotFound 与 VersionConflict。
- 每次成功 replace 只增加一次 version。
- operation recovery 或 projector 重放时，以稳定 operation/event marker 判断：
  - 相同 sequence：幂等成功。
  - 更旧 sequence：忽略或返回 StaleOperation。
  - 下一合法 sequence：CAS 应用。
  - sequence 跳跃：返回 GapDetected，交给 replay coordinator 补齐。
- driver 自动重试不能导致 version 被重复递增；更新表达必须自身幂等或使用稳定 event id。
- 反序列化失败视为存储完整性错误，不返回部分 Entity。

## 8. 非目标

- 不加载 Connection、Resource、TrustEvent 或 Display Projection。
- 不验证属性是否符合 Topic schema；core 在写入前完成验证，读取时可由 rehydration 再校验。
- 不求值 permission policy，也不做字段级脱敏；但必须验证 `AuthorizedQuery` 的 tenant/query fingerprint，并把其中数据库无关 coarse constraints 转为安全 Mongo filter。
- 不设计跨 Entity transaction。
- 不提供 Mongo aggregation 作为公共查询语言。

## 9. TODO / 待 review

- 决定 properties 嵌入 `entities` 还是落入独立 `property_values`；建议以实际文档大小和查询模式验证。
- MVP 由 TrustGateway 编排受控 service 同步 CAS 写 current state；未来完整 Event Sourcing 需独立 ADR。
- 确认 archive、restore 和物理删除的完整生命周期。
- 定义单 Entity document 大小预算，远低于 MongoDB document 上限时就应触发拆分。
- 定义 property 的可索引白名单、索引生命周期和 tenant 配额。
- 确认 schema migration 时旧 Entity 是读取时升级、后台 backfill，还是双版本兼容。
