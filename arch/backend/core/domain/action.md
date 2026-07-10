# Action 领域模型

> 对应未来文件：`backend/src/domain/action.rs`

## 职责

表达用户、系统、AI 或外部系统主动改变事实/产生副作用的业务动作。ActionDefinition 是稳定业务语义，执行实现属于未来 ActionHandler/Plugin Runtime。

## 数据结构与不变量

```rust
pub struct ActionDefinition {
    tenant_id: TenantId,
    id: ActionId,
    name: String,
    applicable_topic_ids: BTreeSet<TopicId>,
    input_schema: JsonSchemaRef,
    output_schema: Option<JsonSchemaRef>,
    required_permission_id: PermissionId,
    governance_profile_id: Option<GovernanceProfileId>,
    preconditions: Vec<Precondition>,
    side_effects: Vec<DeclaredSideEffect>,
    trust_required: bool,
    revision: Revision,
    status: DefinitionStatus,
}

pub struct ActionCommand {
    tenant_id: TenantId,
    action_id: ActionId,
    target_entity_id: EntityId,
    input: CanonicalJson,
    expected_target_version: Option<EntityVersion>,
    idempotency_key: IdempotencyKey,
}

/// 正式 execution 的 replay payload；operation/trust 只由外层 receipt 表达。
pub struct ActionResult {
    action_execution_id: ActionExecutionId,
    output: CanonicalJson,
    changed_targets: Vec<TargetRef>,
}
```

- Action 不等于文件路径或任意脚本。
- definition、target 和 actor 必须在同一 tenant 或满足系统定义引用规则。
- 正式状态只能通过允许的 Action/command 改变；input 必须通过 schema、permission、governance、workflow precondition。
- 客户端不能提交 side effects、actor 或 TrustReceipt。
- idempotency key 必须覆盖所有有副作用执行。
- `ActionResult` 不内嵌 operation ID/receipt；`EntityService` 以 `ApplicationMutationOutcome<OperationReceipt<ActionResult>>`（别名 `BuiltinActionOutcome`）表达完成、处理中与稳定失败，避免 receipt 套 receipt。
- definition/target/schema/governance 都是 mutable current state；正式执行在 Trust reservation 前不得读取或据此提前返回 not-found/conflict/validation error。
- ActionExecutionId 必须从 durable operation identity 以 versioned、确定性规则派生，不能在同一 idempotency retry 上重新随机生成。

## 接口伪代码

```rust
/// 只做不依赖数据库/current definition 的语法、大小和 canonical JSON 处理；
/// 可在 Gateway 前调用。
pub(crate) fn canonicalize_action_command_static(
    raw: RawActionCommand,
) -> Result<ActionCommand, ActionError>;

/// 只能在 TrustGateway `apply_after_intent` closure 内调用。
pub(crate) fn validate_action_current_state(
    definition: &ActionDefinition,
    target: &Entity,
    topic: &TopicDefinition,
    input: &CanonicalJson,
    expected_target_version: Option<EntityVersion>,
    governance: GovernanceDecision,
) -> Result<ValidatedAction, ActionError>;

pub(crate) fn plan_side_effects(
    validated: ValidatedAction,
) -> Result<MutationPlan, ActionError>;
```

MVP 的 `create_entity`、`update_property`、`create_connection`、`bind_resource` 可映射为内建 command handler，但仍进入同一个 Permission + Trust 流程。`canonicalize_action_command_static` 不解析 ActionDefinition，也不执行 JSON Schema validation；schema 来自 current definition，所以该 validation 必须留在 `validate_action_current_state`。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| definition、command/result 只读形状 | `pub` | metadata、API 映射和 services 使用 |
| static canonicalize/current-state validate/plan | `pub(crate)` | 应用服务按可信阶段编排 |
| handler 绑定与副作用执行 | private/未来模块 | MVP 不开放任意运行时 |
| actor/proof/trust 字段 | 不在公共 command | 后端注入 |

## 依赖允许与禁止

允许依赖 Topic/Entity 只读模型、Permission/Governance decision 与 core control/ID 类型。禁止依赖 TrustGateway service、shell、Python、HTTP connector、Mongo；禁止 Action 直接调用 Store adapter或签发 capability。`OperationReceipt`/`OperationResultCodec` 的包装与 codec glue 属于 EntityService，不反向放入 domain。

## 读写流程与并发

正式 Action 的执行时序固定为：

```text
authenticate + tenant binding
-> target-level authorize(action_id, target_entity_id)
-> canonicalize_action_command_static + command hash
-> TrustOperationGateway.execute(..., apply_after_intent, no_domain_post_commit)
-> Gateway reserve winner + append intent
-> Acquired only:
     read current ActionDefinition/Entity/Topic/policy
     -> check expected target version, definition status/applicability
     -> input-schema/governance/workflow/uniqueness/domain validation
     -> plan bounded deterministic effects
     -> execute authorized CAS and return AppliedMutation<ActionResult>
-> Gateway result/outbox
-> EntityService maps Completed / InProgress / Failed
```

reservation 前的 authorization 是针对请求中稳定 action/target 的粗粒度执行权限，不读取 ActionDefinition。definition 声明的动态 permission/policy 与 governance 必须在 Acquired closure 内再次 fail closed 校验；它们的拒绝以 `MutationApplyError::Rejected` durable 记录。计划内相互独立的 current-state 读取可在 closure 内并行，但所有写按确定顺序执行。`AppliedMutation` 使用 `CommittedMutationKind::ActionExecuted`，`domain_post_commit = {}` 并配套 `no_domain_post_commit`；若 handler 需要 result 后领域收尾，必须先定义 sealed typed marker，不能捕获首请求栈临时补做。

Gateway 的 `ExistingCompleted` 直接解码原 `ActionResult`；`ExistingPostCommit`、`ExistingInProgress` 与 `ExistingFailed` 分别进入原 operation 的 finalization/status/failure 分支。这些分支不读取 definition/target、不重做 governance、不重新计划或执行 side effect。需要多 target 原子性的 Action 在 MVP 必须限制范围，或先有 versioned typed recovery plan/crash matrix；否则不允许注册为正式 handler。

## 非目标

- 不实现完整 Workflow、Plugin、Automation 或设备控制。
- 不允许 AI 直接执行高风险 Action。
- Calculation 不是 Action，即使二者共享未来 runtime。

## TODO

- MVP 内建 handler registry 放在哪个 service/module。
- GovernanceDecision/Workflow 的最小接口。
- 多副作用 typed recovery plan、失败补偿与 crash matrix；在此之前只允许单一明确 commit 边界。
- Personal Developer Mode 与 Enterprise governed runtime 后续拆分。
- ActionDefinition 版本冻结与 handler artifact 签名。
