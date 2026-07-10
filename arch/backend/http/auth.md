# `backend/src/http/auth.rs`

> 对应未来文件：`backend/src/http/auth.rs`
> 状态：架构草案；负责 HTTP 身份认证，不负责业务授权。

## 职责

- 从同源 session cookie 或 Bearer/OIDC token 提取凭据。
- 调用可替换的 identity verifier，得到 `VerifiedIdentity`。
- 解析允许的 tenant，并构造字段私有的 `RequestContext`。
- 处理 session 过期、注销、tenant 切换和认证错误。

## 数据结构

```rust
pub(crate) struct VerifiedIdentity {
    subject: ActorId,
    session_id: SessionId,
    allowed_tenants: Vec<TenantId>,
    attributes: AttributeBag,
    expires_at: Timestamp,
}

#[async_trait::async_trait]
pub(crate) trait IdentityVerifier: Send + Sync {
    async fn verify(&self, credentials: Credentials)
        -> Result<VerifiedIdentity, AuthenticationError>;
}
```

`VerifiedIdentity` 只由 verifier 构造。客户端 body 中的 actor/tenant 字段不能覆盖它。

## 认证与授权边界

```text
auth.rs:
  credential -> VerifiedIdentity -> RequestContext

PermissionEngine/service:
  RequestContext + action + resource -> AuthorizationProof
```

认证成功不表示有权读取任意 Entity。Handler 只能将 `RequestContext` 传给 service。

## 可见性

- middleware/extractor、VerifiedIdentity 和 verifier trait 为 `pub(crate)`。
- token claims、cookie key、OIDC client 和 cache 为 private。
- `AuthorizationProof` 不在本文件签发。

## 安全与错误

- 日志不记录 raw token/cookie。
- session fixation、CSRF、token audience/issuer/expiry 必须验证。
- tenant selection 只允许 identity 的 allowed tenant。
- 无凭据/无效凭据返回 `401`；具体资源无权限由 service 映射为 `404/403`。
- identity provider timeout 不降级为匿名生产访问。

## 依赖

允许依赖 HTTP framework、crypto/OIDC/session adapter 和 permission domain 的 `RequestContext`。禁止依赖 Store、MongoDB、Entity/Graph service 或 TrustGateway。

## 非目标

- 不求值资源权限，不签发 AuthorizedWrite/AuthorizedQuery，不记录业务 TrustEvent。
- 不接受 body 中的 actor/tenant 作为可信身份，不管理业务 session 内容。

## TODO

1. 同源 HttpOnly cookie 与 Bearer/OIDC 的最终选择。
2. CSRF 方案、session refresh 与 logout propagation。
3. MCP agent delegation token 格式。
4. Identity provider unavailable 时的可用性策略。
