# 前端会话上下文

> 对应未来文件：`frontend/src/auth/session.tsx`

## 职责

- 表达当前 actor、tenant、edition 和认证生命周期。
- 为 REST/SSE 请求提供身份上下文。
- 处理启动恢复、过期、退出和可选 tenant 切换。
- 明确区分“已登录”和“被授权执行某操作”。

## 数据结构 / Props

    interface ActorSession {
      actorId: string;
      activeTenantId: string;
      availableTenantIds?: string[];
      edition: "personal" | "community" | "enterprise";
      expiresAt?: string;
    }

    type SessionState =
      | { status: "loading" }
      | { status: "anonymous" }
      | { status: "authenticated"; session: ActorSession }
      | { status: "expired" }
      | { status: "error"; error: SessionError };

    interface SessionContextValue {
      state: SessionState;
      refresh(): Promise<void>;
      signOut(): Promise<void>;
      switchTenant?(tenantId: string): Promise<void>;
    }

## 公开接口

- SessionProvider
- useSession(): SessionContextValue
- ActorSession
- SessionState

## 内部接口

- loadCurrentSession()
- clearLocalSessionView()
- scheduleExpiryRefresh()

认证凭证的实际读取与写入必须封装；组件不应直接访问 token。

## 依赖允许 / 禁止

允许：

- React context
- HttpClient 的会话 endpoint
- 浏览器安全 cookie 或受控 credential provider

禁止：

- 在前端计算 role、permission 或图遍历权限。
- 将刷新 token 默认存入 localStorage。
- 因按钮被隐藏就认为操作已获授权。
- 读取数据库或 MCP。

## 主要流程

1. 应用启动后请求当前 session。
2. 成功时保存最小 ActorSession。
3. 请求层使用同源 cookie或受控 bearer provider。
4. session 过期时停止新写操作并尝试恢复。
5. tenant 切换成功后清空 tenant 相关查询缓存。

## 错误 / 状态

- 401：转为 anonymous 或 expired。
- 网络错误：保持 error，可重试，但不能伪装成 anonymous。
- tenant 切换失败：保留原 session。
- session 数据不得包含完整权限表或 secret。

## 非目标

- 权限引擎。
- Role/Permission 定义。
- UI feature flag 的最终授权。
- 企业 SSO 的具体实现。

## TODO

- 认证采用 cookie、bearer、OIDC 还是本地单用户模式。
- tenant 切换和 edition profile 的 REST 合约；authenticated session 必须有明确 active tenant，不能用 `undefined` 代表 system scope。
- SSE 如何复用认证以及 session 过期时如何断流。
