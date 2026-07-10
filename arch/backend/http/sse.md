# `backend/src/http/sse.rs`

> 对应未来文件：`backend/src/http/sse.rs`
> 状态：架构草案。

## 职责

- 实现 `runtime_events.schema.json` 的 SSE transport。
- 验证 session、tenant、channel 和 subject 权限。
- 支持 heartbeat、携带 epoch 的 opaque `Last-Event-ID` resume token、有限 replay 和慢消费者断开。

## 接口

```rust
pub(crate) async fn stream_events<P, R>(ctx: RequestContext,
                                        query: EventSubscription,
                                        permission: &P,
                                        source: &R)
    -> Result<SseResponse, ApiError>
where P: PermissionEngine, R: RuntimeEventSource;
```

Handler 不解析 token 内部字段；它只通过 runtime cursor codec 将 `Last-Event-ID` 完整解码为 `Option<RuntimeResumeCursor>`。PermissionEngine 将含该 cursor 的 subscription 签发为 `AuthorizedQuery<EventSubscription>` 后再调用 core port；本文件不重复定义第二个 RuntimeEventSource trait。

## 背压与恢复

- 每连接使用有界 buffer。
- 慢消费者超过阈值时发送 `resync_required` 或断开，不能无限占用内存。
- source 是 at-least-once，delivery 按 `(stream_epoch, event_id)` 去重。
- 超出 replay window 或 resume epoch 与当前 source epoch 不同，先发送 `resync_required` 并停止业务 event；客户端完成 REST resync 后才建立新 epoch 订阅。

## 权限

- 订阅时检查 channel 权限。
- subject event 发出前执行轻量权限过滤或使用预先生成的 audience scope。
- 权限撤销必须使长连接在有限时间内失效。
- TrustEvent 原文不进入 SSE。

## 可见性与依赖

- `stream_events` 只在 HTTP router crate 内可见；frame encoder、cursor codec 和 heartbeat helper private。
- 允许依赖 HTTP/SSE framework、PermissionEngine、RuntimeEventSource 与公开 runtime-event schema types。
- 禁止依赖 OperationOutbox、TrustEventStore、Mongo/S3 adapter、AI provider 或业务 current-state Store。

## 非目标

- 不持久化 event，不分配业务 sequence，不执行 projection。
- 不提供 WebSocket 双向协议，也不把 SSE 当正式 mutation 入口。

## TODO

1. EventSource 与 fetch stream 对鉴权的影响。
2. MVP 使用 in-memory adapter；定义切换 durable/multi-instance adapter 的标准。
3. 多实例下 replay 与 fan-out 实现。
