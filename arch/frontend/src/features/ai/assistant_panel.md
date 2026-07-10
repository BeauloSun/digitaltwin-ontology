# AI 助手面板

> 对应未来文件：`frontend/src/features/ai/assistant_panel.tsx`

## 职责

- 提供对话输入、AI 流式输出、图谱上下文摘要和证据列表。
- 展示 tool progress 与受控 Action proposal。
- 保证 AI 建议与正式事实、正式写操作分离。
- 可嵌入 Workspace，也可由 /ai 路由承载。

## 数据结构 / Props

    interface AssistantPanelProps {
      context?: {
        entityId?: string;
        contextScopeId?: string;
      };
      startSession(input: StartAiSessionRequest): Promise<AiSession>;
      subscribe(stream: AiStreamDescriptor, handlers: AiStreamHandlers): StreamSubscription;
      confirmActionProposal?(proposal: AiActionProposal): void;
      onNavigateEvidence?(ref: DisplayEntityRef): void;
      onClose?(): void;
    }

    interface AiEvidence {
      evidenceId: string;
      label: string;
      entityRef?: DisplayEntityRef;
      excerpt?: string;
      trustEventId?: string;
    }

    interface AiActionProposal {
      proposalId: string;
      actionId: string;
      entityId?: string;
      input: unknown;
      rationale: string;
      evidenceIds: string[];
      status: "suggested" | "confirmed" | "rejected" | "expired";
    }

    type AiPanelState =
      | "idle"
      | "starting"
      | "streaming"
      | "reconnecting"
      | "completed"
      | "error";

## 公开接口

- AssistantPanel
- AssistantPanelProps
- AiEvidence
- AiActionProposal

## 内部接口

- MessageList
- PromptComposer
- EvidenceList
- ToolProgress
- ActionProposalCard
- reduceStreamEvent()

内部 reducer 只处理已定义事件，不把未知 tool payload 当作可执行内容。

## 依赖允许 / 禁止

允许：

- React
- api/sse_client 的类型
- 生成的 AI session DTO
- display/display_model 的实体引用
- 由 Props 注入的会话和 proposal callback

禁止：

- 直接访问 MCP、数据库或模型供应商 API。
- 自动执行 Action proposal。
- 将 AI 文本直接写为 PropertyValue 或 ConnectionEdge。
- 展示未经过后端权限过滤的上下文。
- 执行模型输出中的脚本、HTML 或 URL 指令。

## 主要流程

1. 用户提交问题和可选 entity/context scope。
2. 后端创建 AI session 并返回 stream descriptor。
3. SSE 接收 token、evidence、tool_progress、action_proposal、completed/error。
4. 增量显示文本，同时独立累计证据。
5. proposal 只显示建议；用户确认后交给受治理 Action 流程。
6. 同一 stream epoch 内断线后原样回传 `lastEventToken` 恢复；收到 epoch change/resync_required 时先停止增量派发并按 session/operation REST 状态重建，再订阅新 epoch；完成时关闭 stream。

## 错误 / 状态

- streaming 时允许用户取消。
- reconnecting 保留已显示 token，并明确标记连接状态。
- 无证据结论显示低可信提示，不能伪造引用。
- proposal 过期或 session actor/tenant 已变化时禁止确认。
- 403 与 context budget exceeded 应给出不同反馈。

## 非目标

- MCP Server 实现。
- Prompt Registry 管理。
- 模型选择和推理。
- 自动审批 AI 建议。
- 绕过 ActionPanel 的数据库写入。

## TODO

- AI 界面最终采用内嵌、独立页面还是两者兼容。
- 定义 SSE 事件 schema、会话持久化和历史分页。
- 定义 context budget、证据引用和 calculation explanation DTO。
- Action proposal 如何转换为后端 confirmation token。
- Markdown/富文本渲染的安全策略。
