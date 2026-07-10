# `contracts/runtime_events.schema.json`

> 对应未来文件：`contracts/runtime_events.schema.json`
> 状态：架构草案；定义 SSE 可公开 runtime event；内部 outbox envelope 使用独立 Rust 合约。

## 职责

- 定义前端 SSE、长任务进度和 AI token stream 的稳定 envelope。
- 将 runtime event 与 append-only TrustEvent 明确分离。
- 支持断线续传、去重、版本演进和权限过滤。

## Event envelope

```json
{
  "event_id": "evt_...",
  "event_type": "operation.progress",
  "schema_version": 1,
  "tenant_id": "tenant_...",
  "stream_epoch": "rte_...",
  "subject": {
    "kind": "operation",
    "id": "op_..."
  },
  "sequence": 12,
  "occurred_at": "2026-07-10T10:00:00Z",
  "correlation_id": "corr_...",
  "payload": {}
}
```

## 首批事件类型

```text
operation.accepted
operation.progress
operation.completed
operation.failed
projection.updated
entity.updated
connection.updated
resource.updated
ai.message.delta
ai.evidence.added
ai.tool.progress
ai.action.proposed
ai.message.completed
ai.message.failed
resync_required
heartbeat
```

`entity.updated` 只表示客户端缓存可能失效，不携带完整 Entity 或敏感字段。客户端随后通过 REST 按权限重新读取。

`stream_epoch` 由 RuntimeEventSource 生成，客户端和 producer 都不能选择。它界定 sequence/replay 的连续区间，不是业务版本，也不是 tenant ID。

## AI stream payload

```text
ai.message.delta:
  session_id
  message_id
  ordinal
  text_delta

ai.message.completed:
  session_id
  message_id
  evidence_refs[]
  proposed_action_ids[]

ai.evidence.added:
  session_id
  message_id
  evidence_ref

ai.tool.progress:
  session_id
  message_id
  tool_call_id
  tool_name
  state

ai.action.proposed:
  session_id
  proposal_id
  action_id
  target_entity_id?
  input_schema_ref
  rationale
  evidence_refs[]
  expires_at

ai.message.failed:
  session_id
  message_id
  code
  retryable
```

AI event 不能携带一个已经执行的隐式写操作。任何 proposal 都必须由 REST Action/Operation 合约确认。

## Operation progress payload

```text
operation_id
state: accepted | validating | writing | post_commit_pending | projecting | completed | failed
progress_basis_points?: 0..10000
message_code?: stable machine code
retryable?: boolean
```

## 续传和顺序

- SSE `id:` 使用不透明 resume token，其中完整绑定 `stream_epoch + event_id`；客户端通过 `Last-Event-ID` 原样回传 token，不能解析后只发送裸 event ID。JSON envelope 仍分别公开 `stream_epoch` 与 `event_id`。
- `sequence` 只在同一个 `(stream_epoch, tenant, subject/session)` 内单调增加，不承诺跨 subject 或跨 epoch 顺序。
- 客户端按 `(stream_epoch, event_id)` 去重；epoch 改变后不得使用旧 epoch 的 dedup/sequence 状态判断新 delivery。
- 服务器只保留有限 replay window；超出窗口时发送 `resync_required`，客户端重新执行 REST query。
- resume token 的 epoch 与当前 source epoch 不同必须先发送 `resync_required`，不得静默从新 epoch 开头续传。MVP in-memory source 每次进程启动生成新 epoch，因此旧 `Last-Event-ID` 必然触发该流程。
- heartbeat 不参与业务 sequence。

`resync_required` payload 至少包含：

```text
reason: epoch_changed | replay_window_expired | permission_scope_changed
previous_stream_epoch?
current_stream_epoch
```

收到 resync 后，客户端先停止应用业务 event，通过 REST 重取相关事实/operation 状态，重置本地 stream cursor，再在 `current_stream_epoch` 建立订阅。

## 权限与数据最小化

- 订阅建立时验证 session、tenant 和 channel scope。
- event 发布前再次执行 subject/field filter，不能假设连接建立后的权限永久有效。
- 服务端内部 TrustEvent、hash、previous_hash、数据库错误和 object key 不进入公开 payload。
- 权限撤销后关闭相关 stream 或停止对应 subject event。

## 可见性

| 类型 | SSE 客户端 | 后端内部 |
|---|---:|---:|
| `RuntimeEventEnvelope` | 公开 schema | 生产和过滤 |
| `stream_epoch` / opaque SSE resume token | 公开、不透明 | RuntimeEventSource 分配；客户端只保存/回传 |
| `TrustEvent` | 不公开 | TrustStore |
| `OperationOutboxEvent`（内部 lifecycle / committed mutation） | 不公开 | projector/outbox |
| `AiTokenDelta` | 当前 session 可见 | AI adapter |

## 依赖边界

本 schema 只依赖稳定 wire primitive、公开 subject/ID 格式和 OpenAPI 共享的错误/身份约定；Rust producer、React client 与 Python consumer依赖该 schema。它禁止引用 BSON、StoragePointer、TrustEvent/OperationOutbox 内部 envelope、provider SDK type 或 Rust enum 的调试字符串。

## Schema 演进

- 当前蓝图把 `stream_epoch` 作为首版必填 envelope 字段；发布首版 schema 后只允许向后兼容增加 optional field。
- 改变字段含义或删除字段必须增加 `schema_version`。
- 未识别 `event_type` 时客户端忽略并记录 telemetry。
- 未识别同一 type 的新 schema major 时客户端触发 REST resync。

## 非目标

- 不将 SSE 当成持久化消息队列。
- 不保证 exactly-once；协议是 at-least-once + client deduplication。
- 不通过 SSE 传输大文件、完整 graph 或完整 projection。
- WebSocket 的双向协作协议不在本文件中。

## TODO

1. Replay window 的持久化来源和保留时长。
2. SSE 使用 cookie 还是 bearer token，以及跨域策略。
3. MVP 由 projection worker 在消费 Mongo operation outbox、完成所需投影和脱敏映射后发布到 in-process RuntimeEventSource；多实例时替换 source adapter，不改变公开 schema。
4. 多实例 adapter 必须共享 durable epoch，并用 `(epoch, tenant, subject)` 原子 allocator 或等价 partition owner；只有 replay/allocator 状态发生不可恢复重置时才轮换 epoch并强制所有旧 cursor resync。
