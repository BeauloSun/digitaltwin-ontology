# Search Service

> 对应未来文件：`backend/src/services/search_service.rs`
> 状态：架构草案；MVP 只提供基础 metadata/search projection 查询。

## 职责

- 解析结构化 SearchQuery，强制 tenant、limit 和可索引 filter。
- 由 PermissionEngine 签发 AuthorizedQuery。
- 查询 Search projection，执行最终候选/字段过滤并返回 evidence-safe summary。

## 接口

```rust
pub(crate) struct SearchService<P, V> { permission: Arc<P>, projections: Arc<V> }

impl<P: PermissionEngine, V: ProjectionStore> SearchService<P, V> {
    pub(crate) fn new(permission: Arc<P>, projections: Arc<V>) -> Self;
    pub async fn search_entities(&self, request: SearchEntitiesRequest)
        -> Result<Page<SearchEntityHit>, SearchServiceError>;
}
```

## MVP 语义

- 支持 normalized keyword、Topic、lifecycle、更新时间和显式 facet。
- 不承诺语义/vector、模糊 ranking 或任意 Mongo expression。
- 无 Mongo text index 时可使用受限 prefix/token projection；能力在 response metadata 中声明。
- cursor 绑定 query hash、tenant 和 permission revision。

## HTTP composition facade

`pub(crate) trait SearchApplicationService: Send + Sync` 以 `fn -> impl Future<...> + Send` 镜像本文件公开 use cases；generic concrete service 实现它，router 只做静态泛型组合。

对应的 `impl<P,V> SearchApplicationService for SearchService<P,V>` 委托 inherent use case；constructor/concrete type 不作为公共 Rust SDK。

## 可见性与依赖

- request/result/error 为 `pub`，concrete service/constructor/facade 为 `pub(crate)`；HTTP/MCP 通过 facade 调用。
- query compiler/ranking helper `pub(crate)`/private。
- 依赖 PermissionEngine、ProjectionStore；禁止依赖 Mongo query、HTTP DTO 或 AI model。

## 非目标

- 不修改 Entity/Topic，不成为搜索事实源，不绕过最终权限过滤。
- MVP 不承诺 vector/semantic retrieval、任意 ranking expression 或无限结果集。

## TODO

1. MVP tokenizer/ranking 与语言支持。
2. Mongo text index 是否启用；不能写成 core 必需能力。
3. Search projection lag、permission revision 和 stale response。
4. 未来 SearchStore/vector adapter 的拆分阈值。
