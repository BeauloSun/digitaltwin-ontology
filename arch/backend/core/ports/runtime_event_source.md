# Runtime Event Source Port

> 对应未来文件：`backend/src/ports/runtime_event_source.rs`
> 状态：架构草案；为 SSE 提供权限范围内的 publish/subscribe/replay 抽象。

## 职责

- 发布符合 `runtime_events.schema.json` 的 runtime event。
- 按 tenant/subject/session 订阅和有限 replay。
- 提供有界 stream、背压、去重 ID 和 resync signal。

## 数据结构

```rust
use crate::core::control::{RuntimeEventType, SubjectRef};

pub struct RuntimeStreamEpoch(String);

pub struct RuntimeEvent {
    event_id: RuntimeEventId,
    event_type: RuntimeEventType,
    schema_version: u32,
    tenant_id: TenantId,
    stream_epoch: RuntimeStreamEpoch,
    subject: SubjectRef,
    sequence: u64,
    occurred_at: Timestamp,
    correlation_id: CorrelationId,
    payload: CanonicalJson,
}

pub struct RuntimeEventDraft {
    event_id: RuntimeEventId,
    event_type: RuntimeEventType,
    schema_version: u32,
    tenant_id: TenantId,
    subject: SubjectRef,
    source_operation_id: Option<OperationId>, // internal authorization input; not serialized publicly
    occurred_at: Timestamp,
    correlation_id: CorrelationId,
    payload: CanonicalJson,
}

pub struct EventSubscription {
    tenant_id: TenantId,
    subjects: Vec<SubjectRef>,
    event_types: BTreeSet<RuntimeEventType>,
    resume: Option<RuntimeResumeCursor>,
}

pub struct RuntimeResumeCursor {
    stream_epoch: RuntimeStreamEpoch,
    event_id: RuntimeEventId,
}
```

## 接口

```rust
#[async_trait::async_trait]
pub trait RuntimeEventSource: Send + Sync {
    fn stream_epoch(&self) -> &RuntimeStreamEpoch;
    async fn publish(&self, access: &RuntimePublishCapability,
                     draft: RuntimeEventDraft)
        -> Result<RuntimeEvent, RuntimeEventError>;
    async fn subscribe(&self, access: &AuthorizedQuery<EventSubscription>)
        -> Result<RuntimeEventStream, RuntimeEventError>;
}

pub trait RuntimePublishCapabilityIssuer: Send + Sync {
    fn issue_for_operation(&self, source_operation_id: &OperationId,
                           draft: &RuntimeEventDraft)
        -> Result<RuntimePublishCapability, RuntimeEventError>;
    fn issue_for_ai_session(&self, session_id: &AiSessionId,
                            draft: &RuntimeEventDraft)
        -> Result<RuntimePublishCapability, RuntimeEventError>;
}
```

## 不变量

- source 启动时确定一个 `stream_epoch`；producer/draft/capability 都不能指定或覆盖它。source 在接受 draft 时按 `(stream_epoch, tenant, subject)` 原子分配单调 sequence；同一 epoch 内相同 event ID retry 返回原 sequence/event，协议整体 at-least-once。
- delivery/dedup identity 是 `(stream_epoch, event_id)`。稳定业务 event ID 可以在新 epoch 重现；客户端在完成 resync 前不能把它与旧 epoch delivery 合并。
- subscription capability 绑定 tenant、subjects、event types、resume cursor 和 replay budget。resume epoch 与当前 source epoch 不一致时必须返回 `ResyncRequired { previous_epoch, current_epoch }`，不得在新 epoch 中猜测旧 event ID 的位置或静默从头 replay。
- TrustEvent 原文不属于 RuntimeEvent。
- `OperationOutboxEvent`/`internal_payload` 原文不属于 RuntimeEvent；调用者必须先完成显式 allowlist 映射。
- 本 port 不定义第二份 event-type enum；publish、subscription、Permission capability 和 wire mapper 都使用 `core/control.rs` 的唯一 `RuntimeEventType::stable_tag()`。新增 type 必须先同步公开 schema/canonical tag table。
- 慢消费者使用有界 buffer，超限发送 resync/断开。

## 可见性与依赖

- trait/event/epoch/resume/subscription/error 为 `pub` SPI；epoch 是不透明、不可由客户端选择的值。
- stream internals、subscriber registry、replay cursor private。
- 允许依赖 core IDs/control、permission capability 和 canonical payload。禁止依赖 HTTP SSE frame、Mongo driver、AI provider、业务 Store 或内部 outbox envelope。

## 非目标

- 不保存业务事实或 TrustEvent，不执行 permission policy、projection 或 HTTP frame encoding。
- 不保证 exactly-once、跨 subject/epoch 全局顺序或无限 replay。

## TODO

1. 多实例 durable source：共享一个 durable epoch，并对 `(epoch, tenant, subject)` 使用原子 allocator/单 partition owner；发生不可恢复的 allocator/replay reset 时轮换 epoch 并强制 resync。
2. Audience/permission change 的长连接撤销。
