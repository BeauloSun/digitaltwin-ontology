# `mcp/server.py`

> 对应未来文件：`mcp/server.py`
> 状态：架构草案；Python HTTP MCP 进程入口。

## 职责

- 启动 HTTP MCP Server 并注册 resource/tool/prompt。
- 建立每次 MCP 调用的用户或 agent 身份上下文。
- 注入 `ManjuClient`，管理 timeout、取消、日志和健康检查。
- 将 Rust API 错误映射为 MCP tool error，不泄露内部存储信息。

## 公开接口

```python
def create_server(settings: Settings, client: ManjuClient) -> McpServer: ...
async def main() -> None: ...
```

`create_server` 方便测试；全局模块不得在 import 时连接数据库或后端。

## 调用边界

```text
AI Client
  -> HTTP MCP Server
  -> ManjuClient
  -> Rust REST/SSE API
  -> Permission / Trust / Core
```

MCP Server 不注入 MongoDB、MinIO 凭据，也不读取 StorageRegistry。

## 身份

- 每次连接必须映射到 user session 或受管理 agent identity。
- MCP 不接受 tool 参数中的 `actor_id` 作为可信身份。
- Rust API 继续执行最终权限判断；MCP 本地 allowlist 只是额外限制。
- service account impersonation 必须显式、可审计且有短期凭据。

## 运行与错误

- 所有下游调用有 deadline 和 cancellation。
- 日志记录 tool、request/correlation ID、duration 和结果 code，不记录敏感 payload。
- Rust API 不可用时返回 retryable tool error，不使用缓存结果冒充当前事实。
- readiness 依赖 Rust API health；liveness 只表示 MCP 进程可运行。

## 非目标

- 不实现领域规则、权限引擎或数据库 adapter。
- 不自动批准 AI 建议。
- 不把 MCP 当作 Web App 的主 API。

## TODO

1. MCP Python SDK 与 HTTP transport 版本。
2. 用户委托 token 和 agent policy 的格式。
3. 与 Rust SSE 的 streaming bridge。

