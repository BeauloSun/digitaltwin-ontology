# Manju 文件级架构蓝图

> 本文件是 `arch/` 的目录索引和跨文件约束，唯一不对应未来代码文件的 Markdown。
> 当前阶段只做设计，不在 `arch/` 中写 Rust、TypeScript 或 Python 实现。

## 1. 蓝图规则

除本索引外，每份 Markdown 必须唯一对应一个未来文件，并在标题下写明目标路径：

```text
arch/frontend/src/api/http_client.md
  -> frontend/src/api/http_client.ts

arch/backend/core/domain/entity.md
  -> backend/src/domain/entity.rs

arch/database/mongo_entity_store.md
  -> backend/src/adapters/mongo_entity_store.rs
```

每份蓝图至少回答：

1. 文件只负责什么。
2. 拥有哪些数据结构和不变量。
3. 对外公开、crate 内公开和文件私有的接口分别是什么。
4. 允许依赖谁，禁止依赖谁。
5. 读写、错误、并发和幂等如何处理。
6. 哪些内容明确不属于该文件。
7. 哪些问题仍是 TODO，必须在实现前确认。

蓝图 review 通过后才创建目标文件。实现接口变化时必须同步修改对应蓝图。

Rust 异步 ABI 统一如下：需要被 adapter/fake 动态实现的 Store、Gateway、认证等 port 使用 `#[async_trait::async_trait]`，采用默认的 `Send` future；只在 crate 内静态泛型组合的 application facade 使用 Rust 1.75+ RPITIT（`fn -> impl Future + Send`）。蓝图中不得留下没有 `Send` 约束的裸 trait `async fn`，从而保证 Axum/Tokio handler 可以安全跨 worker 调度。

## 2. 决策权威顺序

发生冲突时按以下顺序判断：

1. 用户最新明确决策。
2. 本目录已经 review 通过的逐文件蓝图。
3. `architecture-todo.md` 中标记为已敲定的决策。
4. `design.md` 的领域语义和长期目标。
5. 现有代码及旧 README。

因此，旧 `backend/README.md` 中的 Go/Java、PostgreSQL 单库方案属于历史方案，不能覆盖当前的 Rust、MongoDB、MinIO 决策。旧代码暂时保留，但新架构不能反向依赖它。

## 3. 当前技术基线

| 区域 | 当前选择 | 边界 |
|---|---|---|
| Web 前端 | React + TypeScript | 只调用公开 HTTP/SSE 合约，不读取数据库或内部 Registry |
| 核心后端 | Rust 模块化单体 | 行业无关领域、权限、可信操作、服务编排和端口 |
| App 协议 | REST-first + JSON | OpenAPI 为事实合约；SSE 处理单向流，WebSocket 暂缓 |
| AI 工具入口 | Python HTTP MCP Server | 只调用 Rust API，不直接调用 Store 或数据库 |
| 结构化存储 | MongoDB adapter | 只实现数据库无关 Store 端口 |
| 对象存储 | S3-compatible adapter，MVP 使用 MinIO | 文件正文不进入 Entity 或 MongoDB 文档 |

第一阶段不引入 GraphQL-first、gRPC-first、专用图数据库、Redis、向量数据库或全文搜索引擎。将来增加这些能力时，应新增 adapter 或 projection，而不是修改领域语义。

## 4. 总体架构

```mermaid
flowchart LR
  Browser["React Web App"] -->|"REST / JSON"| HTTP["Rust HTTP Adapter"]
  Browser -->|"SSE"| Stream["Rust SSE Adapter"]
  MCP["Python MCP Server"] -->|"REST / JSON"| HTTP

  HTTP --> Services["Application Services"]
  Stream --> RuntimeEvents["Runtime Event Source"]
  Services --> Permission["Permission Gate"]
  Services --> Trust["Trust Gateway"]
  Services --> Domain["Domain Models"]
  Services --> Ports["Store Ports"]
  Ports --> Outbox["Operation Outbox"]
  Outbox --> Worker["Projection Worker"]
  Worker --> Projections["Display / Context / Search"]
  Worker --> RuntimeEvents

  Ports --> Mongo["MongoDB Adapters"]
  Ports --> ObjectStore["S3-compatible Adapter"]
  Mongo --> MongoDB[(MongoDB)]
  ObjectStore --> MinIO[(MinIO)]
```

依赖只能朝内：

```text
Domain / Core
      ↑
Ports + Registry
      ↑
Application Services
      ↑
HTTP / MCP driving adapters

MongoDB / MinIO driven adapters -> implement Ports
```

禁止出现：

```text
domain -> HTTP / Tokio / MongoDB / MinIO
service -> BSON / Mongo query / S3 SDK
HTTP handler -> Store adapter
frontend -> StoragePointer / ViewRegistry / database document
Python MCP -> MongoDB / MinIO
```

## 5. 三端职责

### 5.1 前端：显示和交互端

前端负责：

- 路由、会话、临时交互状态和可分享 URL 状态。
- 消费后端返回的 `DisplayView` 并选择本地受信任 renderer。
- 首屏加载 Entity 的立即展示数据。
- Connection、Resource、审计记录和 AI stream 按面板懒加载。
- 显示权限拒绝、治理原因、操作进度和证据链。

前端不负责：

- 判断业务事实、权限或治理规则。
- 从 Topic 名称推断页面代码。
- 保存完整 Entity、所有 Connection 和所有资源的超级对象。
- 接收或执行后端下发的任意代码。

### 5.2 后端：领域和编排核心

后端负责：

- 定义 Topic、Entity、Connection、Context、Resource、Action 和 Calculation 的领域语义。
- 强制执行权限、治理、可信操作和乐观并发。
- 通过 Store 端口访问数据，不依赖数据库语法。
- 通过 DisplayService 输出前端可消费的 read model。
- 通过 StorageRegistry 完成逻辑 ID 到物理位置的寻址。
- 通过 Projection 和 runtime event 支持快速读取与 SSE。

采用模块化单体作为 MVP，而不是先拆微服务。领域模块保持清晰边界，未来只有在独立扩缩容或故障域确有需要时才拆服务。

### 5.3 数据库端：基础存储能力

数据库端只提供：

- 文档读取、插入、CAS 替换、删除和基础索引查询。
- append-only TrustEvent 写入和顺序读取。
- 可重建 projection 的幂等 upsert。
- 对象的流式 put/get/head/delete。

数据库不负责 Topic 语义、权限规则、图谱治理、Display 选择或业务级级联删除。Mongo validator 是防御层，不能代替领域校验。

## 6. 聚合与 Registry 原则

采用“有界领域对象 + 独立增长型 Registry/Store”的混合模型。

### 放进 Topic / Entity 的条件

同时满足以下条件时，数据可以作为聚合的一部分：

- 与聚合具有相同生命周期和一致性边界。
- 数量有明确上限，不会持续无界增长。
- 创建或修改聚合时必须一起校验。
- 是当前状态，而不是完整历史。

当前建议：

- Topic 逻辑拥有与其 schema 同版本的 PropertyDefinition；跨 Topic 的 property lookup 可以是 projection/index，而不是第二事实源。
- Entity 逻辑拥有 envelope 和有界的当前 PropertyFact。
- MongoDB MVP 可将当前 PropertyFact 嵌入 Entity 文档；Store 端口隐藏该物理选择。
- `design.md` 的 Topic Registry 语义由 `MetadataStore` 的 `(tenant_id, topic_id)` point read/唯一索引承担；可增加失效可控的只读 cache，但不建立第二套 mutable Topic truth。Entity Registry 语义由 durable `StorageRegistryStore` 和可重建进程 cache 承担。

### 必须独立的内容

- Connection / ContextMembership：数量持续增加且有独立查询与生命周期。
- UploadSession：可过期的 staging workflow state，生命周期早于正式 Resource。
- Resource 与 ResourceBinding：两个独立聚合；文件正文进入 ObjectStore，绑定可以随后独立创建。
- TrustEvent：append-only 历史。
- Display/Search/AI Projection：可重建读模型。
- StoragePointer：只属于 StorageRegistry，不属于 Entity。

## 7. 多租户基线

当前 MVP 蓝图从第一天引入 `TenantId`：

- 每个非全局领域记录、查询和权限上下文都必须包含 `TenantId`。
- Store 接口不能只用裸 `EntityId` 查询租户数据。
- MongoDB 的非全局唯一索引以 `tenant_id` 为首字段。
- 系统内置定义使用明确的 system scope，不通过空 tenant 表示。
- 单租户部署仍使用一个固定 tenant，避免未来进行破坏性迁移。

该项已作为全部端口、索引和公开授权上下文的架构基线；若 review 决定改为单租户专用产品，需要单独 ADR，而不是在 adapter 中省略 tenant 条件。

## 8. 读取流程

Entity 首屏读取：

```text
HTTP Handler
  -> 解析身份和 TenantId
  -> EntityService
  -> PermissionGate.authorize(read_entity)
  -> StorageRegistry.resolve(topic_id, entity_id)
  -> EntityStore.get(pointer)
  -> 字段级权限过滤
  -> DisplayService 读取 View config / projection
  -> HTTP DTO
```

Entity 的 pointer 必须先解析，因此 pointer 与正文读取不能使用 `try_join!`。获得 Entity 与授权上下文后，互不依赖的 View config、Connection summary、Resource summary 和 Projection 可以在 service 层使用 `tokio::try_join!` 并行读取。

所有读操作都经过 PermissionGate；TrustGateway 只处理有副作用的操作，不参与普通读取。

## 9. 正式写入流程

MVP 不把 TrustEvent 简化为一条普通日志，也暂不承诺完整 Event Sourcing。建议采用可恢复的 operation ledger：

```text
HTTP Command + Idempotency-Key
  -> authenticate
  -> PermissionGate.authorize
  -> parse + canonicalize + immutable/static validation
  -> reserve idempotency key + operation ID
  -> append TrustOperationIntent
  -> 从 durable append result 签发 RecordedIntent / AuthorizedWrite
  -> 仅 reservation owner 执行 mutable read、If-Match、domain/governance validation
  -> domain apply + CAS 写入当前状态
  -> append TrustOperationCommitted 或 TrustOperationFailed
  -> 从 durable result append 生成 TrustReceipt
  -> 完成并 durable ack 明确的 post-commit operational marker（若有）
  -> 写入内部 OperationOutboxEvent
  -> ProjectionWorker 更新 projection
  -> 映射最小化 RuntimeEvent 并发布 SSE
  -> 返回 OperationReceipt / operation status
```

约束：

- 所有正式 mutation 必须通过 Service + TrustGateway，不能从 Handler 直写 Store。
- 每次请求都先认证、授权并计算 canonical command hash；但依赖当前状态的读取、If-Match/schema-active/唯一性/治理判断必须放在 reservation 的 `Acquired` apply closure 内。`ExistingCompleted/ExistingPostCommit/ExistingFailed/ExistingInProgress` 直接重放或返回状态，不能先用已变化的 current state 把同 key 同 command 的响应丢失重试错误地变成 404/409/412。
- 当前状态仍是业务读取的权威来源；Trust ledger 是不可变的操作与审计事实。
- 每次写入携带 `operation_id`、`expected_version` 和 idempotency key。
- 幂等 reservation 发生在 intent append 前；reservation 只能保存控制面 marker，不能写业务 current state。
- 纯 domain event builder 不能生成 `RecordedIntent`/`TrustReceipt`；二者必须消费相应 Store append result。
- 进程在 intent 与结果之间崩溃时，恢复 worker 必须根据 operation id 和聚合版本完成或标记失败。
- 多副作用 recovery plan 必须包含 versioned step manifest；authorizer 对每个具体 target/payload fingerprint 签发独立、lease-bound `AuthorizedRecoveryStep<T>`，Store 不接受可与任意 payload 重配的整计划 root capability。
- 自动恢复无法判定时进入可观察、fail-closed 的 `manual_review`。MVP 不提供临时 repair proof 或回滚 prepared state 的后门；未来 admin repair 必须先用独立 ADR 定义新的 Trust operation、持久化 fence、其自身 recovery plan 与 crash matrix，且对已可见事实坚持 forward-only。
- MongoDB 与 MinIO 之间不设计分布式事务。Resource 流程使用 UploadSession、staging object、checksum、operation ledger 和 orphan GC；complete Resource 与 bind Entity 是两个 operation。
- outbox 是内部 operation lifecycle/committed-mutation envelope，不是公开 SSE payload；公开 runtime event 必须经过 allowlist、权限范围和数据最小化映射。

当前基线已固定为 portable two-phase：reservation → intent append → current-state CAS → result append → outbox/recovery。Mongo transaction 可作为部署能力优化，但不得改变 type-state、幂等和恢复语义；具体 transaction grouping、marker 与补偿表仍需实现 ADR 定稿。

## 10. 删除语义

当前建议：

| 对象 | 对外语义 | 物理语义 |
|---|---|---|
| Topic | deprecate | 保留定义；阻止新 Entity，迁移完成后再决定清理 |
| Entity | archive | 保留当前状态和 TrustEvent；默认查询过滤 |
| Connection | deprecate/revoke | 正式 Edge 以 version CAS 保留并改变状态；membership projection 写 tombstone，物理 purge 仅走独立 retention/legal/tenant-teardown 流程 |
| ResourceBinding | unbind | metadata 标记解除；对象按 retention 异步清理 |
| StorageRegistry entry | hard delete | 只删除寻址，不级联删除正文 |
| Projection | hard delete/rebuild | projection 不是事实来源 |

## 11. API 与事件边界

- REST 路径只暴露 Session、Topic、Entity、Graph、Context、Upload、Resource、Display、Action、Operation、Search 和 AI session 概念。
- 成功响应返回资源 DTO；错误使用稳定 `code` 的 Problem Details 结构。
- `ETag` / `If-Match` 或明确的 `expected_version` 承担乐观并发，最终选择记录在 OpenAPI 蓝图中。
- 所有 mutation 支持 `Idempotency-Key`。
- SSE 只输出已权限过滤的 runtime event、AI token 和 operation progress，不直接输出 TrustEvent document；公开 envelope 带 `stream_epoch`，sequence 只在同 epoch + tenant + subject 内单调，跨 epoch 必须 REST resync。
- OpenAPI 生成 TypeScript DTO/client；前端不手写重复 wire type。

## 12. 第一条完整验证链路

蓝图通过后，第一条实现链路应覆盖：

```text
创建 Topic
  -> 激活 schema
  -> 创建 Entity
  -> TrustGateway reserve + durable intent
  -> StoragePlanner 产生 StoragePlacementDecision
  -> recovery plan CAS 固化 durable winner
  -> EntityStore 写正文 + StorageRegistry 写寻址
  -> Trust ledger 记录 committed result
  -> 创建 IN_CONTEXT Connection
  -> 创建 UploadSession 并流式上传到 MinIO
  -> complete 为正式 Resource
  -> 独立绑定 Resource 到 Entity
  -> 生成 Display projection
  -> React 首屏显示 Entity
  -> 懒加载 Connection 与 Resource
```

该链路必须同时验证权限前置、版本冲突、幂等重试、部分失败恢复和字段过滤。

## 13. Review 前的阻塞决策

以下项目会在逐文件蓝图中继续标为 TODO：

1. Topic 已固定逻辑拥有完整、数量有界且同 schema version 的 PropertyDefinition；仍需确定兼容性 diff、migration 与 active-schema rollback 规则。
2. Portable two-phase 已定为正确性基线；仍需确认可选 Mongo transaction grouping、recovery 补偿表、lease/backoff 和 retention 参数。
3. StorageRegistry 已统一为 entry-level CAS，EntityId 已固定为 tenant 内唯一；旧整表 load/store 方案已被替换。
4. ContextMembership 已固定为 `IN_CONTEXT` Connection 的可重建 projection；改变事实来源需要新 ADR。
5. 鉴权凭据采用同源 HttpOnly cookie 还是 Bearer/OIDC。
6. AI UI 是 Workspace 内面板还是独立路由。
7. Display projection 允许多旧，以及同步 fallback 的边界。
8. RuntimeEvent 已固定以 `stream_epoch` 界定单调序列区间；durable multi-instance source 的共享 epoch、allocator 与 retention 参数仍需实现 ADR。

## 14. Review 顺序

建议按以下顺序 review，避免先讨论 adapter 细节：

1. `contracts/`：前后端事实合约。
2. `backend/core/domain/`：领域对象的所有权边界。
3. `backend/core/ports/` 与 `services/`：依赖和权限/可信入口。
4. `database/`：MongoDB/MinIO 物理实现。
5. `frontend/`：DisplayView、交互和懒加载。
6. `mcp/`：AI 工具如何复用同一公开 API。

## 15. 当前蓝图清单

除本索引外，目前共有 80 份一对一蓝图。

### 契约

- [`contracts/openapi.md`](contracts/openapi.md) → `contracts/openapi.yaml`
- [`contracts/runtime_events.md`](contracts/runtime_events.md) → `contracts/runtime_events.schema.json`

### 后端 Core / Domain

- [`backend/core/ids.md`](backend/core/ids.md) → `backend/src/core/ids.rs`
- [`backend/core/control.md`](backend/core/control.md) → `backend/src/core/control.rs`
- [`backend/core/storage.md`](backend/core/storage.md) → `backend/src/core/storage.rs`
- [`backend/core/domain/topic.md`](backend/core/domain/topic.md) → `backend/src/domain/topic.rs`
- [`backend/core/domain/entity.md`](backend/core/domain/entity.md) → `backend/src/domain/entity.rs`
- [`backend/core/domain/connection.md`](backend/core/domain/connection.md) → `backend/src/domain/connection.rs`
- [`backend/core/domain/context.md`](backend/core/domain/context.md) → `backend/src/domain/context.rs`
- [`backend/core/domain/resource.md`](backend/core/domain/resource.md) → `backend/src/domain/resource.rs`
- [`backend/core/domain/permission.md`](backend/core/domain/permission.md) → `backend/src/domain/permission.rs`
- [`backend/core/domain/property.md`](backend/core/domain/property.md) → `backend/src/domain/property.rs`
- [`backend/core/domain/trust.md`](backend/core/domain/trust.md) → `backend/src/domain/trust.rs`
- [`backend/core/domain/action.md`](backend/core/domain/action.md) → `backend/src/domain/action.rs`
- [`backend/core/domain/calculation.md`](backend/core/domain/calculation.md) → `backend/src/domain/calculation.rs`
- [`backend/core/domain/display.md`](backend/core/domain/display.md) → `backend/src/domain/display.rs`

### 后端 Registry / Ports

- [`backend/core/registry/storage_registry.md`](backend/core/registry/storage_registry.md) → `backend/src/registry/storage_registry.rs`
- [`backend/core/registry/view_registry.md`](backend/core/registry/view_registry.md) → `backend/src/registry/view_registry.rs`
- [`backend/core/ports/metadata_store.md`](backend/core/ports/metadata_store.md) → `backend/src/ports/metadata_store.rs`
- [`backend/core/ports/entity_store.md`](backend/core/ports/entity_store.md) → `backend/src/ports/entity_store.rs`
- [`backend/core/ports/graph_store.md`](backend/core/ports/graph_store.md) → `backend/src/ports/graph_store.rs`
- [`backend/core/ports/resource_store.md`](backend/core/ports/resource_store.md) → `backend/src/ports/resource_store.rs`
- [`backend/core/ports/object_store.md`](backend/core/ports/object_store.md) → `backend/src/ports/object_store.rs`
- [`backend/core/ports/operation_store.md`](backend/core/ports/operation_store.md) → `backend/src/ports/operation_store.rs`
- [`backend/core/ports/ai_gateway.md`](backend/core/ports/ai_gateway.md) → `backend/src/ports/ai_gateway.rs`
- [`backend/core/ports/runtime_event_source.md`](backend/core/ports/runtime_event_source.md) → `backend/src/ports/runtime_event_source.rs`
- [`backend/core/ports/permission_engine.md`](backend/core/ports/permission_engine.md) → `backend/src/ports/permission_engine.rs`
- [`backend/core/ports/trust_event_store.md`](backend/core/ports/trust_event_store.md) → `backend/src/ports/trust_event_store.rs`
- [`backend/core/ports/projection_store.md`](backend/core/ports/projection_store.md) → `backend/src/ports/projection_store.rs`
- [`backend/core/ports/storage_registry_store.md`](backend/core/ports/storage_registry_store.md) → `backend/src/ports/storage_registry_store.rs`

### 后端 Services

- [`backend/core/services/topic_service.md`](backend/core/services/topic_service.md) → `backend/src/services/topic_service.rs`
- [`backend/core/services/entity_service.md`](backend/core/services/entity_service.md) → `backend/src/services/entity_service.rs`
- [`backend/core/services/graph_service.md`](backend/core/services/graph_service.md) → `backend/src/services/graph_service.rs`
- [`backend/core/services/resource_service.md`](backend/core/services/resource_service.md) → `backend/src/services/resource_service.rs`
- [`backend/core/services/display_service.md`](backend/core/services/display_service.md) → `backend/src/services/display_service.rs`
- [`backend/core/services/operation_service.md`](backend/core/services/operation_service.md) → `backend/src/services/operation_service.rs`
- [`backend/services/permission_service.md`](backend/services/permission_service.md) → `backend/src/services/permission_service.rs`
- [`backend/services/trust_gateway.md`](backend/services/trust_gateway.md) → `backend/src/services/trust_gateway.rs`
- [`backend/services/storage_planner.md`](backend/services/storage_planner.md) → `backend/src/services/storage_planner.rs`
- [`backend/services/search_service.md`](backend/services/search_service.md) → `backend/src/services/search_service.rs`
- [`backend/services/ai_service.md`](backend/services/ai_service.md) → `backend/src/services/ai_service.rs`

### 后端 Runtime / HTTP / Workers

- [`backend/runtime/lib.md`](backend/runtime/lib.md) → `backend/src/lib.rs`
- [`backend/runtime/main.md`](backend/runtime/main.md) → `backend/src/main.rs`
- [`backend/runtime/config.md`](backend/runtime/config.md) → `backend/src/config.rs`
- [`backend/http/auth.md`](backend/http/auth.md) → `backend/src/http/auth.rs`
- [`backend/http/router.md`](backend/http/router.md) → `backend/src/http/router.rs`
- [`backend/http/dto.md`](backend/http/dto.md) → `backend/src/http/dto.rs`
- [`backend/http/handlers.md`](backend/http/handlers.md) → `backend/src/http/handlers.rs`
- [`backend/http/sse.md`](backend/http/sse.md) → `backend/src/http/sse.rs`
- [`backend/runtime/operation_recovery.md`](backend/runtime/operation_recovery.md) → `backend/src/workers/operation_recovery.rs`
- [`backend/runtime/orphan_gc.md`](backend/runtime/orphan_gc.md) → `backend/src/workers/orphan_gc.rs`
- [`backend/runtime/projection_worker.md`](backend/runtime/projection_worker.md) → `backend/src/workers/projection_worker.rs`
- [`backend/runtime/in_memory_runtime_events.md`](backend/runtime/in_memory_runtime_events.md) → `backend/src/adapters/in_memory_runtime_events.rs`

### MongoDB / S3-compatible Adapters

- [`database/mongo_context.md`](database/mongo_context.md) → `backend/src/adapters/mongo_context.rs`
- [`database/mongo_metadata_store.md`](database/mongo_metadata_store.md) → `backend/src/adapters/mongo_metadata_store.rs`
- [`database/mongo_entity_store.md`](database/mongo_entity_store.md) → `backend/src/adapters/mongo_entity_store.rs`
- [`database/mongo_storage_registry_store.md`](database/mongo_storage_registry_store.md) → `backend/src/adapters/mongo_storage_registry_store.rs`
- [`database/mongo_graph_store.md`](database/mongo_graph_store.md) → `backend/src/adapters/mongo_graph_store.rs`
- [`database/mongo_resource_store.md`](database/mongo_resource_store.md) → `backend/src/adapters/mongo_resource_store.rs`
- [`database/mongo_trust_event_store.md`](database/mongo_trust_event_store.md) → `backend/src/adapters/mongo_trust_event_store.rs`
- [`database/mongo_operation_store.md`](database/mongo_operation_store.md) → `backend/src/adapters/mongo_operation_store.rs`
- [`database/mongo_projection_store.md`](database/mongo_projection_store.md) → `backend/src/adapters/mongo_projection_store.rs`
- [`database/mongo_schema_indexes.md`](database/mongo_schema_indexes.md) → `backend/src/adapters/mongo_schema_indexes.rs`
- [`database/mongo_migrations.md`](database/mongo_migrations.md) → `backend/src/adapters/mongo_migrations.rs`
- [`database/s3_object_store.md`](database/s3_object_store.md) → `backend/src/adapters/s3_object_store.rs`

### React 前端

- [`frontend/src/main.md`](frontend/src/main.md) → `frontend/src/main.tsx`
- [`frontend/src/app/App.md`](frontend/src/app/App.md) → `frontend/src/app/App.tsx`
- [`frontend/src/app/router.md`](frontend/src/app/router.md) → `frontend/src/app/router.tsx`
- [`frontend/src/auth/session.md`](frontend/src/auth/session.md) → `frontend/src/auth/session.tsx`
- [`frontend/src/api/http_client.md`](frontend/src/api/http_client.md) → `frontend/src/api/http_client.ts`
- [`frontend/src/api/sse_client.md`](frontend/src/api/sse_client.md) → `frontend/src/api/sse_client.ts`
- [`frontend/src/api/generated/client.md`](frontend/src/api/generated/client.md) → `frontend/src/api/generated/client.ts`
- [`frontend/src/display/display_model.md`](frontend/src/display/display_model.md) → `frontend/src/display/display_model.ts`
- [`frontend/src/display/display_surface.md`](frontend/src/display/display_surface.md) → `frontend/src/display/display_surface.tsx`
- [`frontend/src/pages/workspace_page.md`](frontend/src/pages/workspace_page.md) → `frontend/src/pages/workspace_page.tsx`
- [`frontend/src/features/actions/action_panel.md`](frontend/src/features/actions/action_panel.md) → `frontend/src/features/actions/action_panel.tsx`
- [`frontend/src/features/ai/assistant_panel.md`](frontend/src/features/ai/assistant_panel.md) → `frontend/src/features/ai/assistant_panel.tsx`

### Python MCP

- [`mcp/server.md`](mcp/server.md) → `mcp/server.py`
- [`mcp/manju_client.md`](mcp/manju_client.md) → `mcp/manju_client.py`
- [`mcp/tools.md`](mcp/tools.md) → `mcp/tools.py`
