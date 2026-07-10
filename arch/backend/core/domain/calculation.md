# Derivation / Calculation 领域模型

> 对应未来文件：`backend/src/domain/calculation.rs`

## 职责

表达基于已有事实推导新事实的无副作用计算，包括公式、聚合、规则、图查询和未来 AI inference。Calculation 改变的是派生输出，不代表主动业务操作。

## 数据结构与不变量

```rust
pub struct CalculationDefinition {
    tenant_id: TenantId,
    id: CalculationId,
    kind: CalculationKind,
    scope_topic_id: TopicId,
    input_bindings: Vec<InputBinding>,
    output_binding: OutputBinding,
    executable: ExecutableFormula,
    policy: ExecutionPolicy,
    active_version: FormulaVersion,
    status: DefinitionStatus,
    revision: Revision,
}

pub struct ExecutionPolicy {
    purity: Purity,
    side_effects_allowed: False,
    deterministic: bool,
    cacheable: bool,
    recompute_policy: RecomputePolicy,
}

pub struct CalculationRun {
    tenant_id: TenantId,
    id: CalculationRunId,
    calculation_id: CalculationId,
    target_entity_id: EntityId,
    input_snapshot_hash: ContentHash,
    output: PropertyValue,
    output_hash: ContentHash,
    formula_version: FormulaVersion,
    source_operation_id: OperationId,
}
```

- handler 只读声明输入，`side_effects_allowed` 恒为 false。
- 正式输出必须包含 calculation ID/version、input snapshot hash、FactKind、TrustEvent。
- LaTeX 仅用于展示；执行使用版本化 DSL/AST。
- 普通 `update_property` 不能覆盖 calculated fact。
- AI 只能生成 CalculationDraft，不能直接发布 definition。

## 接口伪代码

```rust
pub(crate) fn resolve_inputs(
    definition: &CalculationDefinition,
    target: &Entity,
    context: &AuthorizedRead,
) -> Result<CalculationInputs, CalculationError>;

pub(crate) fn evaluate(
    definition: &CalculationDefinition,
    inputs: &CalculationInputs,
) -> Result<CalculatedOutput, CalculationError>;

pub(crate) fn build_run(output: CalculatedOutput,
                        intent: &RecordedIntent) -> Result<CalculationRun, CalculationError>;
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| definition/run/explanation 只读数据 | `pub` | metadata、查询、Display 使用 |
| input resolve/evaluate/build | `pub(crate)` | 由计算用例编排 |
| DSL AST 内部执行节点 | private | 防止成为不稳定公共 API |
| AI draft publish | private/未来审批 service | MVP 禁止直接发布 |

## 依赖允许与禁止

允许依赖 Entity/PropertyValue、Graph 只读查询抽象、RecordedIntent。禁止依赖 Action handler、任意网络/文件副作用、Mongo pipeline；AI model 只能通过未来受控 handler port。

## 读写流程与并发

事件/手动触发后读取 definition 和已授权输入；独立输入可有界并行读取。计算输出先形成可验证 hash/run，再经 Trust 流程写入派生 PropertyFact 和 CalculationRun。相同 definition version + input hash 可幂等命中缓存；旧 run 不得覆盖更高 input version。

## 非目标

- MVP 不实现 Formula Studio、通用 AI inference 或模拟器。
- 不承担人工状态修改、通知或设备操作。
- 不直接生成 UI 图表。

## TODO

- MVP DSL/AST 的最小语法与 Decimal/日期语义。
- CalculationRun 的 store 归属；当前可由 Metadata/Projection 扩展端口承载，后续单独拆 port。
- dependency graph、循环检测和级联重算上限。
- DerivedValueOverride 的审批与有效期模型。
- 计算结果与 Entity CAS 冲突时的重试/废弃规则。
