# In-memory Runtime Event Source

> 对应未来文件：`backend/src/adapters/in_memory_runtime_events.rs`
> 状态：MVP 单实例 adapter 草案。

## 职责

- 实现 RuntimeEventSource 的进程内 publish/subscribe。
- 为每 tenant/subject 保存有界 replay ring buffer。
- 对每 subscriber 使用有界 queue 和慢消费者策略。

## 数据结构

```rust
pub(crate) struct InMemoryRuntimeEventSource {
    stream_epoch: RuntimeStreamEpoch,
    subjects: RwLock<HashMap<SubjectKey, SubjectBuffer>>,
    limits: RuntimeEventLimits,
}
```

每次进程启动用 CSPRNG 生成新的不透明 `RuntimeStreamEpoch`，在该 adapter 生命周期内不变。锁内完成 `(epoch, event ID)` dedup、`(epoch, tenant, subject)` sequence 分配和 ring-buffer 插入，不跨 await。publish 先验证 RuntimePublishCapability 的 tenant/subject/type/source-operation scope，再由 source 写入当前 epoch；同一 epoch 内相同 event ID retry 复用原 sequence。subscribe 验证 AuthorizedQuery 的 subjects/event types/resume cursor/budget。

## 语义

- at-least-once；source 和 client 都按 `(stream_epoch, event_id)` 去重。
- buffer 超过窗口丢弃最旧 event。
- resume cursor 的 epoch 等于当前 epoch但 event ID 不在窗口时返回 `ResyncRequired(WindowExpired)`。
- resume cursor 的 epoch 不等于当前 epoch时返回 `ResyncRequired(EpochChanged)`，并携带 previous/current epoch；在发送 resync 前不得投递当前 epoch 的业务 event。
- 进程重启会同时丢失 replay buffer并生成新 epoch。客户端收到 resync 后清理旧 epoch delivery 去重/顺序状态，通过 REST 恢复业务事实和 operation status，再以当前 epoch 建立新订阅。
- 单实例 adapter 不用于要求跨实例 fan-out 的生产 topology。

## 可见性与依赖

- concrete type/constructor `pub(crate)`；subscriber/buffer private。
- 依赖 RuntimeEventSource port、Tokio sync/stream 和 config limits。
- 禁止依赖 HTTP SSE frame、Mongo Store 或 domain mutation。

## 非目标

- 不提供跨进程 fan-out、durable replay、永久 sequence 或业务事实存储。
- 不替代 OperationOutbox、TrustEventStore 或消息队列。

## TODO

1. 切换 durable/multi-instance adapter 的部署阈值；durable adapter 共享持久 epoch 和 per-subject allocator，不能让每个实例各自产生 epoch。
2. Metrics：epoch、subscribers、drops、buffer、按原因分类的 resync、slow consumer。
