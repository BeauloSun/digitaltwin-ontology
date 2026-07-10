# MongoGraphStore 设计

> 对应未来文件：`backend/src/adapters/mongo_graph_store.rs`
>
> 状态：架构草案，待 review。它实现数据库无关的 GraphStore，不把 MongoDB 查询语法提升为图谱接口。

## 1. 职责

`MongoGraphStore` 负责 MongoDB MVP 中的关系和上下文持久化：

- 保存、读取强类型 Connection，并用 CAS 执行 deprecate/revoke 状态迁移；普通 adapter API 不物理删除正式 Edge。
- 保存 ConnectionDraft，并以 revision CAS 管理 proposed/approved/rejected/expired 状态。
- 支持按 source、target、connection type 和 state 查询直接邻接关系。
- 保存 ContextScope。
- 保存由正式 Context Edge 派生的 ContextMembership projection，并支持 context -> members 与 entity -> contexts 双向查询。
- 使用 cursor pagination 控制大邻接表的读取。
- 使用 operation/event marker 与 version 支持 TrustGateway 恢复和 projection 幂等重放。
- 以 Store 内注入的 read/projection verifier 与 clock验证 exact capability；不接受由worker传入的可信时间或“已在上层验证”标记。

多跳遍历策略、关系语义、权限过滤和 AI context assembly 属于 core graph service，不属于 adapter。

## 2. 物理结构

### `connections`

```text
_id
tenant_id
connection_id
connection_type_id
connection_type_revision
direction                      # immutable constraint basis
cardinality                    # immutable constraint basis
source_entity_id
target_entity_id
context_scope_id?
endpoint_key                   # type + scope + direction-normalized endpoints 的稳定编码
cardinality_slot_keys[]?       # 非空时存在；无 slot 时完全省略，禁止 []/null
context_membership_generation? # 仅 Context Edge；首次 1，re-add 递增
state
source_kind
source_draft_id?             # draft approval 产生；tenant 内唯一
properties
confidence?
valid_from?
valid_to?
evidence_entity_ids?
source_operation_id
approval_plan_hash?
write_visibility             # prepared | visible；普通 edge 固定 visible
version
last_event_sequence
created_at
created_by
updated_at
document_schema_version
```

Connection 不嵌入 Entity document，以免邻接关系持续增长导致 Entity 生命周期和读取成本失控。

### `context_scopes`

```text
_id
tenant_id
context_scope_id
hub_entity_id
name
allowed_member_topic_ids[]
default_connection_type_id
permission_scope_id?
max_default_depth
max_default_members
revision
last_event_sequence
created_at
updated_at
document_schema_version
```

### `connection_drafts`

```text
tenant_id
connection_draft_id
source_entity_id
target_entity_id
natural_language_relation
suggested_connection_type_id?
evidence_refs[]
proposal_source
status
approved_connection_id?
approval_operation_id?
approval_plan_hash?
approval_write_state?        # committing | committed | manual_review
approval_manual_review_code?
approval_manual_review_at?
source_operation_id
revision
created_at / created_by
expires_at?
updated_at
document_schema_version
```

### `context_memberships`

```text
_id
tenant_id
membership_id
context_scope_id
entity_id
hub_entity_id?               # 仅为明确的查询投影；是否冗余待 review
source_connection_id
source_stream_id
source_sequence
generation                    # `(tenant, scope, entity)` 单调递增，0 非法
membership_type
state
source_operation_id
version
last_event_sequence
created_at
updated_at
document_schema_version
```

## 3. 索引摘要

```text
connections:
  UNIQUE(tenant_id, connection_id)
  UNIQUE(tenant_id, source_draft_id) WHERE source_draft_id EXISTS
  UNIQUE(tenant_id, endpoint_key)
      WHERE state = "active"
  UNIQUE MULTIKEY(tenant_id, cardinality_slot_keys)
      WHERE state = "active" AND cardinality_slot_keys EXISTS
  (tenant_id, source_entity_id, connection_type_id, state, write_visibility, connection_id)
  (tenant_id, target_entity_id, connection_type_id, state, write_visibility, connection_id)
  (tenant_id, connection_type_id, state, write_visibility, connection_id)

connection_drafts:
  UNIQUE(tenant_id, connection_draft_id)
  (tenant_id, source_entity_id, status, approval_write_state, created_at, connection_draft_id)
  (tenant_id, target_entity_id, status, approval_write_state, created_at, connection_draft_id)
  (tenant_id, status, expires_at, connection_draft_id)

context_scopes:
  UNIQUE(tenant_id, context_scope_id)
  (tenant_id, hub_entity_id, context_scope_id)
  (tenant_id, permission_scope_id, context_scope_id)

context_memberships:
  UNIQUE(tenant_id, membership_id)
  UNIQUE(tenant_id, context_scope_id, entity_id)
  UNIQUE(tenant_id, source_connection_id)
  (tenant_id, context_scope_id, state, entity_id)
  (tenant_id, entity_id, state, context_scope_id)
  (tenant_id, source_connection_id, source_stream_id, generation, source_sequence, membership_id)
  (tenant_id, hub_entity_id, state, membership_type, entity_id)   # 仅当保存 hub_entity_id
```

所有索引和过滤都以 `tenant_id` 开头。MVP 的明确语义是：同一 tenant/type/scope 下，一个 active endpoint key 只允许一条 Edge；directed key 保留 source/target，undirected key 对 EntityId canonical bytes 排序。`endpoint_key` 已编码 type/scope，索引不用联接 Metadata。

`cardinality_slot_keys` 是数组而不是 source/target 两列，因为 undirected `One/One` 必须让任一端点无论落在 canonical first/second 都占用同一角色的 slot。adapter 从持久化的 immutable type constraint basis（type revision/direction/cardinality）、scope 和 endpoints重算 endpoint/slots，不联接 Metadata。Mongo unique multikey index 对数组中每个 key 做跨 document 唯一仲裁：directed type 按 `max_targets_per_source`/`max_sources_per_target` 生成带 role 的 slot；undirected `One/One` 为两个 endpoint 生成同 role slot；Context Edge额外生成不含 type 的 `(scope, member)` slot。`Many/Many` 不生成端点 slot，此时 adapter 必须完全省略 BSON `cardinality_slot_keys`，不能序列化为空数组或 `null`。prepared approval Edge 的领域 state 仍序列化为 `"active"`，所以即使 `write_visibility="prepared"` 也占用 endpoint/slot；deprecate/revoke 改变 state 后自动退出 partial filter并释放占位。

本文件的字段/索引只是摘要；`mongo_schema_indexes.md` 是 named index 与 `$jsonSchema` validator 的唯一权威。`connections` validator 要求 constraint basis、endpoint key 与基础 provenance，并仅允许非空 slot array；`context_memberships` validator 要求 generation >= 1、完整 source connection/stream/sequence identity 以及 `state in ["active", "inactive"]`。跨版本 monotonicity 和 source equality 仍由 conditional update验证，不能指望 validator 比较旧 document。

## 4. 接口映射

预期 adapter 操作：

```text
get_connection(tenant_id, connection_id)
insert_independent_connection(AuthorizedWrite, IndependentConnectionSnapshot)
apply_edge_state_change(AuthorizedWrite, ConnectionStateChangeSnapshot, expected_version)
list_outgoing(AuthorizedQuery<AdjacencyQuery>)
list_incoming(AuthorizedQuery<AdjacencyQuery>)

get_draft(tenant_id, draft_id)
insert_draft(NewConnectionDraftSnapshot)
apply_non_approval_draft_change(NonApprovalDraftChangeSnapshot, expected_revision)
commit_draft_approval(ConnectionApprovalCommit, expected_draft_revision)
recover_draft_approval(AuthorizedRecoveryStep<ConnectionApprovalRecovery>)
list_drafts(AuthorizedQuery<ConnectionDraftQuery>)

get_context_scope(...)
insert_context_scope(...)
replace_context_scope(...)

upsert_membership_projection(ProjectionWriteCapability, MembershipProjectionChange)
get_context_membership(AuthorizedRead, ContextMembershipKey)
list_context_members(AuthorizedQuery<ContextMemberQuery>)
list_entity_contexts(AuthorizedQuery<EntityContextQuery>)
```

多跳 `get_entity_graph_context(depth)` 应由 core orchestration 反复调用受限邻接接口，或由未来专用 projection 实现；port 不接受 Mongo aggregation pipeline。

## 5. 可见性

- `MongoGraphStore`：`pub(crate)`。
- Mongo document、filter builder 和 cursor codec：私有。
- 返回 core Connection/Context snapshot，不返回 BSON。
- 不向 API、MCP 或 plugin 直接公开。

## 6. 依赖

- core GraphStore port、graph/context snapshots 与 query types。
- core ID、version、cursor、StoreError、`AuthorizedReadVerifier` 与 `ProjectionCapabilityVerifier`。
- `MongoContext` 的 opaque strong consistency profile、adapter clock 和 collection/index constants。
- MongoDB driver、BSON、serde。

不得依赖 DisplayEngine、HTTP filters、MinIO 或专用图数据库客户端。

## 7. 错误、并发与幂等

- 所有 point-read/update，以及独立 retention purge 的 filter 都包含 TenantId。
- create 唯一冲突按 index name 稳定映射：endpoint key 为 `ConnectionAlreadyExists`，cardinality/membership slot 为 `CardinalityConflict`，source draft 为 `DraftAlreadyApproved`；不能统一吞成内部错误。
- replace/state transition 使用 version CAS；冲突不覆盖。
- TrustGateway/recovery 通过 `source_operation_id`、`approval_operation_id`、plan hash 或 `last_event_sequence` 保证同一正式操作重复执行不会重复创建或重复迁移状态。
- concrete adapter 构造器必须接收 `Arc<AuthorizedReadVerifier>`、`Arc<ProjectionCapabilityVerifier>`、`Arc<dyn Clock>` 与 `MongoContext::strong_after_operation()` opaque profile；不得接收 ProjectionCapabilityIssuer。`get_context_membership` 从实际 `(tenant, scope, entity)` key构造 exact permission resource与action，使用adapter clock核验read capability的tenant/target/expiry。普通point read同理，不能从capability取tenant后查询caller提供的裸ID。
- independent insert 必须消费 `IndependentConnectionSnapshot` 并再次拒绝 `source_draft_id`；non-approval draft change 必须拒绝 Approved、approved connection ID 和 approval operation ID。
- Draft approval 在 OperationStore 已持久化 outer encrypted plan 后按以下 portable saga 执行：以 expected revision 把 Draft 从 Proposed/no-approval-marker CAS 为 Proposed/`approval_write_state=committing` 并写 operation/edge/plan hash（先抢占，reject/expire 此后失败）→ 插入 `write_visibility=prepared` Edge → Draft status CAS 为 Approved → Edge CAS 为 visible → Draft marker CAS 为 committed。每一步验证 operation equality 和 outer plan hash。
- prepared Edge 永不进入普通邻接查询。Draft 在 committing 窗口通过 API 映射为 approval operation in progress，不伪装成已完成 receipt。`recover_draft_approval` 只接受 `AuthorizedRecoveryStep<ConnectionApprovalRecovery>`：adapter 先用自身 clock 验证 operation/Draft target、outer plan hash、`connection_draft.approval.commit.v1` payload fingerprint 与 lease，再从 wrapper 读取 approval payload/plan hash并重入上述步骤；不存在裸 capability overload。
- `get_draft/list_drafts` 将 `committing` 映射为 `DraftReadResult::ApprovalInProgress`，将 `manual_review` 映射为只含稳定 reason code 的 `DraftReadResult::ApprovalManualReview`，其他记录映射 Ready；adapter marker 和内部诊断不直接泄露为 wire field。
- recovery 只有在验证原 operation lease、intent、command hash 和 outer plan hash 后才能把 `committing` 转为 `manual_review`。该状态冻结普通 approve/reject/expire。自动恢复和普通 API 都不得把 visible Edge 回滚为 prepared/不存在；只能使用同 operation/plan 向前完成。MVP adapter 不实现 manual-repair mapping，也不接受临时 evidence/capability；未来若增加 admin saga，必须先更新 core port、operation recovery 与 crash matrix ADR。若 Edge 已 visible，只能完成原 approval，随后通过独立 deprecate/revoke operation撤销业务关系。
- state-change wrapper 的 adapter filter 同时匹配所有 immutable provenance/constraint/key/slot/generation 字段；source draft 独立 insert 时必须完全省略 BSON 字段，不能写 `null`。
- 部署支持 transaction 时可合并步骤，但 portable marker、唯一键和 recovery plan 仍是正确性基线；只有 Edge visible 且 Draft committed 后 Gateway 才记录 committed result。
- 普通邻接查询只返回已完成正式状态的 Edge；任何用于 portable approval saga 的 prepared marker 都是 adapter-private，不能映射为领域/API 状态。
- 普通 DELETE 已固定为 deprecate/revoke state transition：adapter 使用 version CAS 保留 Edge、source operation 和审计关联，不执行物理删除。物理 purge 只属于独立 retention/legal-policy/tenant-teardown 流程，不能由 Graph DELETE 或普通 service 触发。
- 不使用跨 Connection 的多文档 transaction 作为正确性要求。
- 分页 cursor 包含稳定排序键和最后一个 connection/membership ID，避免邻接变化造成无限重复。
- membership projection 先比较 `generation`，再比较 sequence。adapter先取自身clock的now，用注入的 `ProjectionCapabilityVerifier` exact-verify capability 的 source operation/tenant/Connection target/stream/sequence 与由 change重建的source descriptor，并验证 generation 与 committed Context Edge payload/change/snapshot/membership 相等；destination tenant/projection ID/kind/subject 必须等于从实际 `(tenant, context_scope_id, entity_id)` 确定性派生的descriptor。继续消费基础 `ProjectionWriteCapability`，不创建/接受专用 membership capability，也不调用 capability自验证方法。
- 对同一 projection key：无记录时只接受 generation 1；incoming generation 小于 current 返回 `IgnoredOlder`；相等时 source connection/stream 必须相同，再按 `source_sequence` 做 per-stream `upsert_if_newer`；更大 generation 只接受 committed Context Edge 的 Upsert并整体替换旧 tombstone。Remove filter 必须同时匹配 current generation、source connection、source stream 且 sequence 更旧，只写同 generation inactive tombstone，不做裸物理 delete。这样旧 generation 的 Upsert/Remove 即使在新 stream 之后重放，也永远不能覆盖新 active/tombstone；同 generation 换 source 是 `ProjectionSourceMismatch`，不是 last-write-wins。
- `upsert_membership_projection` 与其它 required graph projection使用 `writeConcern=majority+journal`；只有该写成功后 worker才能ack barrier，OperationStore随后以同等profile写Completed。`get_status` 观察Completed以及 `get_connection/get_context_membership/list_context_members/list_entity_contexts` 等normal read统一使用 `readPreference=primary, readConcern=majority`；这些方法不得覆盖为secondary/local，也不得被进程cache短路。由同一primary上的durable先后顺序，等待Completed后的normal list/read构成MVP read-your-write。若部署无法提供profile，readiness失败；stale-tolerant optional projection必须使用不同显式接口。
- `list_context_members/list_entity_contexts` 还无条件追加 `state=Active` 并使用含 state 的索引；caller 的 query type 没有 state 参数。`get_context_membership` 是供 core add/remove/recovery 使用的 point read，可以返回 inactive tombstone。add response 不以该 projection 立即存在为成功条件。

## 8. 非目标

- 不求值 permission policy、关系类型或治理规则；但必须验证 AuthorizedQuery 并应用其中 tenant/query fingerprint/coarse constraints。
- 不生成 ConnectionDraft 的 AI 建议；本 adapter 只持久化已由 GraphService 验证的 draft。
- 不维护内存 GraphIndex。
- 不实现任意深度图查询语言。
- 不把 ContextMembership 自动等同于普通 Connection。

## 9. TODO / 待 review

- 定义 retention/legal-policy/tenant-teardown 下物理 purge 的独立运维接口；普通 DELETE 已固定为 deprecate/revoke。
- Draft expiration/retention、approval 后是否保留完整 payload，以及敏感 evidence 加密。
- 用真实高出度节点压测分页和双向索引成本。
- 明确 GraphFilter 的第一版白名单，避免 adapter 演变成 Mongo query passthrough。
- 明确未来 GraphIndex/专用图数据库如何由相同 TrustEvent 构建，不改变 core graph semantics。
