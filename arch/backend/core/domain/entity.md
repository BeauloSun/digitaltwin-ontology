# Entity 领域模型

> 对应未来文件：`backend/src/domain/entity.rs`

## 职责

表达 Topic 下具体对象的当前、有界业务状态。Entity 逻辑拥有首屏/常用读取所需且生命周期一致的当前 `PropertyFact`，但不拥有 connection、resource、trust history、display projection 或 storage addressing。

## 数据结构与不变量

```rust
pub struct EntityKey {
    tenant_id: TenantId,
    entity_id: EntityId,
}

pub struct Entity {
    key: EntityKey,
    topic_id: TopicId,
    schema_version: SchemaVersion,
    title: String,
    business_status: String,
    lifecycle: EntityLifecycle,
    subtype_ids: BTreeSet<SubtypeId>,
    capability_ids: BTreeSet<CapabilityId>,
    taxonomy_ids: BTreeSet<TaxonomyId>,
    properties: BTreeMap<PropertyId, PropertyFact>,
    permission_scope_id: Option<PermissionScopeId>,
    version: EntityVersion,
    audit: AuditMetadata,
}

pub enum EntityLifecycle { Active, Archived }
```

`PropertyBag`、`PropertyFact`、`PropertyValue` 和 input 类型统一从 `domain/property.rs` 导入，本文件不重复定义第二套值模型。

- Entity、其 Topic 和所有 EntityRef 默认属于同一 tenant；跨租户引用必须由未来 federation 模型显式表达。
- PropertyFact 数量受 Topic schema 限制，是当前事实，不是无限历史。
- 创建时必须满足 `required_on_create`；更新和重建只校验现存事实的类型与来源，后续必填由 status/governance rule 明确约束，不能误把 `required_on_create` 当成永久不可删除。
- subtype、capability、taxonomy assignment 是 Entity 当前、有界状态；其定义和关系网络不嵌入 Entity。
- `calculated_fact` 不能被普通 update command 覆盖；只能重算或创建显式 override。
- version 通过 CAS 单调递增；失败 mutation 不改变内存对象。
- 归档不等于物理删除。

## 接口伪代码

```rust
impl Entity {
    pub fn key(&self) -> &EntityKey;
    pub fn topic_id(&self) -> &TopicId;
    pub fn properties(&self) -> &PropertyBag;
    pub fn version(&self) -> EntityVersion;

    pub(crate) fn create(cmd: CreateEntity, topic: &TopicDefinition,
                         intent: &RecordedIntent) -> Result<Self, EntityError>;
    pub(crate) fn update_property(&self, cmd: UpdateProperty, topic: &TopicDefinition,
                                  intent: &RecordedIntent) -> Result<EntityChanged, EntityError>;
    pub(crate) fn archive(&self, expected: EntityVersion,
                          intent: &RecordedIntent) -> Result<EntityChanged, EntityError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| Entity 只读视图、PropertyValue/FactKind | `pub` | 查询、port、adapter 共用 |
| command/query 输入 | `pub` | driving adapter 映射使用 |
| mutation | `pub(crate)` | 只允许 EntityService 在授权与 Trust 流程中调用 |
| 字段、Fact 构造器、version setter | private | 防止伪造 provenance/trust/version |
| snapshot rehydrate | `pub(crate)` | EntityStore adapter 使用且必须重新校验 |

## 依赖允许与禁止

允许依赖 IDs、Property 模块、Topic schema、RecordedIntent。禁止依赖 Connection/Resource/StoragePointer、MongoDB、HTTP、Display model；禁止由客户端提交 actor、operation ID 或 fact source 作为可信值。

## 读写流程与并发

读：Permission 允许后由 StorageRegistry 解析位置，EntityStore 按租户键读取并 rehydrate；连接和资源由上层按需并行查询。写：EntityService 读取 Topic 和 Entity，校验 command，获取授权，提交可信操作，以 expected version CAS 保存，随后更新投影。独立读取可由 service 使用 `try_join!`，有因果依赖的写步骤不得并行。

## 非目标

- 不保存连接数组、资源数组、审计历史或数据库位置。
- 不执行图遍历、权限判断或 UI 组装。
- 不把每个 Topic 编译成 Rust struct/class。

## TODO

- 当前 PropertyFact 在 MongoDB 是嵌入 `entities` 还是拆 `property_values`；领域接口不得受物理布局影响。
- 定义 property 数量/文档大小上限和冷属性拆分策略。
- 明确 archive、restore、purge 的治理规则。
- 定义 Entity schema migration 和旧版本读取行为。
- 确认 `title`/`business_status` 是 envelope 固定字段还是系统 PropertyDefinition。
- 定义 Subtype/Capability/Taxonomy assignment 的数量上限、schema composition 和治理入口。
