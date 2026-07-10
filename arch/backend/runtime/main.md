# `backend/src/main.rs`

> 对应未来文件：`backend/src/main.rs`
> 状态：架构草案；这是最薄 binary entry，真实 composition root 位于 library-private `lib.rs::bootstrap`。

## 职责

- 启动 Tokio runtime。
- 调用 library 公开的窄入口 `manju::run_from_env()`。
- 将脱敏 `StartupFailure` 映射为进程 exit code。

## 启动顺序

```text
binary calls manju::run_from_env
-> private library bootstrap loads Config
-> init observability
-> build MongoContext / ObjectStore
-> verify schema version and required indexes
-> construct Store implementations
-> construct PermissionEngine / TrustGateway / Services
-> start recovery and projection workers
-> bind HTTP listener
-> mark readiness=true
```

生产启动只验证 migration 状态，不自动执行破坏性 migration。

## 接口

```rust
#[tokio::main]
async fn main() -> ExitCode;
```

`main` 不接触 `Config`、adapter 或 issuer；`run_from_env` 是 library 唯一为进程启动公开的函数。

## 可见性与依赖

- `main` 是 binary public entry；只依赖 library 的 `run_from_env/StartupFailure` 和 `ExitCode`。
- concrete adapter、Config、issuer、router 和 worker 对 binary 均不可见；它们只在 library-private bootstrap 装配。
- library/domain/service/handler 不得反向依赖 `main.rs`。

## 失败策略

- 配置无效、schema 版本不兼容或必要 Store 不可用：启动失败。
- MinIO 暂时不可用：如果 Resource 功能是 required，则启动失败；否则明确进入 degraded mode。
- projection worker 落后不阻止 liveness，但影响 readiness 或暴露 lag 指标。
- shutdown 先停止接收新 mutation，再等待 in-flight operation，最后关闭 worker/client。

## 非目标 / 禁止

- 不在这里加载配置、构造依赖、实现领域逻辑或 HTTP handler。
- 不把 adapter 放入全局 mutable static。
- 不使用默认空权限策略悄悄启动生产环境。

## TODO

1. 单进程中 API 与 worker 同启，还是以不同 process role 启动。
2. degraded readiness 的具体策略。
3. 本地/社区/企业 edition 的配置覆盖方式。
