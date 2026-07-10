# Storage Registry

> 对应未来文件：`backend/src/registry/storage_registry.rs`
> 状态：架构草案；MVP 基线采用 entry-level CAS + 可重建双层内存 cache。

## 职责

提供 Entity 主体数据的常数级逻辑寻址：

```text
TenantId + TopicId + EntityId -> StoragePointer
TenantId + EntityId           -> TopicId + StoragePointer
```

它不读取正文、不选择存储落点，也不作为 REST/MCP API 暴露。

## 数据结构与不变量

```rust
pub(crate) struct StorageRegistry {
    tenants: HashMap<TenantId, TenantAddressSpace>,
    next_generation: u64,
}

struct TenantAddressSpace {
    topics: HashMap<TopicId, TopicAddressSpace>,
    topic_by_entity: HashMap<EntityId, TopicId>,
    generation_by_entity: HashMap<EntityId, CacheGeneration>,
}

struct TopicAddressSpace {
    entities: HashMap<EntityId, CachedRegistryEntry>,
}

struct CachedRegistryEntry {
    pointer: StoragePointer,
    revision: Revision,
    generation: CacheGeneration,
    expires_at: MonotonicDeadline,
}

struct CacheGeneration(u64); // allocated by a process-wide, non-reusing monotonic counter
struct MonotonicInstant(/* process-local monotonic clock value */);
struct MonotonicDeadline(/* process-local monotonic clock value */);

struct CacheLoadGuard {
    tenant_id: TenantId,
    entity_id: EntityId,
    expected_topic_id: Option<TopicId>,
    observed_generation: CacheGeneration,
}

pub(crate) struct RegistryCacheInvalidationEvent {
    event_id: OutboxEventId,
    key: EntityAddressKey,
    kind: RegistryInvalidationKind,
    committed_revision: Revision,
    source_operation_id: OperationId,
    source_event_id: TrustEventId,
}

pub(crate) enum RegistryInvalidationKind {
    Registered,
    Relocated,
    Removed,
}

pub(crate) struct RegistryMaintenanceReport {
    purpose: RegistryMaintenancePurpose,
    scanned: u64,
    cached: u64,
    conflicts: u64,
    next_cursor: Option<Cursor>,
}

impl RegistryCacheInvalidationEvent {
    pub(crate) fn try_from_committed_outbox(event: &OperationOutboxEvent)
        -> Result<Option<Self>, StorageRegistryError>;
}
```

`StoragePointer` 与 `EntityAddressKey` 只从 `core/storage.rs` 导入。

- tenant 是最外层隔离边界，禁止跨 tenant fallback。
- EntityId 在 tenant 内唯一；`topic_by_entity` 与双层 map 必须由同一私有 mutation 一起更新。
- 同一 `(tenant, topic, entity)` 最多一个 active pointer。
- Registry 只表示 Entity body 位置；Topic metadata、Connection、Resource、TrustEvent 和 Projection 均不进入。
- cache 不是 durable truth，可以按 Store entry 重建。
- `CacheGeneration` 只用于本进程的并发防护，不是 durable revision，也不从 outbox payload 复制。即使 entry 当前不存在，`generation_by_entity` 仍短期保留 generation/tombstone，使在途 miss load 无法在 invalidation 后回填旧 pointer。
- generation 由进程级不复用 counter 分配；回收某个 entity tombstone 后再次出现该 key 也必须取得全新 generation，不能从 0 重置。counter 即将溢出时必须 fail closed，并在不存在任何在途 `CacheLoadGuard` 的全新 cache 实例中重新初始化（通常通过进程重启）；不能仅清空 map 后复用旧 generation。
- cache entry 超过 `expires_at` 后绝不能命中；TTL 只限制漏收 invalidation 时的最大陈旧窗口，不能替代 Store revision CAS。
- `expires_at` 使用进程内 monotonic clock/deadline，不使用可能回拨的 wall-clock Timestamp；它不持久化、不跨进程比较。
- committed invalidation event 不携带可直接安装的 pointer。consumer 对 Register/Relocate/Remove 都执行“递增本地 generation + 同时清除主索引和二级索引”；晚到或重复事件最多造成额外 miss，不能把旧 pointer 写回 cache。
- 唯一构造入口 `try_from_committed_outbox` 必须验证 outbox kind 是允许的 committed mutation、source 是 durable committed Trust result，并从版本化 internal payload 解出 key/kind/revision；Lifecycle/failed/progress、字段不匹配或任意 RuntimeEvent 都不能生成 cache invalidation。
- service mutation 必须携带 intent 已 durable 记录的 `AuthorizedWrite` 和 entry expected revision。

## Engine 接口

```rust
impl StorageRegistry {
    fn new() -> Self;
    fn begin_load(&mut self, key: &EntityAddressKey) -> CacheLoadGuard;
    fn begin_load_by_entity(&mut self, key: &TenantKey<EntityId>) -> CacheLoadGuard;
    fn cache_entry(&mut self, guard: CacheLoadGuard,
                   entry: StorageRegistryEntry, expires_at: MonotonicDeadline)
        -> Result<(), StorageRegistryError>;
    fn evict_entry(&mut self, key: &EntityAddressKey, expected: Revision)
        -> Result<(), StorageRegistryError>;
    fn apply_committed_invalidation(&mut self, event: &RegistryCacheInvalidationEvent)
        -> Result<(), StorageRegistryError>;
    fn get(&self, key: &EntityAddressKey, now: MonotonicInstant)
        -> Option<&CachedRegistryEntry>;
    fn get_by_entity(&self, key: &TenantKey<EntityId>, now: MonotonicInstant)
        -> Option<(TopicId, &CachedRegistryEntry)>;
}
```

`cache_entry` 是 compare-generation fill：只有 guard 的 observed generation 仍等于当前 key generation，且 Store entry key/revision 合法时才安装；否则丢弃结果并让 caller 重新 resolve。它不能降低已缓存 revision。`evict_entry` 用于本实例已知成功的 CAS mutation；expected revision 不匹配时仍执行保守 evict + generation bump，再返回诊断冲突，不能为了保留“可能更新”的 cache 而留下旧 pointer。committed outbox consumer 使用 `apply_committed_invalidation`，不依赖 event 到达顺序来安装数据。

没有 `insert_topic/get_topic` metadata 接口。Topic address space 在首条 Entity entry 加载时创建，空后可回收。

## Service 接口

```rust
#[async_trait::async_trait]
pub(crate) trait StorageRegistryAccess: Send + Sync {
    async fn resolve(&self, access: &AuthorizedRead,
                     key: &EntityAddressKey)
        -> Result<StoragePointer, StorageRegistryServiceError>;
    async fn resolve_by_entity(&self, access: &AuthorizedRead,
                               key: &TenantKey<EntityId>)
        -> Result<(TopicId, StoragePointer), StorageRegistryServiceError>;
    async fn register(&self, access: &AuthorizedWrite,
                      entry: NewStorageRegistryEntry)
        -> Result<StorageRegistryEntry, StorageRegistryServiceError>;
    async fn relocate(&self, access: &AuthorizedWrite,
                      entry: StorageRegistryEntry,
                      expected: Revision)
        -> Result<StorageRegistryEntry, StorageRegistryServiceError>;
    async fn remove(&self, access: &AuthorizedWrite,
                    key: &EntityAddressKey, expected: Revision)
        -> Result<(), StorageRegistryServiceError>;
}

#[async_trait::async_trait]
pub(crate) trait StorageRegistryMaintenance: Send + Sync {
    async fn prewarm_topic(&self, access: &SystemReadCapability,
                           query: RegistryMaintenanceQuery)
        -> Result<RegistryMaintenanceReport, StorageRegistryServiceError>;
    async fn reconcile_topic(&self, access: &SystemReadCapability,
                             query: RegistryMaintenanceQuery)
        -> Result<RegistryMaintenanceReport, StorageRegistryServiceError>;
    fn consume_committed_invalidation(&self, event: RegistryCacheInvalidationEvent)
        -> Result<(), StorageRegistryServiceError>;
}
```

`StorageRegistryService<S: StorageRegistryStore>` 实现两个 trait。普通 Entity/Graph/Resource service 只注入 `StorageRegistryAccess`；prewarm/reconciliation worker 只注入 `StorageRegistryMaintenance` 和 scoped system capability。读取 cache miss/过期时回源 Store；持久 mutation 先 CAS Store，成功后更新/失效本地 cache，durable result 后的 committed outbox event 再使其他实例失效。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| StoragePointer / EntityAddressKey | `core/storage.rs` 的 `pub` SPI | ports/adapters 共用，不进入 HTTP |
| StorageRegistry | `pub(crate)` | 不允许外部直接构造或替换 cache |
| cache mutation | private | 保持双索引一致 |
| StorageRegistryAccess | `pub(crate)` | 给 Entity/Graph/Resource service 注入最小能力 |
| StorageRegistryMaintenance | `pub(crate)` | 只给 prewarm/reconciliation worker；不返回给 HTTP/MCP |
| RegistryCacheInvalidationEvent | `pub(crate)`、private fields、validated constructor | committed outbox mapper 与 cache consumer 使用；不进入公开 RuntimeEvent |
| concrete Store/cache handles | private | handler 不可绕过 service |

## 依赖

允许依赖 core IDs/storage、permission capabilities、StorageRegistryStore、只读 committed `OperationOutboxEvent` envelope 和标准 HashMap。禁止依赖 Entity/Connection/Resource 正文、Mongo/S3 SDK、HTTP、公开 RuntimeEvent 或 StoragePlanner policy。

## 读写与并发

- resolve 只接受 `expires_at > now` 的 cache hit。miss/过期先取得 `CacheLoadGuard`，释放锁后调用 Store `get/find_by_entity`，重新加锁时只在 generation 未变化的情况下填充；generation 已变化则丢弃结果并受限重试，不能覆盖 concurrent invalidate。
- Store 返回 NotFound 时默认不创建长期 negative entry；若以后增加 negative cache，也必须携带 generation 与更短 expires_at，并被 Register invalidation 清除。
- `prewarm_topic` 只接受 purpose=Prewarm，`reconcile_topic` 只接受 purpose=Reconciliation；method/purpose 不匹配 fail closed。Prewarm 通过 compare-generation fill，reconciliation 只产出脱敏 report/candidate，不在同一调用中修复 Store。
- register/relocate/remove 由 Store 的唯一索引和 revision CAS 仲裁，不能只依赖内存锁。
- register：durable insert 成功后，本实例按新 revision 安装或失效；正式 result commit 后发 `Registered` invalidation，清除其他实例可能存在的 negative/stale slot。
- relocate：先完成业务 relocation 协议和 Store revision CAS，成功后本实例递增 generation 并 evict，绝不在 CAS 前发布/缓存新 pointer；committed `Relocated` event 使其他实例 evict。Pointer 双读/切换仍由独立 relocation 协议决定。
- remove：Store revision CAS delete 成功后，本实例原子移除 topic/entity 双索引并递增 generation；committed `Removed` event 对其他实例做相同 evict。删除 registry entry 不删除正文，晚到的旧 load 因 generation guard 无法复活 pointer。
- mutation 已写 Store 但 result/outbox 尚未完成时，本实例已经 evict；远端实例最多在 TTL 内保持旧 cache。operation recovery 必须幂等补齐 committed invalidation；需要 read-after-write/强一致的内部调用应绕过 cache或强制 Store revalidate。
- 多实例通过短 TTL + committed outbox invalidation 收敛。重复/乱序 invalidation 只 evict、不安装 pointer，因此安全性不依赖 exactly-once 或全局事件顺序。
- 锁不得跨 network await；先 clone cached entry 再释放锁。
- dangling pointer/body 由 reconciliation 报告并依据 operation ledger 修复，不能自动删除事实。

## 非目标

- 不决定新 Entity 存在哪里。
- 不读取/写入 Entity body。
- 不保存 adjacency、resource index、event stream 或 projection pointer。
- 删除 registry entry 不级联删除正文。

## TODO

1. Cache TTL、generation tombstone retention、topic shard prewarm 和内存预算的部署参数。
2. Pointer relocation 的双读/切换/回滚协议。
3. Dangling pointer reconciliation 的运维入口与 report schema。
4. Committed invalidation transport 使用现有 operation outbox 的具体 mapper/consumer wiring。

entry-level durable CAS、tenant 内 EntityId 唯一和 canonical `/entities/{id}` 已是当前蓝图基线；若 review 要改变，必须同时修改 Store 唯一索引、URL contract 和双索引 cache，不允许 adapter 单方面偏离。
