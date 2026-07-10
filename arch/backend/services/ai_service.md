# AI Session Service

> 对应未来文件：`backend/src/services/ai_service.rs`
> 状态：接口草案；AiGateway concrete provider 未确定前不实施模型调用。

## 职责

- 创建/取消 AI session，组装 permission-filtered Entity/Context evidence。
- 调用 AiGateway，并将 provider event 归一化为 RuntimeEvent。
- 将 action/tool 输出限制为 proposal；确认后走正常 Action endpoint。

## 接口

```rust
pub(crate) struct AiService<A, E, G, P, R, U> {
    ai_gateway: Arc<A>,
    entity_service: Arc<E>,
    graph_service: Arc<G>,
    permission: Arc<P>,
    runtime_events: Arc<R>,
    runtime_publish_issuer: Arc<U>,
}

impl<A: AiGateway, P: PermissionEngine, R: RuntimeEventSource,
     U: RuntimePublishCapabilityIssuer, E, G>
    AiService<A, E, G, P, R, U> {
    pub(crate) fn new(
        ai_gateway: Arc<A>, entity_service: Arc<E>, graph_service: Arc<G>,
        permission: Arc<P>, runtime_events: Arc<R>,
        runtime_publish_issuer: Arc<U>,
    ) -> Self;
    pub async fn create_session(&self, request: CreateAiSession)
        -> Result<AiSessionDescriptor, AiServiceError>;
    pub async fn send_message(&self, request: SendAiMessage)
        -> Result<AiMessageAccepted, AiServiceError>;
    pub async fn cancel_session(&self, request: CancelAiSession)
        -> Result<(), AiServiceError>;
}
```

## HTTP composition facade

`pub(crate) trait AiApplicationService: Send + Sync` 以 `fn -> impl Future<...> + Send` 镜像本文件公开 use cases；generic `AiService<A,E,G,P,R,U>` 实现它，router 只做静态泛型组合。

对应的 concrete impl 逐项委托 inherent use case；constructor/concrete type 均为 `pub(crate)`，HTTP/MCP 只消费公开 request/result 与 crate 内 facade。

## 会话语义

- MVP session 是短期 runtime state；restart 后客户端收到 resync/session-ended，不承诺聊天历史持久化。
- 每条消息重新验证 actor、tenant、context access 和 budget。
- Evidence reference 指向可重新授权读取的 Entity/Resource，不嵌入未授权原文。
- ActionProposal 有过期时间和 confirmation context，但不能携带 AuthorizationProof。

## 流程

```text
authorize AI session/context
-> build bounded authorized context
-> AiGateway.stream
-> normalize Text/Evidence/ToolProgress/Proposal into RuntimeEventDraft
-> issue session/subject/type-scoped RuntimePublishCapability
-> RuntimeEventSource.publish (atomic subject sequence)
-> SSE client
```

## 非目标

- 不直接调用数据库或 Python MCP Store。
- 不让模型持有 AuthorizedWrite。
- 不在 MVP 持久化完整 prompt/response history。

## 可见性与依赖

- request/result/error 为 `pub` use-case 边界；concrete service/constructor/facade 为 `pub(crate)`，fields、session table、prompt builder 和 publish issuer private。
- 允许依赖 AiGateway、Entity/Graph read service、PermissionEngine、RuntimeEventSource 和 runtime publish issuer。
- 禁止依赖 provider SDK、Mongo/S3、HTTP DTO、Python MCP implementation 或任何 Store write port。

## TODO

1. Concrete AiGateway/provider adapter。
2. Session runtime store、restart 和 horizontal scaling。
3. Prompt retention/redaction、model policy、cost quota。
4. Proposal confirmation token 与 ActionService（或内建 action endpoint）集成。
