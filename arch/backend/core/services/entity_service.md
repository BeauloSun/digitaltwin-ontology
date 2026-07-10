# Entity Service

> 对应未来文件：`backend/src/services/entity_service.rs`

## 职责

实现 Entity 创建、读取、属性更新、归档/恢复，以及 MVP 内建 Entity Action 的编排。它协调 Topic schema、Permission、Trust、StorageRegistry、EntityStore 和 ProjectionStore，但不把连接/资源装入 Entity 聚合。

## 数据结构与不变量

```rust
pub(crate) struct EntityService<M, E, P, W, R, V, L, O> {
    metadata: Arc<M>,
    entities: Arc<E>,
    permission: Arc<P>,
    trust_gateway: Arc<W>,
    registry: Arc<R>,
    projections: Arc<V>,
    storage_planner: Arc<L>,
    operations: Arc<O>,
}

pub struct CreateEntityRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    topic_id: TopicId,
    title: String,
    properties: PropertyInputBag,
    primary_context_scope_id: Option<ContextScopeId>,
    idempotency_key: IdempotencyKey,
}

pub struct UpdatePropertyRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    entity_id: EntityId,
    property_id: PropertyId,
    value: PropertyInput,
    expected_version: EntityVersion,
    idempotency_key: IdempotencyKey,
}

/// 可版本化 replay 的业务 payload；不包含 operation/trust wrapper。
pub struct EntityMutationView {
    entity: EntityView,
    version: EntityVersion,
}

pub type EntityMutationResult = OperationReceipt<EntityMutationView>;
pub type EntityMutationOutcome = ApplicationMutationOutcome<EntityMutationResult>;
pub type BuiltinActionResult = OperationReceipt<ActionResult>;
pub type BuiltinActionOutcome = ApplicationMutationOutcome<BuiltinActionResult>;

impl OperationResultCodec for EntityMutationView {
    const SCHEMA_VERSION: u32 = 1;
    fn encode_canonical(&self) -> Result<CanonicalBytes, TrustGatewayError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, TrustGatewayError>;
}

/// Domain 只定义业务 payload；Gateway replay codec glue 留在应用层。
impl OperationResultCodec for ActionResult {
    const SCHEMA_VERSION: u32 = 1;
    fn encode_canonical(&self) -> Result<CanonicalBytes, TrustGatewayError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, TrustGatewayError>;
}
```

- Actor tenant、request tenant、Topic/Entity tenant 必须一致。
- 创建/更新必须使用当时明确的 schema version；不能静默切到新 schema。
- provenance、FactKind、TrustEvent、actor/time 由 service 生成，客户端不可提交。
- calculated fact 不接受普通 update。
- Entity body 与 Registry pointer 的建立必须可恢复、幂等；任一失败不能留下不可解释正式状态。
- create recovery envelope 恰好包含 `entity.body.insert.v1 -> EntityInsertRecovery` 与 `entity.registry.insert.v1 -> StorageRegistryInsertRecovery` 两个 descriptor/payload；step target 都是同一 Entity，但 grant 互不通用。缺少、重复或额外 step 都是 plan integrity error。
- context membership 由 GraphService 管理，Entity 只可带创建用例的 context 意图。
- 正式 Entity/内建 Action mutation 在 Gateway 前只允许认证、目标级授权与 static canonicalization；Registry resolve、Entity/Topic/Action definition 读取、If-Match、active schema、governance、uniqueness 和所有领域 validation 都只能位于 `apply_after_intent`。
- `ApplicationMutationOutcome::Completed` 是唯一同步成功；`InProgress` 使用 durable winner 的统一 `OperationStatusView`，`Failed` 使用共享、字段非可选的 `OperationFailureView`。`Existing*` replay 不能重跑 storage planning、领域校验或 CAS。
- Entity 与 MVP 内建 Action 都不声明 domain post-commit marker；它们构造空 `domain_post_commit` 并把 `no_domain_post_commit` 交给 Gateway。跨 EntityStore/Registry 的 create 恢复发生在 result 前的 typed recovery plan，不借 post-commit marker 模拟分布式事务。

## 接口伪代码

```rust
impl<M, E, P, W, R, V, L, O> EntityService<M, E, P, W, R, V, L, O>
where M: MetadataStore, E: EntityStore, P: PermissionEngine,
      W: TrustOperationGateway, R: StorageRegistryAccess, V: ProjectionStore,
      L: StoragePlanner, O: OperationApplicationService {
    pub(crate) fn new(
        metadata: Arc<M>, entities: Arc<E>, permission: Arc<P>,
        trust_gateway: Arc<W>, registry: Arc<R>, projections: Arc<V>,
        storage_planner: Arc<L>, operations: Arc<O>,
    ) -> Self;
    pub async fn get(&self, query: GetEntity)
        -> Result<EntityView, EntityServiceError>;
    pub async fn create(&self, request: CreateEntityRequest)
        -> Result<EntityMutationOutcome, EntityServiceError>;
    pub async fn update_property(&self, request: UpdatePropertyRequest)
        -> Result<EntityMutationOutcome, EntityServiceError>;
    pub async fn archive(&self, request: ArchiveEntityRequest)
        -> Result<EntityMutationOutcome, EntityServiceError>;
    pub async fn run_builtin_action(&self, request: RunBuiltinEntityAction)
        -> Result<BuiltinActionOutcome, EntityServiceError>;
}
```

## HTTP composition facade

`pub(crate) trait EntityApplicationService: Send + Sync` 以 `fn -> impl Future<...> + Send` 镜像本文件全部 `pub` use case；generic concrete service 实现它，router 通过静态泛型组合，不把该 RPITIT trait 当作 `dyn`，也不使用缺失泛型参数的裸 service 类型。mutation facade 返回 `EntityMutationOutcome`/`BuiltinActionOutcome`，handler 不得把任何非 `Completed` variant 当作成功 payload。

对应的 `impl<M,E,P,W,R,V,L,O> EntityApplicationService for EntityService<M,E,P,W,R,V,L,O>` 逐项委托 inherent use case；所有 port 均使用返回 `Send` future 的异步 ABI。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| 用例 request/outcome/view/error | `pub` | REST/MCP adapter 映射边界；显式覆盖完成、处理中与失败 |
| concrete EntityService 与构造器 | `pub(crate)` | 只由 library bootstrap 组合，避免暴露 adapter 泛型 |
| trusted Fact/Entity mutation builder | `pub(crate)` | 供计算/Action 用例复用 |
| Store/Registry handles | private | handler 不能绕过用例 |
| physical StoragePointer | private result | 不进入 API |
| raw EntitySnapshot | `pub(crate)` | persistence/projector 使用 |

## 依赖允许与禁止

允许依赖 Topic/Entity/Action/Trust/Permission domain、TrustOperationGateway、只读 `OperationApplicationService` 和相关 ports。禁止依赖 raw TrustEventStore/OperationStore、GraphStore/ResourceStore（跨领域通过对应 service/use-case 协作）、Mongo、HTTP DTO；禁止将 `tokio::Mutex` 锁跨 await。

## 读写流程与并发

读取：authorize read → Registry resolve → 可并行读取 Topic 与 Entity snapshot → rehydrate/validate → 属性级 permission filter → EntityView。此流程是 query，不经过 mutation Gateway。

所有正式 mutation 的公共前缀固定为：

```text
authenticate + tenant binding
-> authorize requested Entity/Action target
-> static canonicalization (syntax/size/IDs/input/expected version as data)
-> TrustOperationGateway.execute(..., apply_after_intent, no_domain_post_commit)
-> Gateway reserve winner + durable intent
-> Acquired only: mutable reads/validation/planning/CAS
-> Gateway durable result/outbox
-> map Completed / InProgress / Failed
```

创建：Gateway 前不能读取 active Topic，也不能调用 StoragePlanner。`apply_after_intent` 取得 `AuthorizedWrite` 后才读取当前 active Topic/schema version、校验 required facts/uniqueness/governance并构造 Entity。随后以 durable operation identity 构造 `StorageAllocationIdentity(operation_id, entity_body_step, request_fingerprint)` → 读取 Gateway 暴露的 durable recovery decision；若尚无 decision 才调用 StoragePlanner → 用 winner 构造 `EntityInsertRecovery(location, snapshot)` 与 `StorageRegistryInsertRecovery(entry)` → 将两个 typed payload 插入 versioned `RecoveryPlanEnvelope`，由 `RecoveryPlanProtector::seal` 计算 step fingerprints/outer plan hash并加密 → 在任何 Entity/Registry side effect 前以 operation revision CAS 固化 plan → EntityStore insert + Registry register 只使用 envelope 中同一 payload的普通写形态。closure 最后返回 `AppliedMutation<EntityMutationView>`，声明 `EntityChanged`、所需 deterministic projection destinations、空 domain marker map与最小 outbox payload。并发 loser/`Existing*` 不进入 closure，不能重新读 schema或规划；recovery 才按 verified manifest 分别签 `AuthorizedRecoveryStep<EntityInsertRecovery>` 与 `AuthorizedRecoveryStep<StorageRegistryInsertRecovery>`。若指定 context，Entity operation 完成后启动独立、幂等的 Graph command，MVP 不假装跨 operation 原子。

更新/归档：Gateway 前只 canonicalize `entity_id`、property input 与 `expected_version`，不 resolve Registry。Acquired closure 内才执行 Registry resolve → Entity snapshot/其固定 schema version读取 → expected version、active schema/迁移规则、calculated fact、governance 与领域 validation → `EntityStore` CAS → checked `AppliedMutation<EntityMutationView>`。CAS conflict 作为 stable `Rejected` durable 失败，不自动覆盖；CAS 是否生效不确定时才进入 `Indeterminate`/recovery。

内建 Action：Gateway 前只认证、做目标级 action authorization并 canonicalize action ID/target/input/expected version。Acquired closure 内才读取当前 `ActionDefinition`、Entity、Topic schema与policy，执行 definition status/applicability/input schema、If-Match、governance、uniqueness和 workflow precondition，再生成有界 deterministic plan并执行 CAS。MVP 只有能在一个明确 current-state commit 或已有 typed recovery plan内完成的 handler可注册；否则 fail closed。成功返回无嵌套 receipt 的 `ActionResult` payload、`mutation_kind = ActionExecuted`、空 domain marker map，并使用 `no_domain_post_commit`。

统一 outcome mapper 必须穷举 `TrustExecutionOutcome`。`Completed(receipt)` 才返回业务结果；`InProgress(progress)` 先核对 durable status、committed receipt（若有）与原 command 的 tenant/target/operation identity，再用 `GetOperationStatusRequest::checked` 通过 `OperationApplicationService`读取统一状态；`Failed(failure)` 通过共享 allowlist mapper产生字段完整的 `OperationFailureView`，不再伪装成带 optional error 的普通 status。status lookup 的不可见、暂时不可用和完整性错误分别稳定映射，不能用当前时间或旧 snapshot 伪造 202/failed body。Gateway 的 `ExistingCompleted/ExistingPostCommit/ExistingInProgress/ExistingFailed` 均不会调用 closure，因此同 key 重试不可能先因新 schema、Registry pointer或 Entity version变化而得到不同结果。

```rust
match execution {
    TrustExecutionOutcome::Completed(receipt) =>
        Ok(ApplicationMutationOutcome::Completed(receipt)),
    TrustExecutionOutcome::InProgress(progress) =>
        Ok(ApplicationMutationOutcome::InProgress(
            self.status_from_progress(&request.actor, progress).await?
        )),
    TrustExecutionOutcome::Failed(failure) =>
        Ok(ApplicationMutationOutcome::Failed(
            OperationFailureView::from_gateway_failure(failure)?
        )),
}
```

该 mapper 对 `EntityMutationView` 与 `ActionResult` 使用同一泛型实现；`progress.committed()` 存在时必须核对 receipt operation ID 与 payload target，且绝不能因为已经有 committed payload 就越过仍 pending 的 marker/outbox/projection 而返回 `Completed`。failure mapper 必须保留 durable operation ID、accepted time、correlation、allowlisted code与retryable，任一字段缺失都视为完整性错误。

## 非目标

- 不返回连接、资源或完整上下文；由 DisplayService/GraphService 聚合。
- 不管理 StorageRegistry 内部 HashMap。
- 不接受任意业务字段 mutation 绕过 Action/governance。
- 不做硬删除。

## TODO

- `GET /entities/{entity_id}` 如何获得 Registry 所需 TopicId：嵌套路由或 Registry 二级索引，必须与 StorageRegistry 蓝图共同定稿。
- Entity insert、Registry register、TrustEvent 的具体 lease/backoff 参数；allocation decision + sealed two-step plan-before-side-effect 与空 domain post-commit 顺序已固定。
- StoragePlanner 的 placement config、policy snapshot/version 和 capacity policy；operation/allocation identity 与 durable winner 幂等边界已定义。
- ContextScope 必填策略和创建失败补偿。
- Calculation 写派生 Fact 的内部专用用例。
- archive/restore/purge、schema migration 和 retention。
- Projection 强一致 fallback 行为。
