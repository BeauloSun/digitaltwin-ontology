# Property Definition / Value 领域模型

> 对应未来文件：`backend/src/domain/property.rs`
> 状态：架构草案；这是 Topic schema 与 Entity current state 之间的中立值模块，避免双向依赖。

## 职责

- 定义 PropertyDefinition、PropertyDataType、PropertyValue、PropertyInput 和当前 PropertyFact。
- 提供不依赖 Topic/Entity 的单值类型、canonicalization 和 provenance 校验。
- 让 Topic 逻辑拥有 `BTreeMap<PropertyId, PropertyDefinition>`，Entity 逻辑拥有 `PropertyBag`，但二者都复用同一中立类型。

## 数据结构与不变量

```rust
pub struct PropertyDefinition {
    id: PropertyId,
    key: String,
    display_name: String,
    data_type: PropertyDataType,
    required_on_create: bool,
    validation: PropertyValidation,
    searchable: bool,
    ai_visible: bool,
}

pub enum PropertyValue {
    String(String), Boolean(bool), Integer(i64), Decimal(String),
    Date(String), DateTime(Timestamp), Money { amount: String, currency: String },
    Enum(String), Json(CanonicalJson), EntityRef(TenantKey<EntityId>), Null,
}

pub struct PropertyFact {
    value: PropertyValue,
    source: FactSource,
    fact_kind: FactKind,
    confidence_basis_points: Option<u16>,
    calculation_id: Option<CalculationId>,
    formula_version: Option<String>,
    source_operation_id: OperationId,
    updated_at: Timestamp,
    updated_by: ActorId,
}

pub type PropertyBag = BTreeMap<PropertyId, PropertyFact>;
pub type PropertyInputBag = BTreeMap<PropertyId, PropertyInput>;
```

- Decimal/Money 使用 canonical decimal，不使用 `f64`。
- Date/DateTime/JSON/Enum 在进入正式 fact 前完成 canonical validation。
- FactSource、actor、time、operation ID 由可信服务上下文构造，客户端只提交 PropertyInput/value。
- calculated fact 需要 calculation ID/version/input lineage；AI inferred fact需要模型/prompt lineage。
- `Null` 是否允许由 PropertyDefinition 的 validation/nullability 决定；`required_on_create` 只约束创建。

## 接口伪代码

```rust
impl PropertyDefinition {
    pub fn validate_input(&self, input: &PropertyInput)
        -> Result<ValidatedPropertyValue, PropertyError>;
    pub fn validate_fact(&self, fact: &PropertyFact)
        -> Result<(), PropertyError>;
}

pub(crate) fn build_fact(value: ValidatedPropertyValue,
                         provenance: TrustedFactProvenance,
                         intent: &RecordedIntent) -> Result<PropertyFact, PropertyError>;
```

Topic 负责集合级规则（unknown/duplicate/required/schema composition），本文件只负责 definition 与单值/fact 校验。

## 可见性

| 内容 | 可见性 | 原因 |
|---|---|---|
| definitions/value/fact 只读类型 | `pub` | Topic、Entity、ports、adapters 共用 |
| PropertyInput | `pub` | service command 使用 |
| build_fact / TrustedFactProvenance 构造 | `pub(crate)` | 禁止客户端伪造 provenance |
| canonical parser helper | private | 保持稳定表示 |

## 依赖

允许依赖 core IDs、RecordedIntent、canonical JSON/decimal/time 值。禁止依赖 Topic、Entity、Store、HTTP、MongoDB 或 Display。

## 非目标

- 不决定某个 Topic 拥有哪些 property。
- 不保存 property 历史或执行数据库查询。
- 不执行 calculation/action。

## TODO

1. Nullability、enum schema、money currency 和 JSON schema 的最小 MVP。
2. FactSource/FactKind/lineage 的完整 variant。
3. Property extension namespace 与治理状态。
4. Canonical serialization 与 Trust hash 共用规则。

