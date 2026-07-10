# Topic 与 Schema 领域模型

> 对应未来文件：`backend/src/domain/topic.rs`

## 职责

表达“某类对象允许拥有什么”的版本化定义。Topic 是业务类别/语义协议，不是 Rust 业务 class，也不持有 Entity、连接、资源或物理存储位置。

## 数据结构与不变量

```rust
pub struct TopicKey {
    tenant_id: TenantId,
    topic_id: TopicId,
}

pub struct TopicDefinition {
    key: TopicKey,
    metadata: TopicMetadata,
    schema_version: SchemaVersion,
    revision: Revision,
    status: TopicStatus,
    properties: BTreeMap<PropertyId, PropertyDefinition>,
    allowed_connection_type_ids: BTreeSet<ConnectionTypeId>,
    allowed_action_ids: BTreeSet<ActionId>,
    allowed_view_ids: BTreeSet<ViewId>,
    default_governance_profile_id: Option<GovernanceProfileId>,
    default_permission_policy_id: Option<PolicyId>,
}

pub struct TopicMetadata {
    name: TopicName,
    display_name: String,
    description: Option<String>,
    ai_description: Option<String>,
}

pub enum TopicStatus { Draft, Active, Deprecated }
```

`PropertyDefinition` 与 `PropertyBag` 从中立的 `domain/property.rs` 导入；Topic 拥有 definitions 的集合与 schema version，不反向依赖 Entity。

MVP 基线：在领域聚合中由 Topic 逻辑拥有数量有界、生命周期一致的 `PropertyDefinition`，这样一次 schema 校验可保持一致；持久化 adapter 将来可以拆 collection，但必须原子重建同一 Topic schema snapshot，不能暴露独立 property mutation。ConnectionType、Action、View、Policy、Calculation 等生命周期不同，只保存稳定 ID 引用。

- `TopicKey` 在租户内唯一，ID 不因改名变化。
- 属性 key 在同一 Topic/schema version 内唯一。
- Active 版本不可原地做破坏性 schema mutation；变更应产生新 schema version。
- 每次成功 command 只递增一次 revision；校验失败不得产生半更新。
- 引用的外部 definition 必须属于同一租户，或是允许引用的系统定义。

## 接口伪代码

```rust
impl TopicDefinition {
    pub fn key(&self) -> &TopicKey;
    pub fn schema_version(&self) -> SchemaVersion;
    pub fn property(&self, id: &PropertyId) -> Option<&PropertyDefinition>;

    pub(crate) fn create(cmd: CreateTopic) -> Result<Self, TopicError>;
    pub(crate) fn apply(&self, cmd: TopicChange, expected: Revision)
        -> Result<TopicChanged, TopicError>;
    pub(crate) fn activate(&self, expected: Revision) -> Result<TopicChanged, TopicError>;
    pub(crate) fn deprecate(&self, expected: Revision) -> Result<TopicChanged, TopicError>;
}

pub(crate) fn validate_property_facts(
    topic: &TopicDefinition,
    facts: &PropertyBag,
    mode: ValidationMode,
) -> Result<(), TopicValidationError>;
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| 只读 Topic/Property 类型与 getter | `pub` | 供 service、port 和 adapter 交换语义 |
| command/result 类型 | `pub` | HTTP adapter 可映射到用例输入，但不直接反序列化领域对象 |
| create/apply/activate/deprecate | `pub(crate)` | 只能由 TopicService 调用 |
| 字段与单步 mutation helper | private | 保持 schema/version 不变量 |
| persistence snapshot 转换 | `pub(crate)` | 仅 Store adapter 边界使用 |

## 依赖允许与禁止

允许依赖 `core/ids`、`domain/property` 值类型和标准集合。禁止依赖 Entity、GraphStore、Mongo、HTTP、Tokio、Display DTO；Topic 不知道 Entity 存在哪里。

## 读写流程与并发

读取由 `TopicService -> MetadataStore` 完成。写入先授权，校验外部 definition 引用，构造 TrustOperation，再通过 revision CAS 保存并形成 TrustEvent。创建 Entity 时读取已激活的 Topic schema 并验证 PropertyFact；schema 读取可缓存，但必须按 schema version 命中。

## 非目标

- 不硬编码 Customer、Task、Project 等业务类。
- 不拥有 Topic 下所有 Entity。
- 不管理 connection edge、resource binding、projection 或 StoragePointer。
- 不执行前端渲染。

## TODO

- 定义兼容/破坏性 schema diff 与 migration policy。
- Subtype、Capability、Taxonomy 在 MVP 是完整模型还是只保留 ID。
- 系统 Topic 与租户 Topic 的引用规则。
- Active schema 的 draft/publish/rollback 流程。

`PropertyDefinition` 的逻辑所有权已固定在 Topic aggregate；改变它需要新的 schema-publication ADR，不能由数据库布局反向改变领域边界。
