# SSE 流式客户端

> 对应未来文件：`frontend/src/api/sse_client.ts`

## 职责

- 消费 AI token、长任务进度和后端单向事件。
- 统一事件 envelope、取消、断线与有限重连行为。
- 保存包含 stream epoch 的 resume cursor，避免同一 epoch 内重复应用，并在服务端重启/epoch 轮换后强制 REST resync。
- 保持与 WebSocket 分离。

## 数据结构 / Props

    interface StreamEvent<T = unknown> {
      eventId: string;
      eventType: string;
      schemaVersion: number;
      tenantId: string;
      streamEpoch: string;
      subject: { kind: string; id: string };
      sequence: number;
      occurredAt: string;
      correlationId: string;
      payload: T;
    }

    type StreamState =
      | "connecting"
      | "open"
      | "reconnecting"
      | "closed"
      | "error";

    interface StreamResumeCursor {
      streamEpoch: string;
      eventId: string;
      lastEventToken: string; // opaque SSE id; binds epoch + event ID
    }

    interface ResyncRequired {
      reason: "epoch_changed" | "replay_window_expired" | "permission_scope_changed";
      previousStreamEpoch?: string;
      currentStreamEpoch: string;
    }

    interface SubscribeOptions {
      signal?: AbortSignal;
      resume?: StreamResumeCursor;
      onEvent(event: StreamEvent): void;
      onResyncRequired(info: ResyncRequired): void;
      onStateChange?(state: StreamState): void;
    }

    interface StreamSubscription {
      close(): void;
      readonly state: StreamState;
      readonly resumeCursor?: StreamResumeCursor;
    }

## 公开接口

- createSseClient(options): SseClient
- SseClient.subscribe(path, options): StreamSubscription
- StreamEvent
- StreamResumeCursor
- ResyncRequired
- StreamState

## 内部接口

- parseEventFrame()
- rememberResumeCursor()
- scheduleReconnect()
- deduplicateEvent()
- handleResyncRequired()

## 依赖允许 / 禁止

允许：

- EventSource 或 fetch ReadableStream 的单一适配实现
- session credential provider
- AbortSignal

禁止：

- 导入 React。
- 直接执行 Action proposal。
- 把 SSE 当作正式数据写入口。
- 在 MVP 中混入 WebSocket 协议。
- 无限无退避重连。

## 主要流程

1. 使用当前 session 建立订阅。
2. 进入 connecting/open 状态。
3. 按 `runtime_events.schema.json` 校验包含必填 `stream_epoch` 的 snake_case wire envelope，并归一化为 camelCase StreamEvent。
4. 基于 `(streamEpoch, eventId)` 去重；保存 SSE frame 的 opaque `id:` token、payload epoch 和 event ID 作为一个不可拆分的 resume cursor。
5. 同 epoch 的可恢复断线通过 `Last-Event-ID` 原样回传 `lastEventToken`，有限重连；客户端不能自行把裸 event ID 拼成 token。
6. 收到 `resync_required` 或发现业务 event epoch 与当前 cursor 不一致时，停止派发后续业务 event、清空旧 epoch 的 dedup/sequence 状态并调用 `onResyncRequired`。调用方完成 REST refresh 后，以服务端给出的 current epoch 建立新订阅。
7. 完成、取消、认证失败时关闭。

## 错误 / 状态

- 401/403：不自动无限重连，交由 session 恢复。
- 非法事件：报告协议错误；不能把未知 payload 当 token。
- 网络断开：reconnecting，并保留已显示内容。
- epoch 变化不是普通网络重试；在调用方完成 REST resync 前不得应用新 epoch 的业务事件。
- `Last-Event-ID` 属于 opaque resume token；只有 token 与记录的 streamEpoch/eventId 同时存在时才允许显式恢复，禁止降级为裸 event ID。
- 调用 close 后必须停止回调。

## 非目标

- 多人协作。
- 高频双向图谱同步。
- 消息持久化。
- AI 内容解释。

## TODO

- 认证决定使用原生 EventSource 还是 fetch-stream。
- 定义 retry 上限、心跳和显式 resume transport（原生 EventSource 自动 Last-Event-ID 或 fetch-stream header/query 映射）。
- 为 `operation.*`、`projection.updated`、`ai.message.*`、`ai.evidence.added`、`ai.tool.progress`、`ai.action.proposed` 建立 generated/type-guard 映射。
