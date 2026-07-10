# 共享控制面值类型

> 对应未来文件：`backend/src/core/control.rs`
> 状态：架构草案；为 operation、permission、trust、projection 与 runtime event 提供无领域依赖的共同词汇。

## 职责

- 定义跨 domain/port 使用、但不属于某个聚合的 operation target、runtime/projection subject、状态与 projection kind。
- 固定 `trust -> permission -> core` 的单向依赖；Permission 不引用 Trust 类型，双方不为共享 enum 形成 domain 环。
- 给 capability authenticator、Store marker、outbox 与 projection checkpoint 提供稳定 canonical representation。

## 数据结构与不变量

```rust
pub enum TargetRef {
    Operation(OperationId),
    Topic(TopicId),
    ConnectionType(ConnectionTypeId),
    Action(ActionId),
    Calculation(CalculationId),
    View(ViewId),
    Policy(PolicyId),
    Entity(EntityId),
    Connection(ConnectionId),
    ConnectionDraft(ConnectionDraftId),
    ContextScope(ContextScopeId),
    ContextMembership(ContextMembershipId),
    Upload(UploadId),
    Resource(ResourceId),
    ResourceBinding(ResourceBindingId),
    ActionExecution(ActionExecutionId),
}

pub enum SubjectRef {
    Operation(OperationId),
    Entity(EntityId),
    Connection(ConnectionId),
    ContextScope(ContextScopeId),
    Upload(UploadId),
    Resource(ResourceId),
    ResourceBinding(ResourceBindingId),
    Projection(ProjectionId),
    AiSession(AiSessionId),
}

pub enum OperationOutcomeKind { Committed, Failed }

pub enum OperationState {
    Reserved,
    AwaitingAuthorizedRetry,
    IntentRecorded,
    Applying,
    PostCommitPending,
    Committed,
    Projecting,
    Completed,
    Failed,
    RecoveryRequired,
    ManualReview,
}

pub enum PostCommitMarkerKind {
    UploadSessionCompleted,
    CommittedOutboxEnqueued,
}

pub enum ProjectionKind {
    Display,
    SearchEntity,
    ContextMembership,
    ResourceSummary,
}

pub enum RuntimeEventType {
    OperationAccepted,
    OperationProgress,
    OperationCompleted,
    OperationFailed,
    ProjectionUpdated,
    EntityUpdated,
    ConnectionUpdated,
    ResourceUpdated,
    AiMessageDelta,
    AiEvidenceAdded,
    AiToolProgress,
    AiActionProposed,
    AiMessageCompleted,
    AiMessageFailed,
    ResyncRequired,
    Heartbeat,
}

pub struct RecoveryStepId(String);

/// 对外可安全暴露的稳定 operation failure code；内部 adapter/error 文本不能构造。
pub struct PublicOperationErrorCode(String);

pub struct RecoveryStepDescriptor {
    step_id: RecoveryStepId,
    target: TargetRef,
    payload_fingerprint: ContentHash,
}

pub struct SourceCheckpoint {
    stream_id: EventStreamId,
    sequence: EventSequence,
}
```

- 每个 `TargetRef`/`SubjectRef` 必须与外层显式 `TenantId` 一起使用；这些 enum 不提供跨租户 lookup。
- `TargetRef::Operation` 是 operation-status/audit 授权的中立目标词汇；它不授予 operation 控制写，也不让 `core/control` 依赖 OperationStore/Permission/Trust。
- variant 名与 canonical tag 是持久化/签名协议，改名或改变含义需要 schema version/migration。
- `OperationState` 的 allowed transition table 由 OperationStore/TrustGateway 定义；本文件不提供任意 `next()`。
- `PostCommitMarkerKind::CommittedOutboxEnqueued` 是每个 committed mutation 的基础 operational marker，只有相同 deterministic outbox event durable 后才能 ack；它不表示 projection 已完成。required projection 使用独立、带 source+destination 的 barrier，而不是把 checkpoint 塞进这个 enum。
- `ProjectionKind` 是基础设施级稳定类别，不等于任意租户业务 view 名；custom view 仍由 metadata ID 表达。
- `RuntimeEventType` 是公开 runtime event 的 Rust 稳定 tag 集；wire 名使用显式 canonical mapping（例如 `OperationAccepted -> "operation.accepted"`），不能依赖 variant 的 `Debug`/serde 默认改名。它不包含内部 `OperationOutboxKind` 或 TrustEvent phase。
- `RecoveryStepId` 是 recovery plan 内稳定、版本化的步骤 ID，例如 `entity.body.insert.v1`；retry、滚动部署和不同 worker 对同一 plan 必须得到相同 ID，不能使用 Vec 下标或临时随机数。
- `RecoveryStepDescriptor.payload_fingerprint` 对该 step 的 versioned canonical payload 计算；descriptor 本身不放入 payload，避免自引用。外层 `OperationRecoveryPlan.plan_hash` 再覆盖完整 step envelope。
- `RecoveryStepDescriptor.target` 必须是该 step 实际允许修改的唯一业务 target；一个多记录 plan 使用多个 descriptor，而不是给 worker 一个可改任意 Store 的 root grant。
- `SourceCheckpoint` 只在同一 stream 内比较 sequence，不比较不同 stream 的裸序号。

## 接口设计

```rust
impl TargetRef {
    pub fn stable_kind(&self) -> &'static str;
    pub fn stable_id(&self) -> &str;
}

impl SubjectRef {
    pub fn stable_kind(&self) -> &'static str;
    pub fn stable_id(&self) -> &str;
}

impl RuntimeEventType {
    pub fn stable_tag(&self) -> &'static str;
}

impl RecoveryStepId {
    pub fn parse(raw: &str) -> Result<Self, ControlValueError>;
    pub fn as_str(&self) -> &str;
}

impl PublicOperationErrorCode {
    pub(crate) fn from_allowlisted(raw: &str)
        -> Option<Self>;
    pub fn as_str(&self) -> &str;
}

impl RecoveryStepDescriptor {
    pub(crate) fn new(step_id: RecoveryStepId, target: TargetRef,
                      payload_fingerprint: ContentHash) -> Self;
    pub fn step_id(&self) -> &RecoveryStepId;
    pub fn target(&self) -> &TargetRef;
    pub fn payload_fingerprint(&self) -> &ContentHash;
}

impl SourceCheckpoint {
    pub fn new(stream_id: EventStreamId, sequence: EventSequence) -> Self;
    pub fn stream_id(&self) -> &EventStreamId;
    pub fn sequence(&self) -> EventSequence;
}
```

## 可见性

- enums/value objects 与只读 accessor 为 `pub`，供 domain、ports、services 和 adapters 共享；`RecoveryStepDescriptor` 的 checked constructor 为 `pub(crate)`。
- canonical tag table 与 serde/canonical codec helper 为 `pub(crate)`/private。
- 任何状态转换、capability 签发或数据库 codec 均不在此公开。

## 依赖允许与禁止

只允许依赖 `core/ids.rs` 和标准集合/排序语义。禁止依赖 permission、trust、任一业务 domain、ports、HTTP、Tokio、Mongo/S3 或 crypto signer。

## 非目标

- 不定义业务 aggregate、permission policy、TrustEvent、projection payload 或 REST DTO。
- 不签发 proof/capability，不决定 operation transition 或 projector destination。

## TODO

1. `ProjectionKind` 第一批全集与向后兼容 tag。
2. Target/Subject 新 variant 的 schema-version 与 unknown-variant 处理。
3. Operation allowed-transition table 是否另行生成测试矩阵。
4. `RuntimeEventType` 与 `contracts/runtime_events.schema.json` 生成同源 tag table，避免 Rust/schema 漂移。
