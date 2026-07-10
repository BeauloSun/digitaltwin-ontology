# `backend/src/services/storage_planner.rs`

> 对应未来文件：`backend/src/services/storage_planner.rs`
> 状态：架构草案；规划新数据的位置，不负责读取或保存正文。

## 职责

- 根据 tenant、数据类别、配置和容量策略为新对象分配 `StoragePointer`。
- 验证既有 pointer 指向已配置的 storage location。
- 将数据库选择与 Topic/Entity 领域模型隔离。

## 数据结构

`StoragePlacementRequest`、`StorageAllocationIdentity`、`StoragePlacementDecision` 与 `StoragePointer` 统一从 `core/storage.rs` 导入；本文件只定义 placement policy 和 planner 接口，不重复定义 pointer。

## 接口与可见性

```rust
#[async_trait::async_trait]
pub trait StoragePlanner: Send + Sync {
    async fn allocate(&self, request: StoragePlacementRequest)
        -> Result<StoragePlacementDecision, PlacementError>;
}
```

Trait 对 service 可见；具体配置型 planner 为 adapter/runtime 内部。`StoragePointer` 不进入 HTTP DTO。

## 规则

- Topic 不声明默认物理 storage mapping。
- request 必须携带 `(operation_id, allocation_id, request_fingerprint)`；Planner 重新计算 fingerprint，不接受调用方用同一 identity 替换 tenant/logical ID/约束。
- 静态 planner 固定 policy version 下使用 identity + canonical request 做确定性选择；相同输入必须返回相同 pointer/decision fingerprint。
- 动态容量 planner 的 `policy_version` 必须包含容量/健康快照版本；固定 request + 固定快照时选择必须确定，不能依赖未记录的 RNG、HashMap 遍历顺序或时钟抖动。快照变化时可以产生候选差异，但正式工作流只能采用 durable CAS winner：调用方先读取 operation recovery plan/独立 allocation record；已有 decision 时直接验证并复用，没有时才调用 planner，并在任何 Entity body/Registry 写入前把完整 decision + policy version + fingerprints CAS 固化。
- 两个并发 caller 对同一 allocation identity 得到不同动态候选时，只有成功持久化 allocation record/recovery plan 的 winner 可继续；loser 重新读取并采用 winner，不能覆盖或另建 pointer。
- crash 若发生在 decision durable 之前且尚无任何正文/registry side effect，可以重新规划；decision 一旦 durable，retry/recovery 禁止再次调用 planner。相同 identity + 不同 request/decision fingerprint 返回 integrity conflict。
- planner 只选择位置；Registry 负责记录，EntityStore 负责写正文。
- MVP 可以是静态配置策略，但不能把 MongoDB collection 名写进 domain。

## 工作流与恢复边界

```text
authorize/reserve operation
  -> build stable StorageAllocationIdentity
  -> load durable allocation from operation recovery plan/allocation ledger
  -> if absent: planner.allocate(request) -> candidate decision
  -> CAS persist decision before first body/registry write
  -> EntityStore write + StorageRegistry register use persisted decision
  -> recovery reads the same persisted decision; it never replans
```

MVP 的 entity-create 使用现有加密、带 hash 的 operation recovery plan 保存 allocation identity、canonical request fingerprint、pointer、policy version 和 decision fingerprint。若未来拆独立 `StorageAllocationStore`，它必须以 `(tenant, operation_id, allocation_id)` 唯一键和 expected revision CAS 提供等价语义；迁移不能让 Planner 自己成为事实源。

## 依赖允许与禁止

允许依赖 core storage value types、tenant-aware placement config、capacity/residency policy 和 clock/ID abstraction。禁止依赖 Entity/Topic aggregate mutation、StorageRegistryStore、Mongo/S3 SDK、HTTP DTO 或直接正文 IO。

## 非目标

- 不持久化 pointer/decision，不创建 Entity body，不迁移既有数据；durable arbitration 属于 operation/recovery 或未来 allocation store。
- 不承担权限、可信日志、registry cache 或数据库健康检查。

## TODO

1. 静态配置与动态容量 planner 的 policy snapshot/version 格式。
2. Pointer/body/registry 的具体 saga 与 relocation 补偿；allocation decision 必须先 durable。
3. 多地区 residency 和 tenant isolation。
4. 何时从 operation recovery plan 拆出独立 StorageAllocationStore，以及 record retention。
