# `backend/src/workers/projection_worker.rs`

> 对应未来文件：`backend/src/workers/projection_worker.rs`
> 状态：架构草案。

## 职责

- 消费内部 `OperationOutboxEvent`；Lifecycle 分支直接映射公开 operation event，CommittedMutation 分支验证并转换为 `CommittedOperation` 后幂等更新 Display、Context、Search 等 projection。
- 在所需 projection 成功后，将内部 mutation 映射为经过 allowlist/数据最小化的公开 `RuntimeEvent`，再调用 `RuntimeEventSource::publish`。
- 记录每个 projector 的 checkpoint 和 lag。
- 支持按 tenant/subject 重建 projection。

## 接口

```rust
pub(crate) struct ProjectionWorker<O, E, M, U>
where
    O: OperationStore + OperationOutbox + Send + Sync + 'static,
    E: RuntimeEventSource + Send + Sync + 'static,
    M: RuntimeNotificationMapper + Send + Sync + 'static,
    U: RuntimePublishCapabilityIssuer + Send + Sync + 'static,
{
    operation_store: Arc<O>,
    runtime_events: Arc<E>,
    mapper: Arc<M>,
    runtime_issuer: U,
    projection_issuer: ProjectionCapabilityIssuer,
    outbox_worker_capability_issuer: OperationOutboxWorkerCapabilityIssuer,
    projectors: BTreeMap<ProjectionKind, Arc<dyn Projector>>,
    clock: Arc<dyn Clock>,
}

pub struct CommittedOperation {
    tenant_id: TenantId,
    operation_id: OperationId,
    mutation_kind: CommittedMutationKind,
    target: TargetRef,
    aggregate_version: Option<AggregateVersion>,
    source_event_id: TrustEventId,
    source_stream_id: EventStreamId,
    source_sequence: EventSequence,
    source_event_hash: ContentHash,
    required_projection_barriers: BTreeSet<ProjectionBarrier>,
    internal_payload: CanonicalJson,
}

pub struct ProjectionOutcome {
    applied: BTreeSet<ProjectionKind>,
    unchanged: BTreeSet<ProjectionKind>,
    source_sequence: EventSequence,
}

/// Object-safe，允许一个 worker 同时持有 Graph/Display/Search 等异构 projector。
#[async_trait::async_trait] // 默认生成 Send boxed future；禁止 ?Send
pub(crate) trait Projector: Send + Sync {
    fn kind(&self) -> ProjectionKind;
    fn destinations(&self, event: &CommittedOperation)
        -> Result<Vec<ProjectionDestinationDescriptor>, ProjectionError>;
    async fn apply(&self,
                   access: &ProjectionWriteCapability,
                   event: &CommittedOperation,
                   destination: &ProjectionDestinationDescriptor)
        -> Result<ProjectionApplyResult, ProjectionError>;
    async fn rebuild(&self, scope: RebuildScope)
        -> Result<(), ProjectionError>;
}

pub(crate) trait RuntimeNotificationMapper {
    fn map_lifecycle(&self, event: &OperationOutboxEvent)
        -> Result<Vec<RuntimeEventDraft>, RuntimeNotificationError>;
    fn map_after_projection(
        &self,
        event: &OperationOutboxEvent,
        outcome: &ProjectionOutcome,
    ) -> Result<Vec<RuntimeEventDraft>, RuntimeNotificationError>;
}

impl CommittedOperation {
    pub(crate) fn checked_from_outbox(
        event: &OperationOutboxEvent,
        limits: &ProjectionLimits,
    ) -> Result<Self, ProjectionError>;
    pub(crate) fn verify_declared_destinations(
        &self,
        declared: &BTreeMap<ProjectionKind,
            BTreeSet<ProjectionDestinationDescriptor>>,
    ) -> Result<(), ProjectionError>;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn operation_id(&self) -> &OperationId;
    pub fn target(&self) -> &TargetRef;
    pub fn source_descriptor(&self) -> ProjectionSourceDescriptor;
    pub fn required_projection_barriers(&self)
        -> &BTreeSet<ProjectionBarrier>;
    pub(crate) fn internal_payload(&self) -> &CanonicalJson;
}

impl ProjectionOutcome {
    pub(crate) fn checked(applied: BTreeSet<ProjectionKind>,
                          unchanged: BTreeSet<ProjectionKind>,
                          source_sequence: EventSequence)
        -> Result<Self, ProjectionError>;
}

impl<O, E, M, U> ProjectionWorker<O, E, M, U>
where
    O: OperationStore + OperationOutbox + Send + Sync + 'static,
    E: RuntimeEventSource + Send + Sync + 'static,
    M: RuntimeNotificationMapper + Send + Sync + 'static,
    U: RuntimePublishCapabilityIssuer + Send + Sync + 'static,
{
    pub(crate) fn new(
        operation_store: Arc<O>,
        runtime_events: Arc<E>,
        mapper: Arc<M>,
        runtime_issuer: U,
        projection_issuer: ProjectionCapabilityIssuer,
        outbox_worker_capability_issuer: OperationOutboxWorkerCapabilityIssuer,
        projectors: Vec<Arc<dyn Projector>>,
        clock: Arc<dyn Clock>,
    ) -> Result<Self, ProjectionError>;
    pub(crate) async fn run(self, shutdown: ShutdownSignal)
        -> Result<(), ProjectionError>;
}
```

只有 `OperationOutboxKind::CommittedMutation` 且 `OperationOutboxSource::TrustEvent` 才能转换为 `CommittedOperation`。worker 通过 checked constructor 从该对象重建 `ProjectionSourceDescriptor`；projector 必须先用 `destinations(event)` 声明有限、确定性的目标 projection key/kind/subject，不能在取得 capability 后改变目标。私有 issuer 为每个 source+destination pair 签发一次 capability，`Projector::apply` 借用两侧 descriptor，再调用 typed Store `upsert_if_newer`；真正的 authenticator/expiry exact verification由每个 Store内注入的 `ProjectionCapabilityVerifier` 使用该 Store自身 clock完成，worker/projector不能“自验后替 Store 背书”。若同一 source+destination 构成 event 列出的 required `ProjectionBarrier`，apply 返回 Applied/AlreadyCurrent 后，worker 必须用同一个 capability 调无 caller-time 参数的 `OperationStore::ack_projection_barrier`；IgnoredOlder 对 required barrier 是 integrity/manual-review，不得 ack。因此旧事件不能覆盖新 projection，一个 Connection event也不能写另一 Connection/Context/Entity 的 projection。重复 event 与 ack必须幂等。

`CommittedOperation::checked_from_outbox` 先验证 kind/source、每个required barrier的source与outbox Trust source逐字段相等、集合上限和canonical ordering；随后 worker收集所有 projector 的 deterministic declarations，再调用 `verify_declared_destinations` 验证每个 required destination恰好存在。任何一步失败都让整条outbox进入integrity failure，不能为其签capability；两阶段接口避免“构造 CommittedOperation 之前却要先调用以它为参数的 projector”循环。

`RuntimeNotificationMapper` 只生成无 sequence 的 draft，只允许把 mutation kind、公开 subject、operation state 和缓存失效提示等白名单字段放入 payload；不得复制 internal payload。公开 event ID 由 `(outbox_event_id, runtime_event_type, subject)` 确定性派生。worker 对每个 draft 向 issuer 申请绑定 tenant/subject/type/source operation 的 capability，RuntimeEventSource 原子分配或重放 subject sequence。

Lifecycle(Accepted/Progress/Failed) 不运行 projector。CommittedMutation 在 domain post-commit markers完成后入队，Gateway随后 ack `CommittedOutboxEnqueued`；所有 required barriers由 projector durable ack、operation确实进入 `Completed` 后，才映射 subject invalidation/projection.updated/operation.completed。因此 completed 同时意味着正式 current state、必需 operational marker和声明为 required 的 MVP projection已收敛。

worker 只能使用 issuer 针对 source operation/target/stream/sequence 与 destination projection ID/kind/subject 共同签发的 ProjectionWriteCapability；每个公开 draft 另取绑定 tenant/subject/type/source operation 的 RuntimePublishCapability。rebuild 使用范围更窄、可过期的 SystemWriteCapability，不能持有任意 Store root write。

MVP 选择 `Arc<dyn Projector>` + `#[async_trait::async_trait]`（默认 `Send` future）实现 object-safe异构注册；Graph/Display/Search concrete projector都以trait object放入同一表，并可由 Tokio multi-thread runtime `spawn`。实现不得使用 `#[async_trait(?Send)]`，也不得跨 `.await` 持有非 `Send` guard（例如 mutex guard 或 Mongo session borrow）。若未来改为 enum/static dispatch，必须保持同样的 destination declaration与 capability边界，不能同时保留两套语义。

`ProjectionWorker::new` 把 projector Vec 校验为有界、kind 唯一的 BTreeMap；缺少启动配置声明为 required 的 kind、重复 kind 或 issuer/runtime依赖缺失都使 bootstrap 失败。constructor只接收已拆分的 projection/outbox-worker issuer，不接收 producer outbox issuer或root authority。

## 一致性

- projection 最终一致，不是业务事实来源。
- DisplayService 在 projection 缺失/过旧时可以同步组合有限数据，或返回 `PROJECTION_STALE`；阈值需由对应蓝图定义。
- projector checkpoint 只有在 projection 持久化成功后推进；required projection 随后还必须 durable ack operation barrier。outbox 只有在所有 required ack、其余必要 projection和公开 runtime event publish均成功后 `mark_consumed`。
- publish 失败会重试整条 outbox；projection upsert 与公开 event ID 都必须幂等。这里不追求 exactly-once。
- AI token/tool progress 等 session event 不来自 operation outbox，由 AiService 直接经过同一公开 schema、subject capability 和 RuntimeEventSource 发布。

## 运行

- MVP 可与 API 同进程，但必须使用独立 task、背压和 shutdown。
- 多实例通过 partition/lease 保证同 subject 顺序。
- worker 的 outbox lease/ack/fail使用独立non-producer `OperationOutboxWorkerCapability`，exact绑定tenant/worker/partition；Gateway enqueue使用另一套exact-event `OperationOutboxCapability`。worker不持有producer issuer，任一 `SystemWriteCapability` 都不能替代两者。
- lag、失败次数和 dead-letter 数量必须进入 observability。

## 可见性与依赖

- worker、Projector、mapper 和 issuer handle 均为 `pub(crate)`；HTTP/MCP 不得直接触发单条 projection apply。
- `CommittedOperation` 只在 worker/projector 边界可读，`internal_payload` 不成为公共 DTO。
- 允许依赖 OperationStore/OperationOutbox、ProjectionStore/GraphStore 等 projection port、RuntimeEventSource、permission capability、clock/shutdown与 `async-trait`（dyn Projector的Send future）。
- 禁止依赖 HTTP response、Mongo/BSON、S3 SDK、领域 aggregate mutation method 或前端模型。

## 非目标

- 不成为业务事实来源，不修改 Entity/Connection/Resource current state。
- 不保证 exactly-once，不把内部 outbox 原文发布到 SSE。
- 不负责普通在线 query 或权限 policy 求值。

## TODO

1. `OperationOutbox` 的 lease 时长、batch size、retention 和 dead-letter 策略。
2. 投影失败的 dead-letter 与人工重放接口。
3. Search projection 在没有搜索引擎时的查询能力。
4. 每个 `CommittedMutationKind` 对应哪些必须成功的 projector 和公开 notification。
