# Topic Service

> 对应未来文件：`backend/src/services/topic_service.rs`

## 职责

实现 Topic/schema 控制面用例：创建 draft、读取、修改、校验、激活、弃用。它是 Topic mutation 的唯一应用边界，负责组合 PermissionEngine、MetadataStore 与 TrustOperationGateway；不能直接持有 TrustEventStore。

## 数据结构与不变量

```rust
pub(crate) struct TopicService<M, P, W, O> {
    metadata: Arc<M>,
    permission: Arc<P>,
    trust_gateway: Arc<W>,
    operations: Arc<O>,
    clock: Arc<dyn Clock>,
    ids: Arc<dyn IdGenerator>,
}

pub struct CreateTopicRequest {
    tenant_id: TenantId,
    actor: ActorContext,
    input: CreateTopicInput,
    idempotency_key: IdempotencyKey,
}

/// `OperationResultCodec` 的稳定业务 payload；不再内嵌 operation/trust。
pub struct TopicMutationView {
    topic: TopicView,
    revision: Revision,
}

pub type TopicMutationResult = OperationReceipt<TopicMutationView>;
pub type TopicMutationOutcome = ApplicationMutationOutcome<TopicMutationResult>;

impl OperationResultCodec for TopicMutationView {
    const SCHEMA_VERSION: u32 = 1;
    fn encode_canonical(&self) -> Result<CanonicalBytes, TrustGatewayError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, TrustGatewayError>;
}
```

- tenant 必须来自 actor/session，HTTP body 不可覆盖。
- 每个写用例在 Gateway 前只做认证、目标级授权、纯语法/大小/ID canonicalization 与 canonical command hash；依赖当前状态的领域校验必须进入 `apply_after_intent`。
- Active schema 不能原地破坏性修改；发布新 schema version 是显式用例。
- 外部 definition 引用必须被解析并校验 tenant/system scope；引用存在性、当前 revision/status 与 active-version 冲突都属于 mutable read，不能在 reservation 前读取。
- idempotency key 在同一 actor/tenant/operation 下唯一。
- `TrustExecutionOutcome::Completed` 是唯一成功返回；`InProgress` 用 durable winner 的 operation ID 查询统一 `OperationStatusView`，`Failed` 映射为共享的非可选字段 `OperationFailureView`。二者都不得临时构造时间、状态或错误码。
- `TopicMutationView` 是 replay codec payload，`OperationReceipt<TopicMutationView>` 只包装一次；payload 不含 `TrustReceipt` 或 operation ID。

## 接口伪代码

```rust
impl<M, P, W, O> TopicService<M, P, W, O>
where M: MetadataStore, P: PermissionEngine, W: TrustOperationGateway,
      O: OperationApplicationService {
    pub(crate) fn new(
        metadata: Arc<M>, permission: Arc<P>, trust_gateway: Arc<W>,
        operations: Arc<O>, clock: Arc<dyn Clock>, ids: Arc<dyn IdGenerator>,
    ) -> Self;
    pub async fn get(&self, query: GetTopic) -> Result<TopicView, TopicServiceError>;
    pub async fn create(&self, request: CreateTopicRequest)
        -> Result<TopicMutationOutcome, TopicServiceError>;
    pub async fn apply_change(&self, request: ChangeTopicRequest)
        -> Result<TopicMutationOutcome, TopicServiceError>;
    pub async fn activate(&self, request: ActivateTopicRequest)
        -> Result<TopicMutationOutcome, TopicServiceError>;
    pub async fn deprecate(&self, request: DeprecateTopicRequest)
        -> Result<TopicMutationOutcome, TopicServiceError>;
}
```

接口返回 service view，不直接返回 persistence snapshot。Gateway 已 durable 的业务拒绝进入 `ApplicationMutationOutcome::Failed(OperationFailureView)`；外层错误只区分 reservation 前 invalid、forbidden/not-found、dependency unavailable 与 corruption，不能把已经 durable 的 conflict/validation failure 再变成一次不稳定 transport error。

## HTTP composition facade

`pub(crate) trait TopicApplicationService: Send + Sync` 以 `fn -> impl Future<...> + Send` 镜像本文件全部 `pub` use case；generic `TopicService<M,P,W,O>` 实现它，router 通过静态泛型组合，不把该 RPITIT trait 当作 `dyn`，也不使用缺少泛型参数的裸 service 类型。

对应的 `impl<M,P,W,O> TopicApplicationService for TopicService<M,P,W,O>` 逐项委托 inherent use case；所有 port 均使用返回 `Send` future 的异步 ABI，因此 facade future 可被 Tokio/Axum 调度。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| request/outcome/view/error | `pub` | REST/MCP driving adapters 映射；不能假设 mutation 同步完成 |
| concrete TopicService 与构造器 | `pub(crate)` | 只由 library bootstrap 组合，避免暴露 adapter 泛型 |
| store/proof/trust orchestration helper | `pub(crate)` | 其他核心 service 可复用 |
| aggregate mutation/persistence mapper | `pub(crate)`/private | 外部不能绕过 service |
| MetadataStore 实例 | private | 防止 handler 直接写 Store |

## 依赖允许与禁止

允许依赖 Topic domain、MetadataStore、PermissionEngine、TrustOperationGateway、只读 `OperationApplicationService`、Clock/IdGenerator 抽象。禁止依赖 raw TrustEventStore/OperationStore、Mongo/BSON、HTTP request、StorageRegistry/Entity body；禁止依赖具体 Tokio API，async 运行时由 server 提供。

## 读写流程与并发

读：构造 permission request → authorize → MetadataStore get → rehydrate/validate → 输出脱敏 view。

正式写入的固定顺序如下，所有 create/apply/activate/deprecate 共用同一 helper：

```text
authenticate + tenant binding
-> authorize ManageTopic/ManageSchema against the requested target
-> static canonicalization (syntax/size/IDs/expected revision as command data)
-> TrustOperationGateway.execute(ctx, canonical_command, apply_after_intent,
                                 no_domain_post_commit)
-> Gateway reserve idempotency winner and append intent
-> Acquired only: mutable reads + domain validation + MetadataStore CAS
-> Gateway append result + durable outbox
-> map Completed / InProgress / Failed
```

`apply_after_intent(AuthorizedWrite, command)` 内部才允许执行以下内容：

- create：读取同 ID/名称唯一性、解析当前 external definitions 与 tenant/system scope，校验当前 publication policy，再 `TopicDefinition::create` 并 checked insert；
- apply：读取当前 Topic，核对 `expected_revision`、Draft/Active 状态、引用存在性和兼容性，再做领域 apply + revision CAS；
- activate：读取待激活 snapshot、同 Topic 的当前 active version、引用与 governance policy，完成 publish validation 后 CAS；
- deprecate：读取当前 revision、依赖/治理约束与状态，校验 transition 后 CAS。

所有预期 current-state 拒绝（If-Match、重复、active-schema、引用失效、治理或领域 validation）映射为 `MutationApplyError::Rejected { stable code, retryable }`，由 Gateway durable 记录并重放；CAS 结果不确定才使用 `Indeterminate`。成功时 closure 构造 `AppliedMutation<TopicMutationView>`，`mutation_kind = TopicChanged`、`projection_destinations = {}`、`domain_post_commit = {}`，并传 `no_domain_post_commit`；Topic service 不自行 ack marker。

Gateway 对 `ExistingCompleted/ExistingPostCommit/ExistingInProgress/ExistingFailed` 不调用 closure。Service 只匹配 `TrustExecutionOutcome`：`Completed(receipt)` 返回完成；`InProgress(progress)` 先核对 identity，再通过 `OperationApplicationService` 查询统一 status；`Failed(failure)` 经共享 allowlist mapper产生字段完整的 `OperationFailureView`。相同 idempotency key 的旧 ETag retry 因而重放原 operation，不会在 Gateway 前被新的 revision/404 改写。revision conflict 不盲目重试，新的业务尝试必须使用新 idempotency key 和最新版本。

```rust
match self.trust_gateway.execute(
    authorized_ctx,
    canonical_command,
    apply_after_intent,
    no_domain_post_commit,
).await? {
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

`status_from_progress` 只能用 Gateway 返回的 durable operation ID 构造 checked query；`progress.committed()` 存在时还要核对 receipt operation ID 和 Topic payload target。`OperationFailureView::from_gateway_failure` 必须验证公开 error-code allowlist并保留 operation ID、accepted time、correlation、retryable；不允许 optional code。两个 mapper 都不读取 Topic/MetadataStore，也不重跑 closure。

## 非目标

- 不创建 Entity 或 StoragePointer。
- 不管理 connection edge、resource 或 display projection。
- 不执行 schema data migration 本身。
- 不将 Topic 生成为 Rust class。

## TODO

- PropertyDefinition 聚合/物理拆分后的原子 publish。
- Topic mutation 的 recovery descriptor/payload 与 crash matrix；可信 reserve/intent/CAS/result/outbox 顺序已经固定。
- schema diff/migration plan service 第二阶段拆分。
- system definition 引用与 tenant override。
- metadata cache invalidation 和强一致读场景。
