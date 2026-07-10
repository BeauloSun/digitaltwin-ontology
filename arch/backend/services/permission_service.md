# `backend/src/services/permission_service.rs`

> 对应未来文件：`backend/src/services/permission_service.rs`
> 状态：架构草案；实现 `PermissionEngine` port 的默认可配置 RBAC + ABAC evaluator。

## 职责

- 加载 Role、Permission、Policy 和 actor assignment 定义。
- 对单资源、批量候选、字段、edge 和 resource 计算 decision。
- 签发短期、绑定资源指纹和 policy revision 的 AuthorizationProof。
- 把每一种 Store typed query 签发为同类型 `AuthorizedQuery<Q>`；不允许用一种 query proof 调用另一 Store query。
- 执行 obligation，例如字段遮蔽、graph depth 收紧和审批要求。
- 实现 `RuntimePublishCapabilityIssuer`，只为已验证 operation outbox 或当前 AI session 签发 tenant/subject/type-scoped publish capability。

## 数据结构

```rust
pub(crate) struct PermissionService<M, C, S> {
    metadata: Arc<M>,
    assignments: Arc<S>,
    cache: Arc<C>,
    proof_signer: ProofSigner,
    query_issuer: QueryIssuer,
}

pub struct PolicyEvaluationContext {
    actor_attributes: AttributeBag,
    resource_attributes: AttributeBag,
    environment: EnvironmentAttributes,
}
```

Role/Permission 名称是数据，不写成 Rust 业务 enum。`PermissionAction` 只表示内核稳定操作类别。

## 接口

实现 `ports/permission_engine.rs`：

```rust
async fn authorize(&self, request: PermissionRequest)
    -> Result<AuthorizationResult, PermissionEngineError>;
async fn filter_entities(&self, request: FilterRequest<EntitySummary>)
    -> Result<Filtered<EntitySummary>, PermissionEngineError>;
async fn filter_connections(&self, request: FilterRequest<ConnectionSummary>)
    -> Result<Filtered<ConnectionSummary>, PermissionEngineError>;
async fn filter_properties(&self, request: PropertyFilterRequest)
    -> Result<Filtered<PropertyFact>, PermissionEngineError>;

// 每个返回类型必须与消费它的 Store query 类型精确一致：
authorize_entity_query(...) -> AuthorizedQuery<EntityQuery>;
authorize_adjacency_query(...) -> AuthorizedQuery<AdjacencyQuery>;
authorize_connection_draft_query(...) -> AuthorizedQuery<ConnectionDraftQuery>;
authorize_context_member_query(...) -> AuthorizedQuery<ContextMemberQuery>;
authorize_entity_context_query(...) -> AuthorizedQuery<EntityContextQuery>;
authorize_resource_binding_query(...) -> AuthorizedQuery<ResourceBindingQuery>;
authorize_entity_resource_batch(EntityResourceBatchPermissionRequest)
    -> AuthorizedEntityResourceBatch;
authorize_metadata_query(...) -> AuthorizedQuery<MetadataQuery>;
authorize_registry_topic_query(...) -> AuthorizedQuery<RegistryTopicQuery>;
authorize_search_query(...) -> AuthorizedQuery<SearchProjectionQuery>;
authorize_event_subscription(...) -> AuthorizedQuery<EventSubscription>;
authorize_event_stream_query(...) -> AuthorizedQuery<EventReadQuery>;
authorize_target_event_query(...) -> AuthorizedQuery<TargetEventQuery>;
```

普通 query issuer 的输入统一为 `QueryPermissionRequest<Q>`；不存在可替换 query 的独立 proof 参数。Entity Resource 组合列表是显式例外：它接收同页 Binding candidates，一次产生 exact `AuthorizedQuery<ResourceBatchQuery>` 与按 BindingId 索引的 `ResourceReadObligations`，不能退化为逐 Resource authorize。

## 内部访问与递归问题

- Policy metadata 使用受限 `SystemReadCapability` 加载，不能调用普通业务 authorize 导致递归。
- 该 capability 只允许读取 permission namespace，不允许读取任意 Entity。
- cache key 包含 tenant、actor/assignment revision、policy revision、action 和 resource fingerprint。
- policy revision 或 assignment 变化使 cache/proof 失效。

## 可见性

- `PermissionService` 构造器为 `pub(crate)`，由 composition root 注入。
- `PermissionEngine` trait 方法通过 port 暴露给 service。
- evaluator AST、proof signer、system capability 和 cache 为 private。
- API/MCP 不能请求或接收 AuthorizationProof 原文。

## 依赖允许与禁止

允许依赖 Permission domain/engine port、受限 MetadataStore/system-read capability、canonical hash、clock 和 crypto authority。禁止依赖 HTTP raw credential/JWT parser、业务 Store concrete adapter、Mongo query、TrustGateway mutation 或前端可见性状态。

## 失败与安全

- evaluator、metadata 或 proof signer 不可用时 fail closed。
- deny 原因内部可解释，对外按泄露策略映射。
- batch filter 先数据库粗过滤，再逐项/字段精过滤；不能先返回后过滤。
- graph 每层 expansion 都重新应用预算和权限 obligation。

## 非目标

- 不认证密码/token；HTTP auth adapter 负责。
- 不执行业务 mutation 或写 TrustEvent。
- 不把前端隐藏按钮当作权限控制。

## TODO

1. Policy document/DSL schema、deny precedence 和继承。
2. assignment Store 是 MetadataStore 的一部分还是独立 port。
3. Proof 使用进程内 capability 还是签名结构。
4. 权限撤销对 SSE、cache 和长 operation 的最大延迟。
5. 管理员审计读取与普通 not-found 隐藏策略。
