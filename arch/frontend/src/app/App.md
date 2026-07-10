# 前端应用组合根

> 对应未来文件：`frontend/src/app/App.tsx`

## 职责

- 组装 HTTP client、生成 API client、SessionProvider、查询缓存和 Router。
- 提供应用级错误边界与最外层 loading fallback。
- 只做依赖装配，不承载 Entity、Topic、Action 等页面逻辑。

## 数据结构 / Props

    interface AppProps {
      apiBaseUrl: string;
      buildVersion: string;
    }

    interface AppServices {
      api: ManjuApiClient;
      streams: SseClient;
    }

AppServices 是运行时依赖集合，不包含数据库连接、StoragePointer 或固定业务配置。

## 公开接口

- App(props: AppProps): JSX.Element
- AppProps

AppServices 默认仅供 App 内部向 Router 注入，不建立可任意访问的全局 service locator。

## 内部接口

- createAppServices(props): AppServices
- AppErrorBoundary
- AppLoadingFallback
- 查询缓存实例创建函数

内部实例在一次应用启动期间保持稳定，避免每次渲染重建 client。

## 依赖允许 / 禁止

允许：

- auth/session
- api/http_client
- api/sse_client
- api/generated/client
- app/router
- React 上下文与选定的查询缓存库

禁止：

- 依赖具体 Topic 名或 Action ID。
- 直接解释 DisplayView。
- 在 App 中执行正式写操作。
- 将权限判断实现成前端条件分支。

## 主要流程

1. 根据 AppProps 创建 HttpClient。
2. 由 HttpClient 创建 ManjuApiClient，并创建 SseClient。
3. 挂载 SessionProvider。
4. 挂载查询缓存 Provider。
5. 创建并渲染 Router。
6. 未捕获异常交给应用错误边界。

## 错误 / 状态

- 服务初始化失败：显示不可恢复的启动错误和 request/build 标识。
- session 尚未解析：显示中性启动状态，不提前渲染受保护内容。
- Router 页面异常：错误边界隔离，不能让整个 DOM 白屏。

## 非目标

- 页面导航菜单。
- Entity 数据缓存细节。
- Action 表单。
- AI 会话状态。
- 业务权限决策。

## TODO

- 查询缓存库优先评估 TanStack Query，尚未最终敲定。
- 定义错误上报、trace id 和隐私脱敏策略。
- 确认 Personal 与 Enterprise 是否需要不同 Provider，优先通过配置而非两套 App 实现。
