# `backend/src/workers/operation_recovery.rs`

> 对应未来文件：`backend/src/workers/operation_recovery.rs`
> 状态：架构草案；与 TrustGateway 的两阶段策略共同 review。

## 职责

- 扫描超时的 `Reserved/AwaitingAuthorizedRetry/IntentRecorded/Applying/PostCommitPending/Committed-without-outbox/Projecting` operation。
- 依据 operation ID、aggregate version 和 result event 判断真实结果。
- 通过 `TrustRecoveryGateway` 幂等完成 result/domain marker/outbox，或标记需要人工处理。

## 接口

```rust
pub(crate) struct OperationRecoveryWorker<O, G> {
    operations: Arc<O>,
    trust_recovery: Arc<G>,
    targets: RecoveryTargetStores,
    runtime_capabilities: RuntimeRecoveryCapabilityProvider,
    clock: Arc<dyn Clock>,
}

pub(crate) struct RecoveryTargetStores {
    entity_store: Arc<dyn EntityStore>,
    registry_store: Arc<dyn StorageRegistryStore>,
    graph_store: Arc<dyn GraphStore>,
    resource_store: Arc<dyn ResourceStore>,
}

/// bootstrap 从 system authority 预先收窄为 RuntimeRecovery namespace；
/// 只能为一个 tenant/operation 签发短期 scan/lease/control capability。
pub(crate) struct RuntimeRecoveryCapabilityProvider { /* non-Clone signer */ }

impl RecoveryTargetStores {
    pub(crate) fn new(
        entity_store: Arc<dyn EntityStore>,
        registry_store: Arc<dyn StorageRegistryStore>,
        graph_store: Arc<dyn GraphStore>,
        resource_store: Arc<dyn ResourceStore>,
    ) -> Self;
}

impl<O, G> OperationRecoveryWorker<O, G>
where O: OperationStore, G: TrustRecoveryGateway {
    pub(crate) fn new(
        operations: Arc<O>,
        trust_recovery: Arc<G>,
        targets: RecoveryTargetStores,
        runtime_capabilities: RuntimeRecoveryCapabilityProvider,
        clock: Arc<dyn Clock>,
    ) -> Result<Self, WorkerError>;
    pub(crate) async fn run(self, shutdown: ShutdownSignal) -> Result<(), WorkerError>;
    async fn recover_one(&self, operation: PendingOperation) -> RecoveryDecision;
}
```

worker 按 `RecoveryPlanKind` 白名单分派到对应 typed recovery 方法，例如 Graph draft approval、Resource upload completion，以及 EntityStore + StorageRegistryStore 的 entity-create `recover_insert`；不提供“执行任意 JSON plan”的通用解释器。每个分支同时白名单化允许的 stable step ID、typed payload 和目标 Store。

对 intent 后的业务状态恢复，worker 不能直接从 `PendingOperation.recovery_plan` 铸造写权限，也不能在完成current-state步骤后自行修改result/marker/outbox。它在取得lease后调用`TrustRecoveryGateway::recover`；Gateway重新读取并验证lease、intent、加密envelope和逐-step manifest，再把`&mut AuthorizedRecoveryPlan`短借给一个kind-specific callback。worker只在callback中调用`decode_step<T>`，取得sealed `AuthorizedRecoveryStep<T>`后传给唯一对应的Store recovery方法；它从未取得裸capability、raw plaintext、Trust append authority或outbox enqueue authority。类型/step/kind/schema不匹配、未知step、hash/AAD错误或grant缺失均不得dispatch。

```rust
// `operation.recovery_kind()` 只选择编译期白名单分支；真实kind/steps仍由
// Gateway在短借的AuthorizedRecoveryPlan上重新验证。
match operation.recovery_kind()? {
    RecoveryPlanKind::MultiRecordEntityCreate => {
        let entity_store = Arc::clone(&self.entity_store);
        let registry_store = Arc::clone(&self.registry_store);
        self.trust_recovery.recover(
            &runtime_read,
            leased,
            EntityCreateRecoveryDispatch::from_operation(&operation)?,
            |authorized, dispatch| Box::pin(async move {
                ensure!(authorized.kind() == RecoveryPlanKind::MultiRecordEntityCreate);
                let body = authorized.decode_step::<EntityInsertRecovery>(
                    &RecoveryStepId::parse("entity.body.insert.v1")?)?;
                let registry = authorized.decode_step::<StorageRegistryInsertRecovery>(
                    &RecoveryStepId::parse("entity.registry.insert.v1")?)?;
                entity_store.recover_insert(&body).await?;
                let entry = registry_store.recover_insert(&registry).await?;
                AppliedMutation::from_recovered_entity(dispatch, entry)
            }),
            |_unexpected_marker| Box::pin(async {
                Err(DomainPostCommitError::UnexpectedMarker)
            }),
        ).await
    }
    RecoveryPlanKind::ConnectionDraftApproval => {
        let graph_store = Arc::clone(&self.graph_store);
        self.trust_recovery.recover(
            &runtime_read,
            leased,
            ConnectionApprovalRecoveryDispatch::from_operation(&operation)?,
            |authorized, dispatch| Box::pin(async move {
                ensure!(authorized.kind() == RecoveryPlanKind::ConnectionDraftApproval);
                let approval = authorized.decode_step::<ConnectionApprovalRecovery>(
                    &RecoveryStepId::parse("connection_draft.approval.commit.v1")?)?;
                let result = graph_store.recover_draft_approval(&approval).await?;
                AppliedMutation::from_recovered_approval(dispatch, result)
            }),
            |_unexpected_marker| Box::pin(async {
                Err(DomainPostCommitError::UnexpectedMarker)
            }),
        ).await
    }
    RecoveryPlanKind::ResourceUploadCompletion => {
        let apply_store = Arc::clone(&self.resource_store);
        let marker_store = Arc::clone(&self.resource_store);
        self.trust_recovery.recover(
            &runtime_read,
            leased,
            ResourceCompletionRecoveryDispatch::from_operation(&operation)?,
            |authorized, dispatch| Box::pin(async move {
                ensure!(authorized.kind() == RecoveryPlanKind::ResourceUploadCompletion);
                let completion = authorized.decode_step::<ResourceCompletionRecovery>(
                    &RecoveryStepId::parse("resource.upload.complete.v1")?)?;
                let result = apply_store.recover_upload_completion(&completion).await?;
                AppliedMutation::from_recovered_resource(dispatch, result)
            }),
            move |task| {
                let marker_store = Arc::clone(&marker_store);
                Box::pin(async move {
                    match task.marker() {
                        PostCommitMarkerKind::UploadSessionCompleted => {
                            let payload =
                                task.decode::<UploadSessionCompletedPayload>()?;
                            marker_store.mark_upload_completed(
                                task.access(),
                                payload.completed_snapshot().clone(),
                                payload.expected_completing_revision(),
                            ).await
                        }
                        PostCommitMarkerKind::CommittedOutboxEnqueued => {
                            Err(DomainPostCommitError::ReservedMarker)
                        }
                    }
                })
            },
        ).await
    }
}
```

三个`AppliedMutation::from_recovered_*`都是checked constructor：它们只能从该分支的typed Store结果与durable dispatch descriptor构造确定性response/target/mutation kind/projection destinations/domain markers/outbox payload。callback返回后Gateway按值消费plan，拒绝未消费或额外step，再phase-typed append/验证result并进入统一`CommittedFinalization`。worker绝不调用`OperationStore::commit_result`、`record_failure`、`ack_post_commit_marker`或`OperationOutbox::enqueue`。

## 规则

- worker 不猜测任意外部副作用结果；必须依赖可验证 operation marker/checksum/version。
- `Reserved` 且尚无 intent marker 时，worker 以稳定 intent event ID 查询 TrustStore。事件存在则回填 marker；事件确实不存在且 owner lease 已过期，则 transition 为 `AwaitingAuthorizedRetry` 并释放 owner。worker 不重建/追加 intent；下次同 key/同 command 的正常请求重新授权后接管同一 operation ID。
- 使用 lease 防止多实例同时恢复同一 operation。
- `list_recoverable` 只发现候选；任何恢复前必须 `acquire_recovery_lease`，后续控制状态 transition 携带同一 token。Reserved-before-intent 只被安全释放为 AwaitingAuthorizedRetry，不签 takeover append capability。
- `TrustRecoveryGateway` 必须通过 `load_leased_for_recovery` 再次确认 token/owner/revision/expiry；scan snapshot 或过期 lease 不能签发 `OperationRecoveryCapability`。worker 不持有 `OperationRecoveryCapabilityIssuer`、`TrustAppendCapabilityIssuer`或`OperationOutboxCapabilityIssuer`。
- 每个 step capability 的 authenticator 必须同时绑定 plan hash、step ID/target/payload fingerprint、lease fingerprint、leased operation revision 与 lease deadline，expiry 不晚于 lease_until。OperationStore 禁止 lease 到期前提前 takeover；因此旧 worker 的 capability 不可能与新 owner 的有效 lease 时间重叠。
- retry 使用指数退避和最大次数。
- 无法自动判断时进入 `manual_review`，不能擅自回滚已可见事实。
- 每次恢复动作本身可审计。
- `SystemWriteCapability(RuntimeRecovery)`只允许acquire/renew lease、释放pre-intent owner和进入manual review等控制面transition；不能append result、commit result、ack domain marker或enqueue/替换operation outbox。补齐业务current-state Store必须使用`TrustRecoveryGateway`在重新验证原intent event、command hash、target、有效lease、encrypted plan hash与step descriptor后签发的`AuthorizedRecoveryStep<T>`，不能传裸`OperationRecoveryCapability`、重建普通用户proof或使用全局绕权凭据。
- 多记录 mutation 缺失 recovery plan、plan hash 不匹配或无法解密时进入 manual review；worker 不从 input hash 猜测缺失字段。
- durable result已存在而domain marker或`CommittedOutboxEnqueued`仍pending时，worker只把leased operation交回`TrustRecoveryGateway`。Gateway验证Store-side replay proof，解密result一同保存的typed domain task，走与`ExistingPostCommit`相同callback；随后从verified replay material、mutation kind和required barrier set重建同一个deterministic outbox event，以exact-event `OperationOutboxCapability`幂等enqueue成功后再ack marker。worker不能先ack、改变barrier set或直接调用outbox。
- outbox enqueue后ProjectionWorker可立即租用，因此projector可能在Gateway ack outbox marker前先清除一个或最后一个barrier。marker ack与barrier ack都必须基于revision CAS重读，并且只有pending marker set与pending barrier set同时为空才进入`Completed`；任一集合非空都保持non-terminal。recovery不假设两类ack顺序。
- `Projecting` 表示current-state/result/outbox已收敛但required projection barrier未清。普通operation recovery不伪造`ProjectionWriteCapability`或直接ack；它只确保对应outbox仍可被ProjectionWorker租用/重放，最终barrier推进由projector的source+destination capability完成。

## 非目标

- 不负责 projection rebuild。
- 不删除 failed TrustEvent。
- 不直接暴露给 HTTP；状态通过 Operation query 返回。

## 可见性与依赖

- worker、typed decoder 与 dispatch table 为 `pub(crate)`/private；公开 HTTP 只读取脱敏 operation 状态。
- 允许依赖 OperationStore、TrustRecoveryGateway facet、按 kind 列出的 typed Store recovery method、clock、backoff 和 shutdown。
- 禁止依赖 Mongo/BSON、S3 concrete client、HTTP handler、普通用户 proof signer或可执行任意 JSON 的脚本引擎。

## TODO

1. Pending operation 的物理 projection。
2. lease 依赖 Mongo 原子更新还是外部协调器。
3. typed domain post-commit payload 的密文大小上限、AAD/schema迁移与旧payload测试向量。
