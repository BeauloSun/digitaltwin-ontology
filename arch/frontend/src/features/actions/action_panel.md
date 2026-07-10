# 通用 Action 面板

> 对应未来文件：`frontend/src/features/actions/action_panel.tsx`

## 职责

- 根据后端 PresentedAction 和输入 JSON Schema 生成通用操作表单。
- 展示 enabled、disabled reason、governance warning/block 和风险确认。
- 提交受治理的 Action execution，并显示同步或长任务状态。
- Action 名只作为数据，不能映射为硬编码业务逻辑。

## 数据结构 / Props

    interface ActionPanelProps {
      entityId?: string;
      actions: PresentedAction[];
      execute(request: ActionExecutionRequest): Promise<ActionExecutionResult>;
      subscribeExecution?(operationId: string): StreamSubscription;
      onCompleted?(result: ActionExecutionResult): void;
      onClose(): void;
    }

    type ActionPanelState =
      | { status: "selecting" }
      | { status: "editing"; action: PresentedAction; values: unknown }
      | { status: "confirming"; request: ActionExecutionRequest }
      | { status: "submitting" }
      | { status: "blocked"; messages: string[] }
      | { status: "running"; operationId: string; progress?: number }
      | { status: "completed"; operationId: string }
      | { status: "failed"; error: ApiError };

PresentedAction 至少需要 actionId、label、enabled、disabledReasons、inputSchema、confirmation 和 safetyLevel。

## 公开接口

- ActionPanel
- ActionPanelProps

## 内部接口

- SchemaForm
- validateClientInput()
- ConfirmationStep
- GovernanceFeedback
- ExecutionProgress

客户端校验只改善交互；后端仍必须重新验证 schema、权限、governance、workflow 和 safety。

## 依赖允许 / 禁止

允许：

- React
- display/display_model
- 生成的 Action DTO type
- JSON Schema 表单/校验库
- 由 Props 注入的执行和 stream callback

禁止：

- 直接 HttpClient/fetch。
- switch(actionId) 实现业务流程。
- 根据按钮可见性判定授权。
- 对正式 Entity 做无确认的乐观 mutation。
- 用 update_property 覆盖 calculated_fact。

## 主要流程

1. 用户选择后端返回的 Action。
2. disabled 时只展示后端原因。
3. 根据 inputSchema 收集和本地校验输入。
4. 按 confirmation/safetyLevel 显示确认。
5. 提交 ActionExecutionRequest。
6. 处理 blocked、requires_confirmation、accepted、running、completed、failed。
7. 长任务通过 operationId 订阅进度。
8. 完成后把 refresh hints 交给 WorkspacePage。

## 错误 / 状态

- 403：明确显示无权，不自动重试。
- 409：显示版本冲突并要求刷新。
- 422：显示字段和 governance 信息。
- requires_confirmation：必须使用后端签发的确认上下文再次提交。
- 网络中断：不要假定 operation 失败；通过 operationId 查询状态。

## 非目标

- Action Engine。
- Workflow 或 Governance 的前端副本。
- Arbitrary code runner。
- Calculation 编辑器。
- Policy exception 的完整管理后台。

## TODO

- 定稿 JSON Schema dialect 和可支持控件。
- 定义 confirmation token、idempotency key、operation status、refresh hints。
- warning 是否允许 override，以及 override 所需理由。
- Policy exception draft 是否进入首版面板。
