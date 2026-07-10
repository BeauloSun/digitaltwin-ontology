# Storage Addressing 值模型

> 对应未来文件：`backend/src/core/storage.rs`
> 状态：架构草案；这是 StoragePlanner、StorageRegistry 和 EntityStore 共享的唯一物理寻址类型来源。

## 职责

- 定义数据库无关的 `StoragePointer`、`StorageKind`、`EntityAddressKey`、`ObjectLocator` 和 placement request/result。
- 区分逻辑 ID 与物理位置。
- 防止 registry、planner 和 Store 各自重复定义不兼容 pointer。

## 数据结构与不变量

```rust
pub struct EntityAddressKey {
    tenant_id: TenantId,
    topic_id: TopicId,
    entity_id: EntityId,
}

pub struct StoragePointer {
    database_id: DatabaseId,
    namespace: PhysicalNamespace,
    primary_key: PhysicalKey,
    storage_kind: StorageKind,
}

pub struct PhysicalNamespace(String);
pub struct PhysicalKey(String);

pub struct ObjectLocator {
    object_store_id: ObjectStoreId,
    resource_id: ResourceId,
    object_id: ObjectId,
    key_policy_version: ObjectKeyPolicyVersion,
}

pub enum StorageKind { Document, TableRow, Object, Custom(String) }
pub enum DataKind { EntityBody }
pub enum LogicalId { Entity(EntityId) }
pub enum ResidencyClass { TenantDefault, Region(String), Jurisdiction(String) }

pub struct StorageAllocationId(String);
pub struct StoragePolicyVersion(String);

pub struct StorageAllocationIdentity {
    operation_id: OperationId,
    allocation_id: StorageAllocationId,
    request_fingerprint: ContentHash,
}

pub struct StoragePlacementRequest {
    identity: StorageAllocationIdentity,
    tenant_id: TenantId,
    data_kind: DataKind,
    logical_id: LogicalId,
    size_hint: Option<u64>,
    residency: Option<ResidencyClass>,
}

pub struct StoragePlacementDecision {
    identity: StorageAllocationIdentity,
    pointer: StoragePointer,
    policy_version: StoragePolicyVersion,
    decision_fingerprint: ContentHash,
}
```

- pointer 不包含 credential、client handle 或公开 URL。
- `ObjectLocator` 是稳定、provider-neutral 的逻辑定位符，不含 bucket/physical key；S3 adapter 按 versioned key policy 映射，升级策略时仍可读取旧对象。
- namespace/key 是经过校验的不透明值，不允许路径/查询注入。
- pointer 是内部 SPI，不进入 OpenAPI、DisplayView、前端或 MCP。
- `StorageAllocationId` 是 operation 内稳定的步骤 ID，而不是每次 retry 新生成的随机值；同一 operation 可有多个 allocation，但 `(tenant, operation_id, allocation_id)` 只能绑定一个 canonical request fingerprint。
- request fingerprint 使用版本化 canonical encoding，覆盖 operation/allocation ID、tenant、data kind、logical ID 与 size/residency 约束，但不递归包含 fingerprint 字段自身；相同 allocation identity 携带不同 fingerprint 必须返回 integrity/idempotency conflict。
- decision fingerprint 覆盖 allocation identity、完整 pointer 和 policy version。静态 planner 对同一 identity/request/policy version 必须确定性返回相同 decision；动态 planner 的 `policy_version` 必须包含所采用的容量/健康快照版本，并在同一快照内确定性选择，不能依赖未记录的随机数或遍历顺序。不同快照可能产生不同候选，但最终 decision 由 operation recovery plan 或 durable allocation record 的 CAS winner 冻结，retry 不得重新选择。

## 接口与可见性

- 类型及只读 accessor 为 `pub`，供 ports/adapters 使用。
- 字段、unchecked constructor、physical parsing 为 private/`pub(crate)`。
- `StoragePointerFactory` 只给 planner/adapter，API handler 不可构造。
- `StorageAllocationIdentity` 只由 application service/Gateway 从已确定的 operation ID 和稳定 allocation step 构造；客户端不能提交 operation/allocation identity 或 request fingerprint。

## 依赖

只依赖 core IDs 和经过校验的基础值。禁止依赖 Entity、MongoDB/S3 SDK、HTTP、Topic metadata 或 permission policy。

## 非目标

- 不选择 storage location。
- 不保存 registry entry。
- 不读取 Entity body。

## TODO

1. Composite primary key 的 canonical encoding。
2. Relocation 状态是否需要单独 `StorageRoute` 类型。
3. Physical namespace/key 的最大长度和脱敏 Debug。
4. Storage allocation canonical encoding/version 与未来独立 allocation ledger 的 retention。
