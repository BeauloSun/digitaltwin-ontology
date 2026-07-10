# 通用对象路由

> 对应未来文件：`frontend/src/app/router.tsx`

## 职责

- 定义只依赖逻辑 ID 的 Web App 路由。
- 将 URL 参数转换成 WorkspaceTarget。
- 为受保护路由接入 session gate。
- 提供可复用的路径生成函数，避免组件手拼 URL。

## 数据结构 / Props

    type WorkspaceTarget =
      | { kind: "home" }
      | { kind: "topic"; topicId: string }
      | { kind: "entity"; entityId: string }
      | { kind: "context"; hubEntityId: string }
      | { kind: "search"; query?: string }
      | { kind: "ai"; entityId?: string };

    interface RouterDependencies {
      api: ManjuApiClient;
      streams: SseClient;
    }

建议路径：

- /workspace
- /topics/:topicId
- /entities/:entityId
- /contexts/:hubEntityId
- /search
- /ai

## 公开接口

- createAppRouter(deps: RouterDependencies)
- entityPath(entityId)
- topicPath(topicId)
- contextPath(hubEntityId)
- WorkspaceTarget

## 内部接口

- parseRouteParams()
- ProtectedRoute
- NotFoundRoute
- 将每个路由包装成 WorkspacePage 所需 Props 的 route element

## 依赖允许 / 禁止

允许：

- pages/workspace_page
- auth/session
- React 路由库
- API 和 stream 的抽象类型

禁止：

- CustomerPage、TaskRoute、ProjectLayout 等业务专用路由。
- 通过 Topic 名推断组件。
- 在 loader 中绕过生成 client 直接 fetch。
- 把权限失败改写成资源不存在，除非后端合约明确要求。

## 主要流程

1. 匹配 URL 并解析稳定逻辑 ID。
2. session gate 确认可进入应用壳。
3. 构造 WorkspaceTarget。
4. 将 target 和依赖交给 WorkspacePage。
5. 导航只改变 URL；实际显示模型由后端 DisplayEngine 返回。

## 错误 / 状态

- 非法或空 ID：本地返回 bad route，不发请求。
- 未登录或 session 过期：进入认证恢复流程。
- 无匹配路由：显示通用 404。
- 后端 403、404 由 WorkspacePage 按 API 错误展示。

## 非目标

- 定义 Topic 的导航层级。
- 保存查询结果。
- 决定默认 ViewKind。
- 实现 Desktop 或 Mobile 路由。

## TODO

- 敲定 React Router 版本及 data router 使用方式。
- AI 是独立 /ai 路由还是仅作为 workspace 面板，当前保留两者兼容。
- 登录、回调和退出路径需等待认证协议。
- `/entities/:entityId` 是否保持 canonical URL，取决于后端是否为双层 StorageRegistry 提供 EntityId 到 TopicId 的内部二级索引；前端不能自行从 ID 推断 Topic。
