# MongoContext 设计

> 对应未来文件：`backend/src/adapters/mongo_context.rs`
>
> 状态：架构草案，待 review。本文只描述 MongoDB adapter 的内部连接上下文，不定义 core storage port。

## 1. 职责

`MongoContext` 是 MongoDB adapter 的共享基础设施，负责：

- 根据后端配置创建并持有 MongoDB client 与目标 database。
- 保存该物理数据库实例对应的 `DatabaseId`。
- 为各 Mongo store adapter 提供内部 collection handle。
- 统一连接池、超时、read concern、write concern 和重试配置。
- 提供启动健康检查和就绪状态检查。
- 将驱动错误转换为 adapter 内部错误信息，并对日志中的连接串和凭证脱敏。

它不负责业务数据访问、权限判断、可信事件编排或 storage target 分配。

## 2. 内部数据结构

建议的概念结构：

```text
MongoContext
  database_id: DatabaseId
  client: Mongo Client
  database: Mongo Database
  settings:
    connect_timeout
    operation_timeout
    server_selection_timeout
    max_pool_size
    read_concern
    write_concern
  consistency_profiles:
    strong_after_operation
    eventual_projection
  capabilities:
    transactions_available
    change_streams_available
    majority_read_write_available
```

`capabilities` 只能供 adapter 或运维诊断使用，不能让 core 依赖 MongoDB transaction、change stream 或 Atlas Search。

配置至少包含：

```text
database_id
connection_uri_secret_ref
database_name
timeouts
pool_limits
read_preference
write_acknowledgement
strong_after_operation:            # MVP 固定，不允许部署配置降级
  read_preference: primary
  read_concern: majority
  write_concern: { w: majority, journal: true }
```

配置中保存 secret reference，而不是在领域配置或日志中保存明文密码。

## 3. 内部接口

未来接口形状可参考：

```text
connect(config) -> MongoContext
database_id() -> &DatabaseId
collection<T>(collection_name) -> typed collection handle
ping() -> Result<HealthStatus, StoreError>
capabilities() -> MongoCapabilities
strong_after_operation() -> StrongMongoConsistency
eventual_projection() -> EventualMongoConsistency
```

`collection<T>` 仅允许在 `adapters::mongodb` 内使用，不得通过 repository/store port 返回。

`StrongMongoConsistency` 是 opaque typed profile，不是任意 driver option bag。Operation status、required projection write/ack，以及 Completed 后承诺 read-your-write 的 Entity/Graph/Resource normal read只能取得这个 profile；adapter不能逐调用覆盖为secondary/local/acknowledged。`EventualMongoConsistency` 仅可用于明确标注 stale-tolerant 的后台扫描/optional projection，不得进入上述normal read路径。

若未来增加 transaction helper，它只能作为 adapter 的可选优化：

```text
run_optional_transaction(operation)
```

任何 core 正确性都不能依赖该 helper 成功启用。

## 4. 可见性

- `MongoContext`：`pub(crate)`，仅供 library-private bootstrap 和 Mongo adapter 使用；binary main 不可见。
- Mongo collection 名、驱动 handle 和 capability 探测结果：模块内部或 `pub(super)`。
- 不通过 REST、MCP、Plugin SDK 或 core crate 对外公开。
- 不允许 core model 出现 `mongodb::bson::Document`、`ObjectId`、`ClientSession` 等类型。

## 5. 依赖

允许依赖：

- `mongodb` / `bson`
- `serde`
- async runtime
- tracing / metrics
- 后端配置模块
- core 中的 `DatabaseId` 和通用 `StoreError`

禁止依赖：

- HTTP handler
- 权限策略实现
- Trust Gateway
- 业务 Topic/Entity service
- MinIO/S3 adapter

## 6. 错误、并发与重试

- Mongo client 应被安全共享，不为每个请求创建新 client。
- MVP 的 Completed/read-your-write 闭环固定为：required projection先以 majority+journal write concern成功 → OperationStore随后以同等write concern写Completed → status与normal projection read都使用primary+majority。观察到Completed意味着此前 required projection已在majority commit point之前完成；后续primary+majority读取不会退回到更旧secondary/local视图。任何无法提供该profile的部署readiness失败，而不是静默降级。
- 连接建立失败映射为 `Unavailable`；操作超时映射为 `Timeout`。
- 驱动错误的详细 source 只进入脱敏内部日志，不直接返回 API。
- driver retryable read/write 可以开启，但不得重试非幂等的多步骤业务流程。
- readiness 需要验证目标 database 可访问、replica-set primary可选中且 majority read/write profile实际可用；不要求所有 collection 已有数据。
- 关闭流程由应用生命周期管理，不由各 store adapter 独立关闭 client。

## 7. 非目标

- 不选择某条 Entity 应存入哪个数据库。
- 不创建业务 collection 或索引；由 `mongo_schema_indexes.rs` 负责。
- 不执行 schema migration；由 `mongo_migrations.rs` 负责。
- 不向 core 提供 Mongo query、aggregation pipeline 或 transaction API。
- 不把 MongoDB 作为领域概念或唯一未来数据库。

## 8. TODO / 待 review

- MVP 为满足 required projection/Completed 的 majority语义固定使用 replica set（单节点开发环境也以 single-node replica set运行）；业务正确性仍只依赖单文档原子操作，不依赖跨文档 transaction。
- 非 required/后台数据的默认 concern 与性能参数仍待压测；required projection、Completed与其normal read的primary/majority基线已经固定，不再是可选TODO。
- 确认 capability 探测是启动时一次完成，还是周期性更新。
- 确认 migration runner 与应用进程是否复用同一个 `MongoContext`。
- 确认配置热更新是否需要支持；MVP 建议修改连接配置后重启。
