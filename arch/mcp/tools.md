# `mcp/tools.py`

> 对应未来文件：`mcp/tools.py`
> 状态：架构草案；定义面向 AI 的受治理工具。

## 职责

- 将 MCP tool input schema 映射到 `ManjuClient` 调用。
- 限制结果数量、graph depth、context budget 和可执行动作。
- 对写操作返回 proposal/confirmation 或 OperationReceipt。
- 在回答中保留 evidence reference，不把推断伪装成正式事实。

## MVP 工具

```text
search_entities
get_topic
get_entity
get_entity_context
list_entity_resources
create_connection_draft
get_operation_status
```

`run_action`、`approve_connection` 等正式写工具只有在确认 token、agent policy 和 TrustGateway 合约完成后才开放。

## 工具接口原则

- 输入只包含业务意图，不包含 actor、AuthorizationProof、FactSource、trust event ID 或 storage pointer。
- 所有 ID 为 opaque string。
- 默认 limit 小，graph depth 有硬上限。
- 返回结构化 data + evidence refs + truncation info。
- tool description 不承诺用户当前无权限的能力。
- allowlisted mutation 返回 `completed | in_progress` discriminated tool result；`in_progress` 必须携带 operation ID/status 与 polling capability提示，模型不能把它描述成已经创建成功。

## AI 写入流程

```text
AI proposes
-> create draft / request confirmation
-> user or governed workflow confirms
-> Rust Action endpoint
-> Permission + TrustGateway
-> OperationReceipt
```

Tool 不能在同一调用中偷偷完成 proposal 和 approval。

## 错误

- validation/permission/version/governance error 映射为稳定 tool error code；durable failure另外保留 operation ID 与 retryable，使同一失败可安全重放和解释。
- 不将内部 exception stack、Mongo error 或 object key返回模型。
- 截断结果必须显式返回 `truncated=true` 和 continuation cursor。

## 可见性与依赖

- tool schema/name/result 是 MCP server 对外能力；confirmation helper、cursor policy 和 error mapper 为模块私有。
- 允许依赖 MCP SDK、`ManjuClient` 和 OpenAPI 生成 model。
- 禁止依赖 Mongo/S3 SDK、Rust 内部 capability/domain type、前端代码或绕过 client 的数据库连接。

## 非目标

- 不自行求值权限、审批或可信状态机。
- 不把模型推断直接写成正式 Entity/Connection/Resource 事实。
- 不承诺无限 graph/context 读取或后台任务编排。

## TODO

1. AI 工具 allowlist 是按 tenant、role 还是 agent policy 配置。
2. 人类确认 token 的签发和过期。
3. Evidence DTO 与引用 URI 规范。
4. Search 在无专用索引时的能力边界。
