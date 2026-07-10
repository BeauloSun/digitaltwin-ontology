# Storage Registry Store Port

> 对应未来文件：`backend/src/ports/storage_registry_store.rs`
> 状态：架构草案；当前提案使用 entry-level CAS。

## 职责

持久化单条 Entity addressing entry。内存双层 HashMap 是可重建 cache，不作为整表持久化单元。

## 数据结构与不变量

```rust
pub struct StorageRegistryEntry {
    key: EntityAddressKey,
    pointer: StoragePointer,
    revision: Revision,
    source_operation_id: OperationId,
    source_allocation_id: StorageAllocationId,
    placement_fingerprint: ContentHash,
}

pub struct NewStorageRegistryEntry {
    key: EntityAddressKey,
    pointer: StoragePointer,
    source_operation_id: OperationId,
    source_allocation_id: StorageAllocationId,
    placement_fingerprint: ContentHash,
}

pub struct StorageRegistryInsertRecovery {
    entry: NewStorageRegistryEntry,
}

pub struct RegistryTopicQuery {
    tenant_id: TenantId,
    topic_id: TopicId,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub struct RegistryMaintenanceQuery {
    tenant_id: TenantId,
    topic_id: TopicId,
    purpose: RegistryMaintenancePurpose,
    cursor: Option<Cursor>,
    limit: PageLimit,
}

pub enum RegistryMaintenancePurpose { Prewarm, Reconciliation }
```

- 每条 entry 显式包含 tenant/topic/entity。
- `(tenant, topic, entity)` 与 `(tenant, entity)` 均唯一；后者支持 canonical Entity URL。
- insert 不覆盖；replace/delete 必须匹配 revision。
- addressing data 与 Entity body 分开，Store 不做级联。
- source operation ID 用于幂等与 reconciliation，不由客户端提供。
- `(tenant, source_operation_id, source_allocation_id)` 在当前 addressing records 中唯一；`placement_fingerprint` 等于已 durable `StoragePlacementDecision.decision_fingerprint`。它们关联 planner decision/recovery plan，同一 allocation identity 指向不同 logical key、pointer/fingerprint 是完整性冲突。entry 删除后的历史绑定由 operation recovery plan/未来 allocation ledger 保留，不能误把 registry 的 active-record 唯一索引当成永久幂等账本。
- `RegistryTopicQuery` 是用户/actor 发起的受授权查询；`RegistryMaintenanceQuery` 是后台内部扫描，两者不能互换 capability。
- `StorageRegistryInsertRecovery` 是 `entity.registry.insert.v1` 的唯一 typed recovery payload；fingerprint 覆盖完整 key/pointer/source operation/allocation/placement marker，target 必须是同一 Entity。它不能表达 relocate/remove。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait StorageRegistryStore: Send + Sync {
    async fn get(&self, access: &AuthorizedRead, key: &EntityAddressKey)
        -> Result<Option<StorageRegistryEntry>, StorageRegistryStoreError>;
    async fn find_by_entity(&self, access: &AuthorizedRead,
                            key: &TenantKey<EntityId>)
        -> Result<Option<StorageRegistryEntry>, StorageRegistryStoreError>;
    async fn insert(&self, access: &AuthorizedWrite,
                    entry: NewStorageRegistryEntry)
        -> Result<StorageRegistryEntry, StorageRegistryStoreError>;
    async fn recover_insert(&self,
                    step: &AuthorizedRecoveryStep<StorageRegistryInsertRecovery>)
        -> Result<StorageRegistryEntry, StorageRegistryStoreError>;
    async fn replace(&self, access: &AuthorizedWrite,
                     entry: StorageRegistryEntry, expected: Revision)
        -> Result<StorageRegistryEntry, StorageRegistryStoreError>;
    async fn delete(&self, access: &AuthorizedWrite,
                    key: &EntityAddressKey, expected: Revision)
        -> Result<(), StorageRegistryStoreError>;
    async fn list_topic_authorized(&self,
                     access: &AuthorizedQuery<RegistryTopicQuery>)
        -> Result<Page<StorageRegistryEntry>, StorageRegistryStoreError>;
    async fn list_topic_for_maintenance(&self,
                     access: &SystemReadCapability,
                     query: RegistryMaintenanceQuery)
        -> Result<Page<StorageRegistryEntry>, StorageRegistryStoreError>;
}


impl recovery_step_sealed::Sealed for StorageRegistryInsertRecovery {}

impl StorageRegistryInsertRecovery {
    pub(crate) fn new(entry: NewStorageRegistryEntry)
        -> Result<Self, StorageRegistryStoreError>;
    pub fn entry(&self) -> &NewStorageRegistryEntry;
}

impl RecoveryStepPayload for StorageRegistryInsertRecovery {
    fn step_id() -> RecoveryStepId; // entity.registry.insert.v1
    fn target(&self) -> TargetRef;
    fn encode_canonical(&self) -> Result<CanonicalBytes, RecoveryStepError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, RecoveryStepError>;
}
```

## 可见性

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait/entry/query/error | `pub` | registry service 与 adapter SPI |
| StorageRegistryInsertRecovery | `pub` opaque typed payload、checked constructor `pub(crate)` | 只用于 sealed entity-create recovery step |
| entry unchecked constructor | `pub(crate)` | Gateway/registry mapper |
| Mongo document/filter | adapter private | 不泄露实现 |
| unconditional overwrite | 不存在 | 防止丢更新 |
| maintenance query | `pub` SPI、只接受 scoped system capability | prewarm/reconciliation worker；不作为用户数据 API |

## 依赖

允许依赖 core IDs/storage、permission capabilities、operation ID 和 pagination。禁止依赖 Entity body、Graph/Resource、Mongo/BSON、HTTP 或 StoragePlanner。

## 读写与并发

- insert 唯一冲突区分相同 operation 的幂等重试与不同 pointer 的完整性冲突。
- recover_insert 先用 adapter clock 验证 sealed wrapper，再读取其中 entry；Store 不接受裸 `OperationRecoveryCapability`，也不能把 entity-body grant 用于 Registry step。
- replace/delete filter 包含 tenant/topic/entity/revision。
- find_by_entity 依赖 tenant 内 EntityId unique index，不做跨 tenant fallback。
- `list_topic_authorized` 只接受 PermissionEngine 签发、绑定同一 tenant/topic/query/budget 的 `AuthorizedQuery`；后台 worker 不借用用户身份调用它，结果也不能绕过上层权限映射直接返回 API。
- `list_topic_for_maintenance` 只接受 `SystemNamespace::RegistryReconciliation` 的短期 `SystemReadCapability`，其 tenant 与 subject topic 必须和 query 完全一致；purpose、cursor/limit 必须受服务端上限约束。Prewarm 只能填充 cache，Reconciliation 只能产出报告/repair candidate，二者都不能写 entry。
- maintenance capability 不允许跨 tenant fallback、空 subject 全表扫描或把物理 pointer 暴露给 HTTP/MCP。需要跨 topic 时由 worker 为每个明确 scope 分页申请 capability。
- adapter timeout 结果未知时按稳定 key/source operation ID读取确认。

## 非目标

- 不保存 mutation history；Trust ledger 负责。
- 不读取 Entity body。
- 不提供整表 load/store。

## TODO

1. Relocation 是否需要 active/pending 双 pointer record。
2. Reconciliation report、repair approval 与 maintenance capability 的 batch/expiry 参数。
3. 用户 authorized list 是否进入任何管理 API；若不需要可在实现 review 时删除，但不能拿 maintenance list 代替。
