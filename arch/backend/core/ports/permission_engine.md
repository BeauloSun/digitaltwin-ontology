# Permission Engine Port

> 对应未来文件：`backend/src/ports/permission_engine.rs`

## 职责

把经过认证的 ActorContext 与资源/操作请求转换为可解释 PermissionDecision，并在允许时签发短期 AuthorizationProof；同时提供列表、字段和图上下文过滤能力。

## 数据结构与不变量

```rust
pub struct AuthorizationResult {
    pub decision: PermissionDecision,
    pub proof: Option<AuthorizationProof>,
}

pub struct FilterRequest<T> {
    tenant_id: TenantId,
    actor: ActorContext,
    candidates: Vec<T>,
    action: PermissionAction,
}

pub struct Filtered<T> {
    allowed: Vec<T>,
    redacted_count: u32,
    obligations: Vec<Obligation>,
}

pub struct QueryPermissionRequest<Q> {
    actor: ActorContext,
    action: PermissionAction,
    query: Q,
    requested_budget: QueryBudget,
}

pub struct EntityResourceBindingCandidate {
    tenant_id: TenantId,
    entity_id: EntityId,
    binding_id: ResourceBindingId,
    resource_id: ResourceId,
    role: BindingRole,
    policy_id: Option<PolicyId>,
    binding_revision: Revision,
}

pub struct EntityResourceBatchPermissionRequest {
    actor: ActorContext,
    tenant_id: TenantId,
    entity_id: EntityId,
    candidates: BoundedVec<EntityResourceBindingCandidate>,
    requested_budget: QueryBudget,
}

pub struct ResourceReadObligations {
    metadata_visibility: ResourceMetadataVisibility,
    redacted_field_ids: BTreeSet<ResourceMetadataFieldId>,
}

pub struct AuthorizedEntityResourceBatch {
    query: Option<AuthorizedQuery<ResourceBatchQuery>>,
    obligations_by_binding: BTreeMap<ResourceBindingId, ResourceReadObligations>,
    redacted_count: u32,
}

impl EntityResourceBindingCandidate {
    pub(crate) fn from_binding(snapshot: &ResourceBindingSnapshot)
        -> Result<Self, PermissionEngineError>;
}

impl EntityResourceBatchPermissionRequest {
    pub(crate) fn new(
        actor: ActorContext,
        tenant: TenantId,
        entity: EntityId,
        candidates: BoundedVec<EntityResourceBindingCandidate>,
        requested_budget: QueryBudget,
    ) -> Result<Self, PermissionEngineError>;
}

impl AuthorizedEntityResourceBatch {
    pub(crate) fn into_parts(self) -> (
        Option<AuthorizedQuery<ResourceBatchQuery>>,
        BTreeMap<ResourceBindingId, ResourceReadObligations>,
        u32,
    );
}

impl ResourceReadObligations {
    pub(crate) fn metadata_visibility(&self) -> &ResourceMetadataVisibility;
    pub(crate) fn redacted_field_ids(&self) -> &BTreeSet<ResourceMetadataFieldId>;
}
```

- only Allow decision 可产生 proof。
- proof 与 request fingerprint、tenant、actor、policy revision、expiry 绑定。
- batch filter 不能跨 tenant；输出顺序保持稳定。
- denied 对象默认表现为 not-found，除非调用者有审计权限。
- adapter/实现不能把数据库 policy document 暴露给 service。
- Entity Resource batch 的 candidates 必须来自同一页、同 tenant/entity 的 active Binding snapshots。PermissionEngine 一次性筛选 candidate，按允许的 distinct ResourceId 签发 exact query，并按 BindingId 返回字段 obligations；不同 Binding 指向同一 Resource 时可以有不同 metadata mask。
- `AuthorizedEntityResourceBatch.query` 只能包含 `obligations_by_binding` 引用的去重 ResourceId，数量不得超过 binding page 和 clamped budget；它在全部 candidates 被拒绝时为 None，且仅在 obligations map 为空时允许为 None。denied candidate 不进入 query；service 按原 Binding page 顺序跳过它，而不是逐项重新 authorize。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait PermissionEngine: Send + Sync {
    async fn authorize(&self, request: PermissionRequest)
        -> Result<AuthorizationResult, PermissionEngineError>;
    async fn filter_entities(&self, request: FilterRequest<EntitySummary>)
        -> Result<Filtered<EntitySummary>, PermissionEngineError>;
    async fn filter_connections(&self, request: FilterRequest<ConnectionSummary>)
        -> Result<Filtered<ConnectionSummary>, PermissionEngineError>;
    async fn filter_properties(&self, request: PropertyFilterRequest)
        -> Result<Filtered<PropertyFact>, PermissionEngineError>;
    async fn authorize_entity_query(&self, request: QueryPermissionRequest<EntityQuery>)
        -> Result<AuthorizedQuery<EntityQuery>, PermissionEngineError>;
    async fn authorize_adjacency_query(&self, request: QueryPermissionRequest<AdjacencyQuery>)
        -> Result<AuthorizedQuery<AdjacencyQuery>, PermissionEngineError>;
    async fn authorize_resource_binding_query(&self,
        request: QueryPermissionRequest<ResourceBindingQuery>)
        -> Result<AuthorizedQuery<ResourceBindingQuery>, PermissionEngineError>;
    async fn authorize_entity_resource_batch(&self,
        request: EntityResourceBatchPermissionRequest)
        -> Result<AuthorizedEntityResourceBatch, PermissionEngineError>;
    async fn authorize_connection_draft_query(&self,
        request: QueryPermissionRequest<ConnectionDraftQuery>)
        -> Result<AuthorizedQuery<ConnectionDraftQuery>, PermissionEngineError>;
    async fn authorize_context_member_query(&self,
        request: QueryPermissionRequest<ContextMemberQuery>)
        -> Result<AuthorizedQuery<ContextMemberQuery>, PermissionEngineError>;
    async fn authorize_entity_context_query(&self,
        request: QueryPermissionRequest<EntityContextQuery>)
        -> Result<AuthorizedQuery<EntityContextQuery>, PermissionEngineError>;
    async fn authorize_metadata_query(&self, request: QueryPermissionRequest<MetadataQuery>)
        -> Result<AuthorizedQuery<MetadataQuery>, PermissionEngineError>;
    async fn authorize_registry_topic_query(&self,
        request: QueryPermissionRequest<RegistryTopicQuery>)
        -> Result<AuthorizedQuery<RegistryTopicQuery>, PermissionEngineError>;
    async fn authorize_search_query(&self,
        request: QueryPermissionRequest<SearchProjectionQuery>)
        -> Result<AuthorizedQuery<SearchProjectionQuery>, PermissionEngineError>;
    async fn authorize_event_subscription(&self,
        request: QueryPermissionRequest<EventSubscription>)
        -> Result<AuthorizedQuery<EventSubscription>, PermissionEngineError>;
    async fn authorize_event_stream_query(&self,
        request: QueryPermissionRequest<EventReadQuery>)
        -> Result<AuthorizedQuery<EventReadQuery>, PermissionEngineError>;
    async fn authorize_target_event_query(&self,
        request: QueryPermissionRequest<TargetEventQuery>)
        -> Result<AuthorizedQuery<TargetEventQuery>, PermissionEngineError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait、request/result/error | `pub` | services 调用、实现可替换 |
| proof signer/verification material | implementation private | 禁止伪造 |
| compiled policy/cache | implementation private | 不成为核心合约 |
| test-only allow-all engine | `cfg(test)` only | 生产不得启用 |

## 依赖允许与禁止

允许依赖 permission domain、Resource 的受限 Binding snapshot/metadata field visibility、其他受限 summary 类型和 IDs。禁止依赖 ObjectLocator、HTTP token/JWT、Mongo/BSON、固定 Role enum；认证由 driving adapter 完成。

## 读写流程与并发

每个用户发起的 Store 操作前必须 authorize；批量/图读取由 PermissionEngine 把 typed query 与粗过滤 scope 绑定为 `AuthorizedQuery`，Store 应用 tenant/scope 约束，service 对候选结果应用同一次 batch decision 返回的字段/edge obligations。Entity Resource list 使用 `authorize_entity_resource_batch`，禁止循环调用单资源 authorize。图的每一层 expansion 都需要新的或明确覆盖该层的 AuthorizedQuery。独立子资源授权可有界并行，但必须有批量接口避免 N+1。policy revision 作为 cache/proof 失效键；超时或 engine 不可用默认 fail closed。

## 非目标

- 不负责身份认证、登录、session 存储。
- 不执行业务 mutation 或写 TrustEvent。
- 不允许 API 层自己构造 allow decision。

## TODO

- MVP PermissionEngine 是内存规则、Mongo metadata 还是外部 provider。
- 内部 policy metadata 读取的 privileged channel 和审计。
- proof 签名/capability 的进程边界。
- RBAC/ABAC/row/property/graph rule 的优先级。
- decision cache、撤销与 fail-closed 行为测试。
