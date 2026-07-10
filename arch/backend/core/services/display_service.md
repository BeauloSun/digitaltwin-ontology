# Display Service

> 对应未来文件：`backend/src/services/display_service.rs`

## 职责

作为面向前端的后端显示引擎，把 Topic 级 ViewConfig、Entity 当前状态、Graph Context、Resource summaries、Projection 和 Permission 结果组装为稳定 view model。它决定“如何表达给 GUI”，不决定业务真相。

## 数据结构与不变量

```rust
pub struct EntityDetailViewModel {
    entity: EntityHeaderView,
    sections: Vec<DisplaySection>,
    available_actions: Vec<ActionView>,
    context: Option<GraphContextView>,
    resources: DeferredOr<Page<ResourceView>>,
    freshness: FreshnessMetadata,
}

pub(crate) struct DisplayService<M, E, G, B, P, V> {
    metadata: Arc<M>,
    entities: Arc<E>,
    graph: Arc<G>,
    resources: Arc<B>,
    permission: Arc<P>,
    projections: Arc<V>,
}
```

`TopicViewConfig`、`ViewKind`、`DisplayView` 和 freshness 类型统一从 `domain/display.rs` 导入，本文件不重复定义第二套显示模型。

- 前端响应只包含已授权字段/edge/resource；未经授权内容不能仅用 CSS 隐藏。
- ViewConfig 表示怎么显示，Projection 表示显示用数据快照，两者严格区分。
- Entity/Connection/Resource/Trust Store 才是事实来源；Display model 可丢弃重建。
- MVP 默认 Topic 级 config；Entity 级 override 只作为未来 sparse override。
- 初始页面只组合有界首屏数据；connection/resource 大列表使用 deferred section/cursor。

## 接口伪代码

```rust
impl<M, E, G, B, P, V> DisplayService<M, E, G, B, P, V>
where M: MetadataStore, P: PermissionEngine, V: ProjectionStore {
    pub(crate) fn new(
        metadata: Arc<M>, entities: Arc<E>, graph: Arc<G>, resources: Arc<B>,
        permission: Arc<P>, projections: Arc<V>,
    ) -> Self;
    pub async fn entity_detail(&self, query: EntityDetailQuery)
        -> Result<EntityDetailViewModel, DisplayServiceError>;
    pub async fn entity_list(&self, query: EntityListQuery)
        -> Result<Page<EntityRowView>, DisplayServiceError>;
    pub async fn graph_view(&self, query: GraphViewQuery)
        -> Result<GraphViewModel, DisplayServiceError>;
    pub async fn context_panel(&self, query: ContextPanelQuery)
        -> Result<ContextPanelViewModel, DisplayServiceError>;
}
```

建议 DisplayService 调用 EntityService/GraphService/ResourceService 的只读内部接口，或只依赖专门 query facade；不得让 HTTP handler 自己拼多个 Store。

## HTTP composition facade

`pub(crate) trait DisplayApplicationService: Send + Sync` 以 `fn -> impl Future<...> + Send` 镜像本文件公开 use cases；generic concrete service 实现它，router 只做静态泛型组合。

对应的 concrete impl 逐项委托 inherent use case；构造器和 concrete type 仅为 `pub(crate)`，HTTP 只依赖 facade。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| query/view model/error | `pub` | REST API 映射和未来 Desktop/Mobile 复用 |
| concrete DisplayService 与构造器 | `pub(crate)` | 只由 library bootstrap 组合 |
| TopicViewConfig 领域只读形状 | `pub` | MetadataStore 持久化 |
| composition/fallback helper | `pub(crate)` | 内部聚合策略 |
| StoragePointer、proof、raw snapshot | private | 绝不进入前端合约 |
| React component 名称/JSX | 不存在 | 后端只输出语义 view model |

## 依赖允许与禁止

允许依赖 Topic/Entity/Connection/Resource 的只读 service/port、MetadataStore、ProjectionStore、PermissionEngine。禁止依赖 React、浏览器状态、Mongo aggregation、StoragePointer；不得执行 mutation 或签发 TrustReceipt。

## 读写流程与并发

entity detail：authorize root Entity → 并行读取 Entity current state、Topic ViewConfig、可用 projection；根据 config 决定首屏字段 → 有预算地请求 graph/resource summaries → PermissionEngine 对 property/edge/resource batch filter → 组装 view model。`try_join!` 仅用于彼此独立且都已具备授权上下文的读取；若先需要 Entity 的 permission scope，再依赖它的读取不能提前并行。

projection 过期时返回 freshness/rebuilding 信息，或按预算 fallback 到 source services；禁止静默返回跨租户/未授权缓存。

## 非目标

- 不渲染 HTML/React component。
- 不保存业务事实或处理 Action mutation。
- 不在首屏无限加载 connection/resource。
- 不让 ViewConfig 变成业务校验来源。

## TODO

- TopicViewConfig JSON schema、版本和默认 fallback。
- REST DTO 与内部 view model 是否一一对应；推荐 HTTP adapter 再映射。
- Projection stale threshold 与 fallback 预算。
- SSE 用于 projection/长任务更新的事件模型。
- graph/list/detail 的分页与 partial error 表达。
- Entity sparse override 的治理和缓存策略。
