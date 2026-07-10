# AI Gateway Port

> 对应未来文件：`backend/src/ports/ai_gateway.rs`
> 状态：接口蓝图；具体模型/agent provider 尚未选定，实施被该选择阻塞。

## 职责

- 将权限过滤后的 context、prompt 和 tool policy 发送给可替换 AI provider。
- 流式返回 token、evidence reference、tool progress 和 action proposal。
- 不把 provider SDK、prompt secret 或模型专有类型带入 service。

## 数据结构

```rust
pub struct AiRequest {
    tenant_id: TenantId,
    session_id: AiSessionId,
    actor_id: ActorId,
    prompt: String,
    context: AuthorizedAiContext,
    tool_policy: AiToolPolicy,
    budget: AiBudget,
}

pub enum AiGatewayEvent {
    TextDelta { ordinal: u64, text: String },
    Evidence { reference: EvidenceRef },
    ToolProgress { tool_call_id: String, state: ToolState },
    ActionProposal { proposal: AiActionProposal },
    Completed { usage: AiUsage },
}
```

## 接口

```rust
#[async_trait::async_trait]
pub trait AiGateway: Send + Sync {
    async fn stream(&self, access: &AuthorizedRead, request: AiRequest)
        -> Result<AiGatewayStream, AiGatewayError>;
    async fn cancel(&self, access: &AuthorizedRead, session_id: &AiSessionId)
        -> Result<(), AiGatewayError>;
}
```

## 安全不变量

- context 在进入 gateway 前已经 tenant/permission/field filter。
- provider 返回的 tool call 只能变成 proposal；不能直接获得 AuthorizedWrite。
- secret、raw token、StoragePointer 和未过滤 TrustEvent 不进入 prompt。
- budget 对 token、tool count、graph depth、time 和 cost 有硬上限。

## 可见性与依赖

- trait/types/errors 为 `pub` SPI；provider concrete adapter private。
- 允许依赖 AI-neutral stream/value types、permission capability。
- 禁止依赖 Mongo/S3、HTTP handler、React 或某家模型 SDK。

## 非目标

- 不管理正式 Entity/Connection/Resource mutation，不签发 AuthorizedWrite。
- 不承担 session 持久化、SSE 编码、权限 policy 求值或 provider 选择策略。

## TODO

1. 模型 provider/agent runtime 与具体 adapter 文件。
2. Prompt/tool policy schema 和 injection 防护。
3. Evidence grounding 与 usage/cost accounting。
4. Data residency、retention 和 enterprise on-prem provider。
