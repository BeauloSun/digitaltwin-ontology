# 通用工作台页面

> 对应未来文件：`frontend/src/pages/workspace_page.tsx`

## 职责

- 编排路由目标、Display API、查询缓存和通用显示表面。
- 提供工作区导航、选择、筛选以及 Action/AI 面板容器。
- 按生命周期分离首屏 Entity 展示与延迟 connection/resource/history 数据。
- 作为 feature orchestration 层，而不是领域真相来源。

## 数据结构 / Props

    interface WorkspacePageProps {
      target: WorkspaceTarget;
      api: ManjuApiClient;
      streams: SseClient;
    }

    type WorkspaceViewState =
      | { status: "loading" }
      | { status: "ready"; view: DisplayView }
      | { status: "empty" }
      | { status: "forbidden"; requestId?: string }
      | { status: "not_found" }
      | { status: "error"; error: ApiError };

    interface WorkspaceUiState {
      actionPanelOpen: boolean;
      aiPanelOpen: boolean;
      selectedEntityId?: string;
    }

可分享的选择、query、filter 优先放 URL；短暂面板状态留在组件。

## 公开接口

- WorkspacePage(props): JSX.Element
- WorkspacePageProps

## 内部接口

- targetToDisplayRequest()
- useDisplayQuery()
- useSupplementQuery()
- handleNavigate()
- handleRunAction()
- handleProjectionRefresh()

这些接口可以使用查询库，但不能对外暴露业务专用 hooks。

## 依赖允许 / 禁止

允许：

- api/generated/client
- api/sse_client
- display/display_model
- display/display_surface
- features/actions/action_panel
- features/ai/assistant_panel
- router 提供的通用 path helper

禁止：

- 直接 fetch 或数据库 SDK。
- 静态 catalog 作为正式数据。
- Customer/Task/Project 分支。
- 将 Entity、全部连接、资源、历史合并成永久全局大对象。
- mutation 后直接伪造正式 Entity 状态。

## 主要流程

1. 将 WorkspaceTarget 转成 DisplayEngine 请求。
2. query cache 按 tenant、actor、target、view 参数读取首屏 DisplayView。
3. normalize 后交给 DisplaySurface。
4. connection、resource、history 仅在用户展开时独立查询。
5. Action 交给 ActionPanel，完成后依据 refresh target / projection status 失效缓存。
6. AI 面板通过 SSE 接收流，不阻塞主 DisplayView。

## 错误 / 状态

- loading、empty、403、404 和通用 error 分开渲染。
- 409/422 mutation 错误交给 ActionPanel，不覆盖现有可读 view。
- stale projection 显示版本和刷新状态。
- 路由变化时取消旧请求，防止旧响应覆盖新 target。
- tenant 切换后必须清除旧 tenant 查询。

## 非目标

- 登录页和营销 Landing。
- ViewRegistry 管理。
- 图谱遍历算法。
- 权限过滤。
- AI 模型调用。

## TODO

- 选择查询缓存库并固定 query key 结构。
- 定稿 Display API：entity、topic、context、search 是否统一 endpoint。
- 明确 resource signed URL 与预览流程。
- 明确 operation 完成后 projection 的确认与刷新机制。
