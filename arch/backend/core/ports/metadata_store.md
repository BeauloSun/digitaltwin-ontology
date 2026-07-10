# Metadata Store Port

> 对应未来文件：`backend/src/ports/metadata_store.rs`

## 职责

定义 Topic（其 snapshot 包含同版本 PropertyDefinition）、ConnectionType、ActionDefinition、CalculationDefinition 和 Topic 级 ViewConfig 等控制面 metadata 的数据库无关持久化接口。MVP 合并为一个 port，避免为每种 definition 过早拆 Store；语义方法仍必须强类型。

## 数据结构与不变量

```rust
pub enum DefinitionSnapshot {
    Topic(TopicSnapshot),
    ConnectionType(ConnectionTypeSnapshot),
    Action(ActionDefinitionSnapshot),
    Calculation(CalculationDefinitionSnapshot),
    View(TopicViewConfigSnapshot),
}

pub struct MetadataQuery {
    tenant_id: TenantId,
    kind: DefinitionKind,
    status: Option<DefinitionStatus>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}
```

- 所有 key/query 显式包含 TenantId。
- 每种 definition 使用 revision CAS；insert 不能覆盖，replace 必须匹配 expected revision。
- PropertyDefinition 通过 Topic aggregate 的 CAS 一起发布，port 不提供绕过 Topic revision 的独立 property mutation。
- Store 只持久化已由领域重建/验证的 snapshot，不执行业务 schema 决策。
- 返回顺序和 cursor 稳定；limit 有全局上限。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait MetadataStore: Send + Sync {
    async fn get_topic(&self, access: &AuthorizedRead, key: &TopicKey)
        -> Result<Option<TopicSnapshot>, MetadataStoreError>;
    async fn insert_topic(&self, access: &AuthorizedWrite, value: TopicSnapshot)
        -> Result<(), MetadataStoreError>;
    async fn replace_topic(&self, access: &AuthorizedWrite, value: TopicSnapshot,
                           expected: Revision) -> Result<(), MetadataStoreError>;

    async fn get_connection_type(/* typed key */) -> Result<Option<ConnectionTypeSnapshot>, _>;
    async fn get_action(/* typed key */) -> Result<Option<ActionDefinitionSnapshot>, _>;
    async fn get_calculation(/* typed key */) -> Result<Option<CalculationDefinitionSnapshot>, _>;
    async fn get_topic_view(/* typed key */) -> Result<Option<TopicViewConfigSnapshot>, _>;
    async fn get_permission_bundle(&self, access: &SystemReadCapability,
                                   tenant_id: &TenantId,
                                   revision: Option<Revision>)
        -> Result<PermissionBundleSnapshot, MetadataStoreError>;
    async fn list(&self, access: &AuthorizedQuery<MetadataQuery>)
        -> Result<Page<DefinitionSummary>, MetadataStoreError>;
}
```

禁止使用一个接收任意 JSON/BSON 的通用 `put_definition` 替代上述强类型方法。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| `MetadataStore` trait、错误、query/snapshot | `pub` | adapter 实现与 core service 调用 |
| cursor 编解码 | `pub(crate)` | 不成为外部协议 |
| adapter collection/document 类型 | adapter private | 禁止泄漏数据库 |
| raw filter/pipeline | 不存在 | 上层不能注入数据库查询 |

## 依赖允许与禁止

允许依赖 domain snapshot、IDs、AuthorizedRead/Write、分页类型。禁止依赖 BSON、Mongo Collection、HTTP DTO、S3；port 不依赖具体 adapter。

## 读写流程与并发

TopicService/其他 definition service 授权后由 TrustGateway 先 durable 记录 intent并签发 `AuthorizedWrite`，再调用 insert/replace；committed event 后才生成最终 TrustReceipt。并发 publish/edit 由 `(tenant,id,revision)` CAS 仲裁，返回 `Conflict`。独立 definition get 可由 service 有界并行；adapter 必须支持取消安全，不能在 Future drop 后仍悄悄提交写入。

## 非目标

- 不保存 Entity、connection edge、resource blob 或 TrustEvent。
- 不做 schema migration 决策。
- 不把 Mongo collection 结构定义为公共合约。

## TODO

- 若未来把 PropertyDefinition 物理拆为独立 collection，adapter 必须仍原子重建 Topic snapshot；MVP 推荐嵌入 Topic document。
- metadata 是否按类型拆 trait 的规模阈值。
- 系统全局 definition 与 tenant override 的读取优先级。
- 缓存一致性和 revision invalidation。
- 统一 StoreError 的 transient/conflict/corruption 分类。
