# MongoProjectionStore 设计

> 对应未来文件：`backend/src/adapters/mongo_projection_store.rs`
>
> 状态：架构草案，待 review。Projection 是可重建 read model，不是业务事实来源。

## 1. 职责

`MongoProjectionStore` 负责：

- 保存前端 DisplayEngine 可快速读取的 display projection。
- 保存基础 search document，并为未来 context/AI/dashboard projection 保留模式。
- 使用 source event position 防止旧事件覆盖新 projection。
- 支持按 subject、projection kind、更新时间和权限范围查询。
- 支持删除并重建某种 projection。
- 将 Mongo 物理 document 转换为数据库无关 projection snapshot。

它不决定如何显示，也不执行复杂业务计算；projection builder 在 core/application 层。

## 2. 物理结构

MVP collection：

```text
display_projections
search_documents
```

未来候选：

```text
entity_context_projections
ai_context_projections
dashboard_projections
```

共同字段：

```text
_id
tenant_id
projection_id
projection_kind
subject_kind
subject_id
permission_scope_id?
source_stream_id
source_sequence
projection_version
payload
created_at
updated_at
document_schema_version
```

`payload` 在实际实现中使用按 projection kind 区分的 typed private DTO；不得成为无约束 BSON dump。每次 upsert 还必须验证签名 capability 的 destination tenant/projection ID/kind/subject 与 document key完全一致，并验证 source checkpoint；不能只检查 projection kind。

`search_documents` 可包含明确的 normalized text、filter facets 和 embedding reference，但 MVP 不依赖 Atlas Search 或专用向量数据库。

## 3. 索引摘要

```text
display_projections:
  UNIQUE(tenant_id, projection_id)
  UNIQUE(tenant_id, projection_kind, subject_id)
  (tenant_id, permission_scope_id, updated_at)
  (tenant_id, source_stream_id, source_sequence)

search_documents:
  UNIQUE(tenant_id, projection_id)
  UNIQUE(tenant_id, subject_kind, subject_id)
  (tenant_id, permission_scope_id, updated_at)
  (tenant_id, topic_id, updated_at)          # 若 typed schema 包含 topic_id
```

Mongo text index 可以作为可选 adapter capability，不得成为 core Search port 的最低语义保证。

## 4. 接口映射

预期操作：

```text
get(tenant_id, projection_id)
get_for_subject(tenant_id, projection_kind, subject_id)
upsert_if_newer(tenant_id, projection, source_sequence)
search_entities(AuthorizedQuery<SearchProjectionQuery>)
delete_for_rebuild(tenant_id, projection_kind, subject_scope)
```

`upsert_if_newer` 的 update filter 必须只允许 source sequence 小于新 sequence 的 document 被替换；相同 sequence + 相同内容是幂等成功。

## 5. 可见性

- `MongoProjectionStore`：`pub(crate)`。
- ProjectionDocument、Mongo search query builder：私有。
- core 只看到 ProjectionSnapshot/ProjectionQuery。
- 前端通过 DisplayEngine/API 读取，不直接访问 projection collection。

## 6. 依赖

- core ProjectionStore port 和 projection snapshot/query types。
- TenantId、subject IDs、EventStreamId、sequence。
- `MongoContext`、schema/index constants。
- MongoDB driver、BSON、serde。

不依赖 React components、HTTP response DTO 或 Atlas-only SDK。

## 7. 错误、并发与幂等

- 同 sequence、同 payload hash 的重复 upsert 返回幂等成功。
- 更旧 sequence 返回 StaleOperation，不覆盖当前 projection。
- 同 sequence、不同 payload 表示 projector 非确定性或数据损坏，返回 IntegrityConflict。
- projection 缺失不是事实缺失；service 可以返回 rebuilding/unavailable 状态或回源构建。
- rebuild 使用 generation/version 隔离，避免旧 rebuild worker 覆盖新实时 projector。
- 不依赖多 document transaction；每个 projection document 独立收敛。

## 8. 权限边界

- 所有 query 都由 AuthorizedQuery 绑定 TenantId、canonical query fingerprint 和 coarse constraints。
- projection 保存 `permission_scope_id` 等过滤所需字段，但 adapter 不解释 role/permission。
- adapter 验证 AuthorizedQuery 并应用 tenant/coarse constraints；core permission service 在返回结果前继续候选/字段过滤。
- projection payload 不应提前复制调用者无权看到的敏感字段；字段级 read model 设计由 DisplayEngine/Projection builder 决定。

## 9. 非目标

- 不成为 Entity/Connection 的 source of truth。
- 不定义 ViewRegistry 或 UI layout。
- 不执行 embedding 模型或 AI context assembly。
- 不承诺 Mongo full-text、Atlas Search 或 vector search 能力。
- 不在 projection store 中保存 TrustEvent 正文。

## 10. TODO / 待 review

- 决定每种 projection 使用独立 collection，还是采用统一 collection + kind discriminator；MVP 推荐 display/search 分开。
- 定义 projector checkpoint 的存放位置和 generation 切换协议。
- 定义 projection rebuild 时的前端可见状态。
- 明确 Search MVP 是基础字符串过滤、Mongo text，还是单独 SearchStore；不得把 Atlas Search 写成必需能力。
- 定义 projection payload 大小预算和过期策略；核心 projection 不建议 TTL。
- 明确权限变更后 projection 是即时重建、读取时二次过滤，还是两者结合。
