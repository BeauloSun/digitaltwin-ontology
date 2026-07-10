# MongoMetadataStore 设计

> 对应未来文件：`backend/src/adapters/mongo_metadata_store.rs`
>
> 状态：架构草案，待 review。它实现 core 定义的 `MetadataStore`，但不在本文件重新定义该 port。

## 1. 职责

`MongoMetadataStore` 将数据库无关的 metadata snapshot 映射为 MongoDB document，第一阶段覆盖：

- Topic 定义与 schema version。
- Topic 内嵌、与 schema version 一起发布的 PropertyDefinition。
- ConnectionType。
- 后续可按 core 设计加入 ActionDefinition、ViewDefinition、SchemaProfile 等 metadata。
- 按 `TenantId` 隔离读取、列表和修改。
- 使用 revision 做乐观并发控制。

MongoDB 的灵活 schema 不能替代 core 的 schema/governance 校验；adapter 只负责持久化已经过领域校验的 snapshot。

## 2. 物理结构

候选 collection：

```text
topics
property_definitions
connection_types
action_definitions          # 是否进入 MVP 待 review
view_definitions            # 是否进入 MVP 待 review
schema_profiles             # 是否进入 MVP 待 review
```

所有租户级 document 必须包含：

```text
_id                         # adapter 内部物理 ID
tenant_id
logical_id                  # topic_id / property_definition_id / ...
revision
document_schema_version
created_at
updated_at
payload                     # 实际实现优先使用 typed private DTO，而非任意 BSON
```

Topic document 至少还包含：

```text
topic_id
status
schema_version
name
properties[]                 # MVP 基线；与 Topic revision/schema version 同步 CAS
```

每次通过逻辑 ID 访问时，过滤条件都必须同时包含 `tenant_id`，即使逻辑 ID 当前被生成成全局唯一值。

## 3. 索引摘要

权威定义位于 `mongo_schema_indexes.md`，本 adapter 依赖以下约束：

```text
topics:
  UNIQUE(tenant_id, topic_id)
  (tenant_id, status, name)

property_definitions:        # 仅当未来拆为只读索引/projection
  UNIQUE(tenant_id, property_definition_id)
  (tenant_id, topic_id, key)

connection_types:
  UNIQUE(tenant_id, connection_type_id)
  (tenant_id, source_topic_id, target_topic_id)
```

其他 metadata collection 使用相同的 `UNIQUE(tenant_id, logical_id)` 规则。

## 4. 接口映射

预期实现 core port 中以下类型的操作：

```text
get_topic(tenant_id, topic_id)
list_topics(tenant_id, query, cursor_page)
insert_topic(tenant_id, snapshot)
replace_topic(tenant_id, snapshot, expected_revision)

get_property_definition_index(...)       # 可选只读 projection，不是 mutation authority
list_property_definition_index_for_topic(...)

get_connection_type(...)
list_connection_types(...)
insert_connection_type(...)
replace_connection_type(..., expected_revision)
```

最终方法名和返回类型服从 core port；Mongo filter、sort document 和 cursor 不能泄漏到 port。

列表使用 PermissionEngine 签发的 `AuthorizedQuery<MetadataQuery>`、稳定且不可伪造的 opaque cursor；禁止把 Mongo skip/offset 当作大数据量分页基础。

## 5. 可见性

- `MongoMetadataStore` 与构造器：`pub(crate)`，由 library-private bootstrap 注入 core service。
- Mongo document DTO、BSON 转换、collection handle：私有。
- port 返回 core snapshot，不返回 Mongo document。
- 不是系统外部 API；前端和 MCP 只能通过 service/API boundary 访问。

## 6. 依赖

- core `MetadataStore` port。
- core metadata ID、snapshot、query、revision 类型。
- `MongoContext`。
- `mongo_schema_indexes` 中的 collection/index 名。
- `mongodb`、`bson`、`serde`。

不能依赖 HTTP DTO、React view model、权限角色 enum 或 MinIO adapter。

## 7. 错误、并发与幂等

- 重复唯一键映射为 `AlreadyExists`。
- 未找到映射为 `NotFound` 或 `Option::None`，以 core port 约定为准。
- replace filter 必须包含 `tenant_id + logical_id + expected_revision`。
- revision 不匹配映射为 `Conflict`，不得静默覆盖。
- insert 可用逻辑 ID 或 operation id 提供幂等性；相同内容重复提交可返回已有结果，不同内容冲突。
- document 无法反序列化或 schema version 不支持时映射为 `CorruptData` / `UnsupportedSchemaVersion`，并记录脱敏诊断。
- 单次 metadata aggregate 更新应尽量落在一个 document 中，避免把跨 collection transaction 作为正确性前提。

## 8. 非目标

- 不决定 Topic 的业务规则是否有效。
- 不执行 Topic activation、schema migration 或 Entity 数据迁移。
- 不保存 Entity、Connection、Resource 正文或 Display Projection。
- 不提供任意 BSON 查询接口。
- 不负责权限检查和 TrustEvent 生成；这些必须发生在调用 store 之前。

## 9. TODO / 待 review

- MVP 固定将 PropertyDefinition 嵌入 Topic document；若实测超过文档预算，再通过独立 ADR 设计 collection + schema publish manifest，不能直接暴露独立 mutation，也不能改变 Topic snapshot 语义。
- 明确 MVP 必须实现的 metadata collection，避免一次引入所有 registry。
- 明确 Active Topic 是否禁止原地修改 schema，以及新 schema version 的发布流程。
- 明确 metadata 删除使用 deprecated 状态还是物理删除；建议正式定义优先 deprecated。
- 明确 schema version 与 document schema version 的命名，二者不能混用。
- 明确 tenant 自定义 Topic 与系统全局内置 Topic 如何共存；全局 metadata 必须走单独、显式的 key 规则。
