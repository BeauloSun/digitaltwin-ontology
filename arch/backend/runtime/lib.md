# `backend/src/lib.rs`

> 对应未来文件：`backend/src/lib.rs`
> 状态：架构草案；定义 Rust 模块化单体的库边界。

## 职责

- 声明 `core`、`domain`、`registry`、`ports`、`services`、`adapters`、`http` 和 `workers` 模块。
- 只 re-export 驱动 adapter 真正需要的 application facade 和公开 DTO/command 类型。
- 保证核心可以作为 library 测试，不依赖 HTTP server 启动。
- 在 library crate 内持有唯一 private `bootstrap` composition module；binary 只能调用一个窄 public run entry，不能直接访问 `pub(crate)` adapter/issuer。

## 模块图

```rust
pub mod core { pub mod ids; pub mod storage; pub mod control; }
pub mod domain {
    pub mod action; pub mod calculation; pub mod connection; pub mod context;
    pub mod display; pub mod entity; pub mod permission; pub mod property; pub mod resource;
    pub mod topic; pub mod trust;
}
pub mod ports {
    pub mod entity_store; pub mod graph_store; pub mod metadata_store;
    pub mod object_store; pub mod permission_engine; pub mod projection_store;
    pub mod operation_store; pub mod resource_store; pub mod storage_registry_store;
    pub mod trust_event_store; pub mod ai_gateway; pub mod runtime_event_source;
}
pub(crate) mod registry { pub mod storage_registry; pub mod view_registry; }
pub mod services {
    pub mod topic_service; pub mod entity_service; pub mod graph_service;
    pub mod resource_service; pub mod display_service; pub mod operation_service;
    pub mod permission_service; pub mod trust_gateway; pub mod storage_planner;
    pub mod search_service; pub mod ai_service;
}
pub(crate) mod adapters { /* explicitly list reviewed adapter files */ }
pub(crate) mod http { /* auth, dto, handlers, router, sse */ }
pub(crate) mod workers { /* operation_recovery, orphan_gc, projection_worker */ }
mod bootstrap { /* private composition: config + authorities + adapters + services + workers + HTTP */ }

pub struct StartupFailure { /* opaque, sanitized */ }
pub async fn run_from_env() -> Result<(), StartupFailure>;
```

MVP 由 `lib.rs` 使用 inline module declaration，暂不额外创建没有蓝图的 `mod.rs`/barrel 文件；若以后拆出 `mod.rs`，必须先新增对应 Markdown。`core/control.rs` 是共享 operation/projection/runtime-event/recovery-step 词汇的中立叶子模块，不依赖任何 domain；其中 `TargetRef::Operation` 只表达授权目标，不导入 OperationStore。

实际可见性由逐文件蓝图确认。Cargo 的 `src/lib.rs` 与 `src/main.rs` 是不同 crate；因此 binary 不参与内部 composition。真正 wiring 位于 library-private `bootstrap`，能访问同一 crate 的 `pub(crate)` adapter/worker/HTTP/issuer handle；对 binary 只暴露 `run_from_env` 与脱敏 `StartupFailure`。adapter 实现不构成公共 SDK。

## Rust 异步 ABI 与 composition root

MVP MSRV 不低于 Rust 1.75，并明确分成两种异步 trait ABI：

- `Operation/Graph/ResourceApplicationService` 这类只供 generic `HttpState` 静态分发的 application facade 使用 RPITIT：`fn (...) -> impl Future<Output = ...> + Send`。
- Store、PermissionEngine、Trust gateway 等需要 object-safe adapter/test double 的 port trait 统一标注 `#[async_trait::async_trait]`，impl 也标同一 attribute；使用默认的 boxed `Future + Send`，禁止 `#[async_trait(?Send)]`。
- concrete service 的固有方法可继续使用 `async fn`。禁止任何跨 module trait 保留未声明 `Send` 的裸原生 `async fn`；这会使 generic application facade 无法证明其 future 可运行于 Tokio multi-thread executor。

RPITIT application facade 有意不承诺 object safety；`HttpState` 使用具体泛型并静态分发。Port 的 boxed future 分配是换取 object safety 的明确成本。若以后需要运行时插件式 application-service selection，新增显式 boxed object-safe adapter并记录分配/取消语义 ADR，不能把现有 facade 偷换成 `dyn`。

bootstrap 只构造一份共享 `Arc<OperationService<...>>`，同一实例既注入 Graph/Resource，也放入 HTTP state；其内部的 `Arc<OperationStore>` 与 worker/Gateway 共用，不能为每个业务 service 重建 status service 或 operation adapter：

在构造任一 adapter/service 前，bootstrap 从 secret provider 取得一次 non-Clone `CapabilityAuthority` 并按 domain-separated labels 拆分 handles。issuer 只 move 给唯一 producer：read issuer 给 PermissionService、operation proof issuer 给 OperationStore、projection/outbox-worker issuer 给 ProjectionWorker、recovery/outbox-producer issuer 给 TrustGateway；对应 verifier 以只读 `Arc` 注入实际 Store adapter。特别是 MongoOperationStore 同时取得 operation proof issuer，以及 read/projection/outbox-producer/outbox-worker/system verifier 和可信 clock；它绝不取得这些 capability 的 issuer。拆分后 root authority 立即 drop，任何长期 state 都不保存可重新分配全套权限的 root handle。

```rust
async fn build_application(config: Config) -> Result<RunningApplication, StartupFailure> {
    let mongo = MongoContext::connect_strong(&config.mongo).await?;
    let handles = CapabilityAuthority::from_secret(load_capability_secret(&config)?)?
        .split_domain_separated()?;
    // 伪代码中的 destructure 会把每个 non-Clone issuer move 给唯一 owner，
    // verifier 则按蓝图包入 Arc 后共享给对应 adapter。
    let permission = Arc::new(PolicyPermissionEngine::new(
        /* query/read issuers + metadata/system-read dependencies */
    )?);
    let operation_store = Arc::new(MongoOperationStore::new(
        Arc::clone(&mongo),
        /* OperationProofIssuer */
        /* Arc<AuthorizedReadVerifier> + Arc<ProjectionCapabilityVerifier> */
        /* Arc<OperationOutboxCapabilityVerifier> */
        /* Arc<OperationOutboxWorkerCapabilityVerifier> */
        /* Arc<SystemCapabilityVerifier> + trusted Clock + strong profile */
    )?);
    let trust_gateway = Arc::new(TrustGateway::new(
        Arc::clone(&trust_store),
        Arc::clone(&operation_store),
        recovery_protector,
        Arc::clone(&clock),
        /* OperationProofVerifier + recovery/outbox producer issuers */
        /* Trust append capability issuer + append receipt verifier */
    )?);

    let operation_service = Arc::new(OperationService::new(
        Arc::clone(&operation_store),
        Arc::clone(&permission),
    ));
    let graph_service = Arc::new(GraphService::new(
        Arc::clone(&metadata_store),
        Arc::clone(&entity_store),
        Arc::clone(&graph_store),
        Arc::clone(&permission),
        Arc::clone(&trust_gateway),
        Arc::clone(&storage_registry),
        Arc::clone(&operation_service),
    ));
    let resource_service = Arc::new(ResourceService::new(
        Arc::clone(&entity_store),
        Arc::clone(&resource_store),
        Arc::clone(&object_store),
        Arc::clone(&permission),
        Arc::clone(&trust_gateway),
        Arc::clone(&storage_registry),
        Arc::clone(&operation_service),
        upload_identity_factory,
    ));

    let http_state = HttpState {
        graph_service: Arc::clone(&graph_service),
        resource_service: Arc::clone(&resource_service),
        operation_service: Arc::clone(&operation_service),
        /* remaining application facades */
    };
    let recovery_worker = OperationRecoveryWorker::new(
        Arc::clone(&operation_store),
        Arc::clone(&trust_gateway),
        RecoveryTargetStores::new(
            Arc::clone(&entity_store),
            Arc::clone(&storage_registry_store),
            Arc::clone(&graph_store),
            Arc::clone(&resource_store),
        ),
        runtime_recovery_capability_provider,
        Arc::clone(&clock),
    )?;
    let projection_worker = ProjectionWorker::new(
        Arc::clone(&operation_store),
        /* projectors + projection issuer + outbox-worker issuer + runtime mapper */
    );
    RunningApplication::start(http_state, recovery_worker, projection_worker, /* GC */).await
}
```

`Arc::clone` 只共享 ownership；authorization capability、request actor 和 recovery lease 仍是逐调用/线性值，绝不能放入这些长期 service 实例。构造函数接收已经完成配置校验的 dependency，内部不得再次读取环境或创建 adapter。

## 公开面

```text
pub:
  stable ID/value types
  domain read-only views/snapshots needed by ports
  service commands/results
  Store port traits needed by adapters

pub(crate):
  aggregate mutation methods
  registry engine
  adapter concrete types
  HTTP wiring and worker implementation
  bootstrap composition and authority handles

private:
  invariant helpers
  BSON/S3 conversion
  mutation staging state
```

## 依赖规则

- `domain` 主要依赖 `core`；共享 `TargetRef/SubjectRef/OperationState/ProjectionKind` 统一来自 `core/control`。依赖方向固定为 `trust -> permission -> core`，Permission 不引用 RecordedIntent/TrustReceipt；其他跨 domain 只允许逐文件明确列出的只读值/type-state，必须保持无环且禁止依赖 ports/adapters/runtime。
- `ports` 依赖 `core/domain`，不能依赖 concrete adapter。
- `services` 依赖 `domain/ports/registry`。
- `adapters` 实现 `ports`，可以依赖数据库 SDK。
- `http` 只依赖 `services` 和 OpenAPI DTO 映射。
- `workers` 通过 service/port 执行恢复，不直接复制业务规则。
- `bootstrap` 是唯一允许同时依赖 config、concrete adapters、issuer factories、services、HTTP 和 workers 的模块；其他模块不得加载 secret/config 来自行创建 authority。
- bootstrap 对 `TrustAppendAuthority` 只调用一次 domain-separated split：Gateway 获得 capability issuer + receipt verifier，MongoTrustEventStore 获得 capability verifier + receipt issuer；root 和临时 handles 随即 move/drop，不进入可 Clone service state。
- recovery cipher concrete type 可以保持 adapter-private，但 adapter module 必须提供 `pub(crate)` opaque factory（例如返回 `impl RecoveryCipher`）；bootstrap 用它构造 core-owned `RecoveryPlanProtector`。binary 仍不能命名 factory/concrete type。
- bootstrap 用同一`OperationStore`与`PermissionEngine`构造只读`OperationService`，将其facade注入GraphService/ResourceService用于完整InProgress view，并放入`HttpState`处理`GET /operations/{id}`；Graph/Resource handler返回202时均指向这一统一status service，handler不持有Store。

## 非目标

- 不创建全局 service locator。
- 不在隐式库初始化时读取环境变量、启动 Tokio runtime 或连接数据库；只有显式调用 `run_from_env()` 才执行 bootstrap。
- 不通过 `pub use adapters::*` 暴露 MongoDB/MinIO。

## TODO

1. MVP 使用单 crate，还是在蓝图稳定后拆为 `manju-core`、`manju-storage`、`manju-api` 三个 crate。
2. 对外是否提供 Rust SDK；MVP 默认只提供 HTTP API。
