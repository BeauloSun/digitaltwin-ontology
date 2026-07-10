# Connection 领域模型

> 对应未来文件：`backend/src/domain/connection.rs`

## 职责

定义强类型关系的类型层和实例层，并将自然语言/AI 推断保持在候选层。Connection 独立于 Entity 生命周期和存储，GraphService 负责组合验证。

## 数据结构与不变量

```rust
pub struct ConnectionType {
    tenant_id: TenantId,
    id: ConnectionTypeId,
    name: String,
    category: EdgeCategory,
    source_topic: TopicSelector,
    target_topic: TopicSelector,
    direction: Direction,
    cardinality: Cardinality,
    status: DefinitionStatus,
    revision: Revision,
}

pub struct ConnectionEdge {
    tenant_id: TenantId,
    id: ConnectionId,
    source: EntityId,
    connection_type_id: ConnectionTypeId,
    constraint_basis: ConnectionConstraintBasis,
    target: EntityId,
    context_scope_id: Option<ContextScopeId>,
    endpoint_key: ConnectionEndpointKey,
    cardinality_slot_keys: BTreeSet<CardinalitySlotKey>,
    context_membership_generation: Option<MembershipGeneration>,
    state: ConnectionState,
    source_kind: EdgeSource,
    properties: BTreeMap<PropertyId, PropertyValue>,
    confidence_basis_points: Option<u16>,
    source_draft_id: Option<ConnectionDraftId>,
    source_operation_id: OperationId,
    version: Revision,
}

pub struct ConnectionDraft {
    tenant_id: TenantId,
    id: ConnectionDraftId,
    source: EntityId,
    target: EntityId,
    natural_language_relation: String,
    suggested_type: Option<ConnectionTypeId>,
    evidence_refs: Vec<EvidenceRef>,
    proposal_source: ProposalSource,
    status: DraftStatus,
    approved_connection_id: Option<ConnectionId>,
    approval_operation_id: Option<OperationId>,
    source_operation_id: OperationId,
    created_at: Timestamp,
    created_by: ActorId,
    expires_at: Option<Timestamp>,
    revision: Revision,
}

pub enum EdgeCategory { Context, Semantic, Operational, Inferred }

pub struct Cardinality {
    max_targets_per_source: EndpointMultiplicity,
    max_sources_per_target: EndpointMultiplicity,
}

pub enum EndpointMultiplicity { One, Many }

/// 创建时所读 ConnectionType 的不可变约束快照，供 Store 重算 key/slot。
pub struct ConnectionConstraintBasis {
    connection_type_revision: Revision,
    direction: Direction,
    cardinality: Cardinality,
}

/// 已把 direction、type 与 scope 编入 key；Mongo 只比较该稳定值。
pub struct ConnectionEndpointKey(String);

/// 一个 edge 可占用多个 slot；每个 slot 都是可建立唯一索引的稳定值。
pub struct CardinalitySlotKey(String);

pub enum CardinalitySlotBasis {
    DirectedSource { connection_type_id: ConnectionTypeId,
                     scope: ScopeDiscriminator, source: EntityId },
    DirectedTarget { connection_type_id: ConnectionTypeId,
                     scope: ScopeDiscriminator, target: EntityId },
    UndirectedEndpoint { connection_type_id: ConnectionTypeId,
                         scope: ScopeDiscriminator, endpoint: EntityId },
    ContextMembership { context_scope_id: ContextScopeId, member: EntityId },
}

pub struct ConnectionApproval {
    approved_draft: ConnectionDraft,
    edge: ConnectionEdge,
}

pub struct IndependentConnection(ConnectionEdge);
pub struct NonApprovalDraftChange(ConnectionDraft);
```

- 正式 edge 必须有已激活的 ConnectionType、两个存在且可访问的 endpoint，以及 TrustEvent。
- endpoint、edge/type 必须在同一 tenant。
- ConnectionDraft 不能被读取路径当作正式事实。
- Draft 仍是受权限、租户、幂等和审计约束的持久对象；approval/rejection 使用 revision CAS，过期 draft 不能批准。
- 一个 Draft 至多产生一个正式 Edge；由 `(tenant_id, source_draft_id)` 唯一性仲裁，批准后的 Draft 保存该 `approved_connection_id` 与 operation ID。
- Edge 保存创建时 active ConnectionType 的 `ConnectionConstraintBasis`；builder 必须验证其 revision/direction/cardinality 与读取到的 type snapshot 一致。以后 type definition 变更不静默重写旧 Edge，adapter 也无需联接 Metadata 就能重算 key/slot。
- `ConnectionEndpointKey` 的输入固定为 `(connection_type_id, scope_discriminator, endpoints)`：directed 保留 `(source, target)`；undirected 按 EntityId canonical bytes 排成 `(min, max)`。同 tenant 下 active key 唯一，因而 directed/undirected 都不能靠交换端点制造重复 Edge。
- key 不是字符串拼接：`ConnectionEndpointKey = base64url(CanonicalKeyCodecV1::encode("manju.connection-endpoint/v1", (type, scope, direction, endpoint_a, endpoint_b)))`；`CardinalitySlotKey` 对 `CardinalitySlotBasis` 使用独立 domain `"manju.connection-slot/v1"` 做同样的 length-prefixed canonical encoding。tenant 不进入编码，因为所有唯一索引第一列已经是 tenant；任何 codec/schema 变更必须升版本并配 migration，不能静默改变既有 key。
- `scope_discriminator` 为 `context_scope_id` 或稳定的 `global` 哨兵；同一 Context 关系不会和其他 scope 的关系误冲突。
- cardinality 不做“先查后写”。当 `max_targets_per_source=One` 时产生 source slot；当 `max_sources_per_target=One` 时产生 target slot。undirected type 的两个 multiplicity 必须相同；`One/One` 为两个端点产生同角色 slot。每个 Context Edge 还必须产生与 type 无关的 `(scope, member)` membership slot，保证同一 active membership 只有一个 source Edge。
- `Many/Many` 不产生端点 cardinality slot，但仍受 endpoint key 去重。MVP 不支持有限 `N > 1`；未来必须新增显式计数仲裁模型，不能把它近似成查询后计数。
- Store 对 active Edge 的 endpoint key 与每个 cardinality slot 建立 partial unique index；prepared approval Edge 仍占用 slot，deprecated/revoked 后退出 partial filter。唯一索引是并发仲裁者，领域预检查只用于返回友好错误。
- context edge 可多，semantic edge 应显式、强类型；禁止自动生成大量 `RELATED_TO`。
- `EdgeCategory::Context` 必须携带 `context_scope_id`、`context_membership_generation` 和 membership slot，且 target 必须是该 scope 的 Hub Entity；其他 edge 不携带 scope/generation。
- Context membership 首次添加使用 generation 1；re-add 只有在 inactive membership tombstone 可读、其 source identity 与 point-read 到的旧 Edge 一致，且该 Edge 已 deprecated/revoked 时，才能使用 `previous + 1`。tombstone 已证明对应 remove projection 持久化完成，因此不额外依赖旧 operation status；active membership 上再次 add 是冲突，不分配新 generation。

## 接口伪代码

```rust
impl ConnectionEdge {
    pub(crate) fn create(cmd: CreateConnection,
                         ty: &ConnectionType,
                         source: &Entity,
                         target: &Entity,
                         intent: &RecordedIntent) -> Result<IndependentConnection, ConnectionError>;
    pub(crate) fn deprecate(&self,
                            expected: Revision,
                            intent: &RecordedIntent) -> Result<ConnectionChanged, ConnectionError>;
    pub(crate) fn revoke(&self,
                         expected: Revision,
                         intent: &RecordedIntent) -> Result<ConnectionChanged, ConnectionError>;
}

impl ConnectionDraft {
    pub(crate) fn create(cmd: CreateConnectionDraft,
                         intent: &RecordedIntent) -> Result<Self, ConnectionError>;
    pub(crate) fn approve(self, expected: Revision,
                          ty: &ConnectionType,
                          endpoints: (&Entity, &Entity),
                          intent: &RecordedIntent) -> Result<ConnectionApproval, ConnectionError>;
    pub(crate) fn reject(self, expected: Revision,
                         intent: &RecordedIntent) -> Result<NonApprovalDraftChange, ConnectionError>;
    pub(crate) fn expire(self, expected: Revision,
                         intent: &RecordedIntent) -> Result<NonApprovalDraftChange, ConnectionError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| ConnectionType/Edge/Draft 的只读类型 | `pub` | Store、查询和 API 映射使用 |
| edge/draft command | `pub` | GraphService 输入 |
| create/approve/deprecate/revoke | `pub(crate)` | 仅 GraphService 调用 |
| provenance、trust、version 字段写入 | private | 防止绕过可信流程 |

## 依赖允许与禁止

允许依赖 IDs、PropertyValue、Entity 的只读 endpoint、Context 的 `MembershipGeneration` 值类型、RecordedIntent。禁止依赖 ContextMembership/ContextScope 行为、StorageRegistry、数据库查询语法、HTTP、Display；ConnectionType 不负责读取 endpoint。

## 读写流程与并发

GraphService 在授权后并行读取 source、target 和 ConnectionType，全部成功后校验方向/cardinality/governance，再产生可信事件并通过 GraphStore CAS/唯一约束写入。`try_join!` 可用于三个独立读取；检查 cardinality 与 insert 必须由唯一索引或原子条件保证，不能只做先查后写。

Draft approval 的纯领域结果必须同时包含 revision 增加、状态为 Approved 且保存 edge ID 的 Draft，以及带 `source_draft_id` 的 Edge，并满足 `draft.approval_operation_id == edge.source_operation_id == intent.operation_id`。`approve` 首先验证传入 expected revision、当前状态、expiry、endpoint 和 type；它不写 Store。独立创建只返回字段私有的 `IndependentConnection`（保证 source draft 为空），reject/expire 只返回 `NonApprovalDraftChange`（保证不会写 Approved/approval fields），从类型上阻断通用 Store 绕过审批入口。GraphStore 以一个 operation 提交 approval 两个 snapshots；无跨文档 transaction 时 API 不返回成功 receipt，recovery 按 plan/operation/source draft marker 补齐。

`deprecate(&self, ...)` 与 `revoke(&self, ...)` 都是检查当前快照的纯状态迁移：校验 expected revision、当前状态允许迁移、intent tenant/target 一致，并只复制 immutable fields、更新 state/version/audit time。它们不消费 `self`，因此调用方不能用“构造一个替代 Edge”绕过当前状态检查；重复同 operation 由 Store/Gateway 幂等，其他 stale revision 返回 version conflict。普通删除基线已经固定为这两个 tombstone transition，领域层不存在硬删除方法。

创建 Edge 时领域同时派生 `ConnectionEndpointKey` 与完整 `cardinality_slot_keys`；adapter 必须重新计算并逐项比对 snapshot，不能信任 caller 提供的字符串。预检查和 `try_join!` 不提供并发保证，最终由 active partial unique indexes 原子决定胜者。

## 非目标

- 不把 adjacency 嵌入 Entity 或 StorageRegistry。
- 不承担无限深图查询。
- 不把 AI 建议直接写成 verified edge。
- 不依赖专用图数据库能力。

## TODO

- 明确 inferred edge 是否持久化及过期策略。
- 连接属性是否需要独立 schema definition。
- Draft retention、evidence schema、AI proposal source 与 approval reason。
