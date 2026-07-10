# `backend/src/workers/orphan_gc.rs`

> 对应未来文件：`backend/src/workers/orphan_gc.rs`
> 状态：架构草案；清理未形成 committed Resource 的 staging/orphan object。

## 职责

- 从过期 UploadSession、operation ledger/resource reconciliation 查询超过安全保留期的 orphan candidate。
- 由 worker 分别对照 ResourceStore reference/hold assessment、OperationStore target activity、object checksum 和 expired-session barrier 后执行删除；任一端口都不跨库偷查另一端口。
- 中止过期 multipart upload，并记录可审计 maintenance result。

## 接口设计

```rust
pub(crate) struct OrphanGcWorker { /* ResourceStore + ObjectStore + OperationStore + ObjectMaintenanceIssuer */ }

impl OrphanGcWorker {
    pub(crate) async fn run(self, shutdown: ShutdownSignal) -> Result<(), WorkerError>;
    async fn inspect(&self, candidate: OrphanCandidate) -> OrphanDecision;
    async fn establish_expired_barrier(&self, candidate: OrphanCandidate)
        -> Result<ExpiredSessionBarrier, WorkerError>;
}
```

## 安全不变量

- 最小保留期未到不得删除。
- 任意 active/pending binding、未决 operation、legal hold 或 checksum 不匹配都 fail closed。
- 已存在 committed Resource 即使暂时没有 Binding 也不是 orphan；过期 session 必须同时确认 reserved ResourceId 未形成 Resource。
- worker 先把 session 从 Created/Uploaded/Failed 以 revision CAS 标记为 Expired，并只使用 Store 返回的 typed `ExpiredSessionBarrier`；这是删除 barrier：正常 complete 与 recovery 都必须先把同 revision Uploaded CAS 到 Completing，因而 barrier 后均不得插入 Resource。Completing/Completed 从不允许 expiry。
- ResourceStore `assess_and_fence_orphan_references(SystemWriteCapability(ObjectMaintenance), barrier)` 检查 Resource/reference、retention 与 legal hold，并以 barrier revision CAS 安装短期 durable deletion fence；Clear 返回含新 revision 的 refreshed barrier 与 `ObjectReferenceFenceEvidence`。fence 有效期间 legal-hold/reference mutation 不能提交，过期后必须重新 assessment。
- OperationStore `assess_target_activity` 固定检查 exact `{Upload(upload_id), Resource(reserved_resource_id)}` targets 和 versioned non-terminal state set。只有 `Quiescent(OperationQuiescenceEvidence)` 可继续；Active、截断、快照不确定或 ManualReview 均 fail closed。
- worker 在两个 assessment 完成后执行 maintenance head/checksum，再调用 `refresh_expired_session_barrier` 重新读取同 revision Expired session和同一 active fence。全部 evidence 尚未过期时，ObjectMaintenanceIssuer 才消费 barrier/reference/operation 三份 typed evidence；issuer 自己重算 canonical fingerprints并把 deadline clamp 到三者最短期限，caller 不传 raw decision hash/deadline。
- 候选扫描、标记 Expired、refresh、head/inspect/abort 使用 `SystemNamespace::ObjectMaintenance` 且 tenant/subject scoped capability；实际 delete 只使用 `AuthorizedObjectDeletion`。任何 state/revision/identity/fence 改变、assessment 不可用、active/manual-review、checksum 不匹配或过期均 fail closed，成功删除后才 purge Expired session。
- 列 bucket 结果不能单独证明对象是 orphan；必须与可信 operation/resource metadata 对账。
- 重复清理幂等；NotFound 可视为已完成，但必须保留结果记录。

## 并发与失败

- 使用 lease 防止多实例重复扫描同一 candidate。
- ObjectStore 结果未知时先 head/checksum，再决定重试。
- Expired barrier 后禁止新的 successful completion，因此 operation assessment 与 delete 之间不会出现新的合法 Resource writer；若发现任何违反 barrier 的 record，进入 manual review而非删除。
- deletion fence 不是对 lease 的替代：lease 避免重复 worker，fence 阻止 reference/legal-hold TOCTOU；两者均要验证。delete 超过 capability/fence deadline 时不得继续 SDK call，重新从 assessment 开始。
- 达到重试上限进入 manual review，不放宽检查。
- 删除失败不影响已存在的正式 ResourceBinding 读取路径。

## 非目标

- 不执行普通用户解绑。
- 不删除仍被其他 binding 引用的共享对象。
- 不实施 retention/legal hold 业务策略，只消费其决定。

## 可见性与依赖

- worker 与 candidate/decision helper 为 `pub(crate)`/private；不提供用户可调用的 delete endpoint。
- 允许依赖 ResourceStore、ObjectStore maintenance API、OperationStore、ObjectMaintenanceIssuer、clock/backoff/shutdown。
- 禁止依赖 HTTP、Mongo/BSON、S3 concrete type、普通 ResourceService mutation 或无范围 root delete credential。

## TODO

1. Orphan candidate 以过期 UploadSession 为起点，再与 `trust_operations`/ResourceStore 对账；是否额外保留独立 journal 待定。
2. 安全保留期、scan page size 和租户配额。
3. Multipart upload inventory 的 S3 SDK 能力。
4. Maintenance audit 存入 operational log 还是 TrustEvent 独立 stream。
