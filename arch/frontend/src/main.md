# 前端启动入口

> 对应未来文件：`frontend/src/main.tsx`

## 职责

- 找到浏览器根节点并挂载 React 应用。
- 从构建环境读取最小运行配置，并传给 App。
- 开发环境启用 React StrictMode。
- 引入全局样式入口，但不定义页面样式或业务主题。

## 数据结构 / Props

main.tsx 自身不定义领域数据。它只组装 AppProps：

    interface AppProps {
      apiBaseUrl: string;
      buildVersion: string;
    }

apiBaseUrl 缺省时使用同源 API；不能从这里注入 Topic、Entity 或 View 配置。

## 公开接口

- 无导出接口。
- 唯一外部效果是将 App 挂载到 DOM。

## 内部接口

- readRuntimeConfig(): AppProps
- resolveRootElement(): HTMLElement

这些函数仅服务启动过程，不向其他模块导出。

## 依赖允许 / 禁止

允许：

- react
- react-dom/client
- app/App
- 全局 CSS

禁止：

- 直接调用 REST、SSE 或数据库。
- 创建 actor、tenant、权限或业务默认值。
- 导入 Workspace、Action、AI 等具体 feature。

## 主要流程

1. 读取 apiBaseUrl 和 buildVersion。
2. 校验根节点存在。
3. createRoot。
4. 使用 StrictMode 渲染 App。

## 错误 / 状态

- 根节点不存在属于不可恢复的启动错误，应抛出包含固定错误码的异常。
- 配置缺失时使用明确的同源缺省值；非法 URL 应在挂载前失败。
- 不在此文件维护 loading、session 或网络状态。

## 非目标

- 路由定义。
- 登录流程。
- 查询缓存。
- DisplayView 解析。
- 业务对象 seed。

## TODO

- 确认生产环境配置采用 Vite env、运行时 config.json，还是两者结合。
- 确认是否接入前端错误上报；不能在这里记录敏感响应正文。
