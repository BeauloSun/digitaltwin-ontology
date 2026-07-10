# 核心标识符

> 对应未来文件：`backend/src/core/ids.rs`

## 职责

集中定义后端核心使用的稳定逻辑 ID、版本号和时间类型，防止不同领域把裸 `String` 混用。MVP 从第一天引入 `TenantId`，所有租户业务对象的唯一键都必须包含租户边界。

## 数据结构与不变量

```rust
pub struct TenantId(String);
pub struct TopicId(String);
pub struct PropertyId(String);
pub struct SubtypeId(String);
pub struct CapabilityId(String);
pub struct TaxonomyId(String);
pub struct EntityId(String);
pub struct ConnectionTypeId(String);
pub struct ConnectionId(String);
pub struct ConnectionDraftId(String);
pub struct ContextScopeId(String);
pub struct ContextMembershipId(String);
pub struct ResourceId(String);
pub struct ResourceBindingId(String);
pub struct UploadId(String);
pub struct ObjectId(String);
pub struct ObjectStoreId(String);
pub struct ExternalSystemId(String);
pub struct ActorId(String);
pub struct SessionId(String);
pub struct PermissionScopeId(String);
pub struct RoleId(String);
pub struct PermissionId(String);
pub struct PolicyId(String);
pub struct GovernanceProfileId(String);
pub struct TrustEventId(String);
pub struct OperationId(String);
pub struct EventStreamId(String);
pub struct ActionId(String);
pub struct ActionExecutionId(String);
pub struct CalculationId(String);
pub struct CalculationRunId(String);
pub struct ProjectionId(String);
pub struct ViewId(String);
pub struct SchemaProfileId(String);
pub struct DatabaseId(String);
pub struct StorageLocationId(String);
pub struct RequestId(String);
pub struct CorrelationId(String);
pub struct RuntimeEventId(String);
pub struct AiSessionId(String);
pub struct OutboxEventId(String);
pub struct WorkerId(String);
pub struct IdempotencyKey(String);
pub struct IdempotencyScope(String);
pub struct ContentHash(String);

pub struct Revision(u64);
pub struct SchemaVersion(u64);
pub struct EntityVersion(u64);
pub struct AggregateVersion(u64);
pub struct EventSequence(u64);
pub struct ProjectionVersion(u64);
pub struct ProjectionSchemaVersion(u32);
pub struct ObjectKeyPolicyVersion(u32);
pub struct IdentityDerivationKeyVersion(u32);
pub struct Timestamp(/* UTC instant */);

pub struct TenantKey<I> {
    tenant_id: TenantId,
    id: I,
}
```

- ID 是不可变的逻辑标识，不等于显示名称，也不等于数据库主键类型。
- 租户数据的查找键必须是 `TenantKey<I>` 或显式的 `(TenantId, I)`；禁止只按 `EntityId` 等业务 ID 查询。
- 持久化 ID 使用字符串 newtype，MVP 不引入 `u64` 分配器；未来可增加仅运行时使用的 handle。
- `Revision`、`EntityVersion`、`EventSequence` 单调递增且不得回退。
- 时间统一为 UTC；格式化和时区转换属于 API/前端。
- `IdempotencyKey`、`ContentHash`、`PhysicalNamespace` 和 `PhysicalKey` 是经过校验的值类型，不与逻辑 ID 混用。

## 接口伪代码

```rust
impl EntityId {
    pub fn parse(raw: &str) -> Result<Self, IdError>;
    pub fn as_str(&self) -> &str;
}

impl<I> TenantKey<I> {
    pub fn new(tenant_id: TenantId, id: I) -> Self;
    pub fn tenant_id(&self) -> &TenantId;
    pub fn id(&self) -> &I;
}

impl EntityVersion {
    pub(crate) fn next(self) -> Result<Self, VersionOverflow>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| ID 类型及只读访问器 | `pub` | domain、ports、services、adapter 共用 |
| `TenantKey::new` | `pub` | 所有入口都必须显式携带租户 |
| ID 内部字符串字段 | private | 禁止构造未校验 ID |
| 版本递增 | `pub(crate)` | 只能由领域/service mutation 使用 |
| 数据库内部 BSON/ObjectId 转换 | adapter private | 不得污染核心类型 |

## 依赖允许与禁止

允许依赖 Rust 标准库，以及经确认的 UUID/ULID、时间库抽象。禁止依赖 HTTP、Tokio、MongoDB、S3/MinIO SDK；禁止在本文件定义业务显示名称或数据库 namespace。

## 读写流程与并发

API 在认证后得到 `TenantId`，请求路径中的业务 ID 与之组合成租户键，再进入 service。Store 的每个方法都再次接收租户键。版本和事件序号通过 CAS/唯一索引仲裁，并发失败返回 conflict，不自动覆盖。

## 非目标

- 不负责 ID 的展示格式和本地化。
- 不决定 MongoDB `_id` 或对象存储 key 的具体编码。
- 不提供跨租户“全局查询”便利函数。

## TODO

- 确认用户可见 slug 与系统 ID 的语法和最大长度。
- 确认 UUID、ULID 或带前缀 ULID 的统一生成策略。
- 明确系统级 metadata 是否使用保留的 `system` tenant，还是独立 `GlobalKey`。
- 定义 canonical serialization，供 Trust hash 使用。
- ID 清单随新领域文件增加时必须集中更新；领域模块不得自行重复定义同名 newtype。
