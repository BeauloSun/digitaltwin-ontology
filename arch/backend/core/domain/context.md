# Context Scope 领域模型

> 对应未来文件：`backend/src/domain/context.rs`

## 职责

表达 Context-first Graph 的局部网络范围。Context Hub 是普通 Entity 加能力标记，ContextScope 是以该 Entity 为锚点的范围；成员关系不构造严格父子树。

## 数据结构与不变量

```rust
pub struct ContextScope {
    tenant_id: TenantId,
    id: ContextScopeId,
    hub_entity_id: EntityId,
    name: String,
    allowed_member_topic_ids: BTreeSet<TopicId>,
    default_connection_type_id: ConnectionTypeId,
    permission_scope_id: Option<PermissionScopeId>,
    max_default_depth: u8,
    max_default_members: u32,
    revision: Revision,
}

pub struct ContextMembership {
    tenant_id: TenantId,
    id: ContextMembershipId,
    entity_id: EntityId,
    context_scope_id: ContextScopeId,
    hub_entity_id: EntityId,
    generation: MembershipGeneration,
    source: MembershipSourceIdentity,
    source_sequence: EventSequence,
    membership_type: MembershipType,
    state: MembershipState,
    source_operation_id: OperationId,
    revision: Revision,
}

/// 单调递增、以 `(tenant, scope, entity)` 为边界；0 非法。
pub struct MembershipGeneration(u64);

/// 一代 membership 只属于一条 Connection event stream。
pub struct MembershipSourceIdentity {
    connection_id: ConnectionId,
    stream_id: EventStreamId,
}

pub struct MembershipProjectionSource {
    identity: MembershipSourceIdentity,
    generation: MembershipGeneration,
    sequence: EventSequence,
    operation_id: OperationId,
}
```

- Hub Entity、Scope、Membership 和 member 在同一 tenant。
- Hub 必须存在且具备 `ContextHubCapability`。
- 一个 Entity 可属于多个 ContextScope；禁止假设唯一 parent。
- 同一 active `(tenant, scope, entity)` membership 唯一；public list query 固定只返回 `MembershipState::Active`，caller 不能选择包含 tombstone。
- `ContextMembershipId` 由 `(tenant, scope, entity)` 确定性派生并跨 generation 保持稳定；re-add 替换同一 projection document 的 generation/source，而不是创建第二个 membership key。
- 默认遍历深度/成员数必须有硬上限。
- Permission 可从 ContextScope 继承，但敏感 Entity/Property/Resource 可覆盖。
- MVP 推荐正式 `IN_CONTEXT` ConnectionEdge 为源事实，ContextMembership 是按 scope 查询的可重建投影；不能通过普通 service 单独写出一个没有 source connection 的 membership。
- generation 以 `(tenant, scope, entity)` 为边界：首次 active membership 为 1；remove 保留同 generation 的 inactive tombstone。re-add 只在 tombstone 已持久化，且其 source connection ID 对应的 Edge 已是 deprecated/revoked时生成 `previous + 1`；checkpoint 已在 tombstone写入时验证，不依赖另一次 operation status读取。re-add 使用新 Connection、新 stream 和新 generation，不能复用旧 source identity。
- 同 generation 的 projection 只接受完全相同的 `(connection_id, stream_id)`，再按 `source_sequence` 做 `upsert_if_newer`；source identity 不同是完整性错误。较小 generation 的旧 stream replay 一律 `IgnoredOlder`，不得覆盖较新 active/tombstone；较大 generation 可以替换较小 generation，之后旧 Upsert/Remove 都失效。
- generation 同时持久化在 source Context Edge 与 membership projection。projector 不自行“当前值 + 1”；GraphService 在读取已持久化的 inactive tombstone并确认source Edge non-active后，把下一代写入可信Edge，Store的active membership slot/endpoint unique index原子仲裁并发re-add。

## 接口伪代码

```rust
impl ContextScope {
    pub(crate) fn create(cmd: CreateContextScope,
                         hub: &Entity,
                         intent: &RecordedIntent) -> Result<Self, ContextError>;
    pub(crate) fn validate_member(&self, entity: &Entity) -> Result<(), ContextError>;
}

impl ContextMembership {
    pub(crate) fn project(scope: &ContextScope,
                          edge: &ConnectionEdge,
                          source: MembershipProjectionSource)
        -> Result<Self, ContextError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| Scope/Membership 只读数据 | `pub` | GraphStore、查询、Display 使用 |
| create/change 命令 | `pub` | GraphService 用例输入 |
| 创建、停用 mutation | `pub(crate)` | 仅授权后的 GraphService 使用 |
| 成员集合缓存 | private/不存在 | 权威成员来自 GraphStore |

## 依赖允许与禁止

允许依赖 Entity 只读视图、ConnectionType ID、作为 projection 输入的 ConnectionEdge 只读视图、PermissionScope ID、RecordedIntent。禁止依赖 Connection mutation、Display projection、Mongo aggregation、StorageRegistry；ContextScope 不能变成第二套 Entity 系统。

## 读写流程与并发

创建 Project 等 Hub 时，EntityService 可在同一可信 operation 中请求 GraphService 创建 Scope。添加成员前读取 scope/member并授权；若 key 从未出现则使用 generation 1，若已有 inactive tombstone则读取同一 source Connection并确认 non-active state后使用 generation + 1，若仍 active或 identity失配则返回冲突/完整性错误。GraphService 创建指向 Hub且携带 scope ID/generation 的正式 Context Edge；active endpoint/membership slot unique index原子仲裁并发创建，projector再幂等生成 membership。

remove 不删除 projection document，而是由同 generation/source stream 的 committed Edge state event写 inactive tombstone。默认 Context members / Entity contexts 列表都由 port 强制 `state=Active`；只有 core 内部的 point read 可读取 tombstone，以计算下一代和处理恢复。

membership 是异步投影，因此 Edge mutation committed并不表示列表已变化。add/remove返回operation + source Edge + projection barrier；在该operation为`Projecting`时读取仍允许看到旧列表。projector持久化本generation/sequence后必须用同一source+destination capability durable ack operation barrier，最后一个barrier清除才可进入`Completed`；客户端等待该状态后进行同tenant的正常读，即获得这次写的read-your-write。读取Hub上下文时先列active membership projection，再按有界批次读取Entity，并只展开高价值semantic edge；所有结果再次做权限过滤。

## 非目标

- 不表示组织树或文件目录树。
- 不因为同属 Context 自动生成成员间正式关系。
- 不负责 AI 总结或页面布局。

## TODO

- Context Hub capability 的最小表达方式。
- Scope 权限继承、override 和跨 scope 冲突规则。
- 大 Scope 的分页、排序和 projection 策略。
- 创建 Hub 与 Scope 的失败恢复/幂等边界。
