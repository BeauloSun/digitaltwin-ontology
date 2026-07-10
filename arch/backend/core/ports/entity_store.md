# Entity Store Port

> 对应未来文件：`backend/src/ports/entity_store.rs`

## 职责

持久化 Entity 当前 snapshot，并提供受限、可分页的实体查询。它不保存连接、资源、TrustEvent 或无限历史；物理查询实现隐藏在 adapter 后。

## 数据结构与不变量

```rust
pub struct EntitySnapshot { /* Entity 的完整可重建当前状态 */ }

pub struct EntityInsertRecovery {
    location: StoragePointer,
    snapshot: EntitySnapshot,
}

pub struct EntityQuery {
    tenant_id: TenantId,
    topic_id: Option<TopicId>,
    lifecycle: Option<EntityLifecycle>,
    property_filters: Vec<SupportedPropertyFilter>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}
```

- 所有读取/写入携带 tenant、授权上下文；不得只按 EntityId 查询。
- insert 不覆盖，replace/delete 必须带 expected `EntityVersion`。
- snapshot 必须足以经 Topic schema 重建 Entity；Store 不跳过 rehydrate validation。
- 查询只接受白名单化领域 filter，不接受 BSON/SQL/raw expression。
- 默认不物理删除，purge 为未来治理用例。
- `EntityInsertRecovery` 是 `entity.body.insert.v1` 的唯一 typed payload；canonical fingerprint 同时覆盖 location 与完整 snapshot，target 从 snapshot 的 tenant/entity 派生。它不能表达 replace/archive。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait EntityStore: Send + Sync {
    async fn get(&self, access: &AuthorizedRead,
                 key: &EntityKey, location: &StoragePointer)
        -> Result<Option<EntitySnapshot>, EntityStoreError>;
    async fn insert(&self, access: &AuthorizedWrite,
                    location: &StoragePointer, snapshot: EntitySnapshot)
        -> Result<(), EntityStoreError>;
    async fn recover_insert(&self,
                    step: &AuthorizedRecoveryStep<EntityInsertRecovery>)
        -> Result<(), EntityStoreError>;
    async fn replace(&self, access: &AuthorizedWrite,
                     location: &StoragePointer, snapshot: EntitySnapshot,
                     expected: EntityVersion) -> Result<(), EntityStoreError>;
    async fn query(&self, access: &AuthorizedQuery<EntityQuery>)
        -> Result<Page<EntitySnapshot>, EntityStoreError>;
}


impl recovery_step_sealed::Sealed for EntityInsertRecovery {}

impl EntityInsertRecovery {
    pub(crate) fn new(location: StoragePointer, snapshot: EntitySnapshot)
        -> Result<Self, EntityStoreError>;
    pub fn location(&self) -> &StoragePointer;
    pub fn snapshot(&self) -> &EntitySnapshot;
}

impl RecoveryStepPayload for EntityInsertRecovery {
    fn step_id() -> RecoveryStepId; // entity.body.insert.v1
    fn target(&self) -> TargetRef;
    fn encode_canonical(&self) -> Result<CanonicalBytes, RecoveryStepError>;
    fn decode_canonical(bytes: &[u8]) -> Result<Self, RecoveryStepError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait、snapshot、typed query/error | `pub` | adapter 与 services 的 SPI |
| EntityInsertRecovery | `pub` opaque typed payload、checked constructor `pub(crate)` | recovery envelope/Store 共用；客户端不能构造 |
| snapshot 构造 | `pub(crate)` | 仅领域/persistence mapper |
| raw database filter/document | adapter private | 不能泄漏到核心 |
| purge | private/未定义 | MVP 禁止普通调用 |

## 依赖允许与禁止

允许依赖 Entity snapshot、StoragePointer、权限 wrapper、分页。禁止依赖 Graph/Resource model、Mongo/BSON、HTTP；禁止 Store 自己生成 TrustEvent 或绕过 expected version。

## 读写流程与并发

EntityService 先授权并经 StorageRegistry resolve，再调用 get。mutation 在 intent 记录后的 Trust 流程使用 CAS insert/replace；CAS 失败返回 conflict，由 service 决定重新读取，不在 adapter 内无条件自动重试。recovery 只接受 sealed `AuthorizedRecoveryStep<EntityInsertRecovery>`：adapter 用自己的 clock 调 `verify_for`，然后从 `payload()` 取得 location/snapshot；不存在裸 capability overload。query 只接受 PermissionEngine 签发、已绑定 typed query 和 coarse constraints 的 AuthorizedQuery；adapter 应用数据库层 tenant/scope 粗过滤，结果仍由 service 做字段级过滤。

## 非目标

- 不做图遍历或资源联表。
- 不承担业务校验、Action/governance。
- 不提供任意 aggregation 接口。
- 不保存完整版本历史。

## TODO

- 当前 PropertyFact 是单文档嵌入还是拆 collection；port 保持不变。
- StoragePointer 是否应由 EntityStore 内部解析，还是保持显式参数。
- query filter 的 MVP 白名单和索引预算。
- archived Entity 的默认可见性。
- read consistency、timeout 与 cancellation 合约。
