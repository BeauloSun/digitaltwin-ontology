# `backend/src/http/router.rs`

> 对应未来文件：`backend/src/http/router.rs`
> 状态：架构草案。

## 职责

- 根据 OpenAPI 路径挂载 handler。
- 固定 middleware 顺序。
- 构造只含 service facade 的 `HttpState`。
- 提供 health、readiness、REST 和 SSE 路由。

## `HttpState`

```rust
pub(crate) struct HttpState<T, E, G, R, O, D, S, A, V> {
    pub topic_service: Arc<T>,
    pub entity_service: Arc<E>,
    pub graph_service: Arc<G>,
    pub resource_service: Arc<R>,
    pub operation_service: Arc<O>,
    pub display_service: Arc<D>,
    pub search_service: Arc<S>,
    pub ai_service: Arc<A>,
    pub runtime_events: Arc<V>,
}
```

State 不包含 concrete Mongo collection、S3 client 或可绕过 service 的 Store。

## Middleware 顺序

```text
request id / tracing
-> body and timeout limits
-> authentication
-> tenant resolution
-> rate limit
-> idempotency extraction
-> handler
-> problem-details mapping
-> response telemetry
```

权限检查仍由 service 强制执行，middleware 只完成认证和基础 request context。

## 公开接口

```rust
pub(crate) fn build_router<T, E, G, R, O, D, S, A, V>(
    state: HttpState<T, E, G, R, O, D, S, A, V>,
    config: HttpConfig,
) -> Router
where
    T: TopicApplicationService,
    E: EntityApplicationService,
    G: GraphApplicationService,
    R: ResourceApplicationService,
    O: OperationApplicationService,
    D: DisplayApplicationService,
    S: SearchApplicationService,
    A: AiApplicationService,
    V: RuntimeEventSource;
```

library-private bootstrap composition root 提供 concrete generic services；`main.rs` binary 不接触 router。测试可注入实现相同 application traits 的 fake。禁止写裸 `Arc<ResourceService>` 之类缺失泛型参数的类型。

## 依赖允许与禁止

允许依赖 HTTP framework/router primitives、auth/middleware、`HttpConfig`、application facade traits和`RuntimeEventSource`。禁止依赖Store port/concrete adapter、Mongo/S3 client、domain mutation helper、proof issuer或worker内部类型；所有state字段都必须是driving facade。

## 非目标

- 不在 Router 里查询权限或数据库。
- 不用 route path 编码 Customer/Task 等业务 Topic。
- 不在 production 开启任意 CORS origin。

## TODO

1. HTTP framework 选型；接口不应依赖 framework 特有 extractor 扩散到 service。
2. OIDC/session middleware 方案。
3. OpenAPI request validation 是生成 handler 还是 runtime middleware。
