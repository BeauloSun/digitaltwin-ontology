# `mcp/manju_client.py`

> 对应未来文件：`mcp/manju_client.py`
> 状态：架构草案；Rust API 的薄异步客户端。

## 职责

- 封装 REST 请求、认证传递、request/correlation ID、timeout 和重试。
- 将 OpenAPI DTO 转为 Python model。
- 给 tool 层提供面向能力的方法，不暴露裸 URL 拼接。

## 接口

```python
class ManjuClient:
    async def get_topic(self, topic_id: str) -> TopicDto: ...
    async def get_entity(self, entity_id: str) -> EntityDto: ...
    async def get_entity_context(
        self,
        entity_id: str,
        *,
        max_depth: int | None = None,
        max_nodes: int | None = None,
        max_edges: int | None = None,
        include_drafts: bool = False,
    ) -> GraphContextDto: ...
    async def search_entities(self, query: SearchQuery) -> CursorPage[EntitySummary]: ...
    async def list_entity_resources(
        self,
        entity_id: str,
        *,
        cursor: str | None = None,
        limit: int | None = None,
    ) -> EntityResourcePageDto: ...
    async def create_connection_draft(
        self,
        command: CreateConnectionDraftRequestDto,
        idempotency_key: str,
    ) -> Completed[ConnectionDraftMutationResultDto] | InProgress[OperationStatusDto]: ...
    async def get_operation_status(self, operation_id: str) -> OperationStatusDto: ...
    async def run_action(self, entity_id: str, action_id: str, command: ActionCommand, confirmation: str) -> OperationReceipt: ...
```

`list_entity_resources` 与 OpenAPI `listEntityResources` 对齐；page 中每个 `EntityResourceItemDto` 同时包含 `binding` 与 `resource`，并原样保留 opaque `next_cursor`。薄客户端不把分页退化成裸 `list`，也不按 ResourceId 自动发起 N+1 查询。

`create_connection_draft` 只创建受治理 draft，不调用 approval endpoint。HTTP 201 映射 `Completed(value)`；HTTP 202 必须保留 Location 与完整 `OperationStatusDto` 并映射 `InProgress`，不能当异常或伪造成 draft。`get_operation_status` 对 `manual_review`、`awaiting_authorized_retry` 等合法 lifecycle state 返回正常 DTO；它们不是 transport exception。Context mutation/approval 方法不在 MVP MCP allowlist；MVP 根本未定义 manual-repair endpoint，薄客户端不能自行虚构。

## 重试

- GET 和明确幂等 query 可对网络错误/`503` 有界重试。
- mutation 只有携带相同 `Idempotency-Key` 才可重试。
- `409/412/422` 不自动覆盖或重试；durable operation failure 解析为 typed `ManjuOperationError(operation_id, code, retryable, status)`，Graph uniqueness/cardinality code 和 approval manual-review extensions 原样交给 tool error mapper。正常处理中使用 202 outcome，不使用 `OPERATION_IN_PROGRESS` exception。
- `401/403/404` 不自动重试。

## 可见性

- `ManjuClient` 给 MCP tool module 使用。
- transport/session helper 为模块私有。
- API token 不进入 model repr、exception message 或 telemetry。

## 依赖

允许依赖异步 HTTP client 和 OpenAPI 生成 model；禁止依赖 Mongo/S3 SDK、前端代码或 Rust 内部类型。

## 非目标

- 不实现 MCP tool policy、权限/可信判断或本地业务缓存事实源。
- 不拼接内部 Store URL，不读取数据库或对象存储，不自动解决版本冲突。

## TODO

1. Python model 是否完全由 OpenAPI 生成。
2. SSE/streaming response 的抽象。
3. 对大 context 的分页和 context budget。
4. `get_entity(entity_id)` 与后端复合 Registry key 的解析协议；MCP 不应要求模型猜测 TopicId。
