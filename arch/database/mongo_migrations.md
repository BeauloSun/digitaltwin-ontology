# Mongo Migration 设计

> 对应未来文件：`backend/src/adapters/mongo_migrations.rs`
>
> 状态：架构草案，待 review。Migration 只管理 MongoDB 物理 schema/data 演进，不替代 Topic schema migration。

## 1. 职责

未来的 `mongo_migrations.rs` 负责：

- 按严格顺序执行 forward-only Mongo migration。
- 记录 migration ID、checksum、应用版本、时间和执行结果。
- 使用 lease + fencing token 防止多个实例并发迁移。
- 幂等创建 collection、validator 和 index。
- 支持按 tenant 分批、可恢复的数据 backfill。
- 在应用启动时验证数据库 schema compatibility。
- 对 schema drift、checksum 改写和未完成 migration 明确失败。

它不管理用户 Topic schema 的业务版本，也不执行 MinIO 对象内容迁移。

## 2. Global infrastructure collection

### `schema_migrations`

这是 database/deployment 级 global collection，不属于某个 Tenant：

```text
_id = migration_id
migration_id
checksum
state                       # started / applied / failed
application_version
started_at
applied_at?
duration_ms?
checkpoint?                 # 可恢复 backfill 的进度
last_error_code?            # 不保存敏感原始数据
runner_id
fencing_token
```

### `migration_lock`

```text
_id = "manju_schema_migration"
holder_id
lease_until
heartbeat_at
fencing_token
```

锁通过原子 compare-and-set 获取和续租。runner 失去 lease 或发现更高 fencing token 后必须停止写入。

## 3. Migration 模型

建议概念接口：

```text
Migration
  id() -> stable ordered id
  checksum() -> immutable checksum
  description()
  apply(context, checkpoint_writer)
  verify(context)

MigrationRunner
  acquire_lock()
  current_state()
  apply_pending(migrations)
  verify_compatibility(required_range)
```

Migration ID 建议：

```text
0001_initial_collections_and_indexes
0002_add_entity_document_schema_version
0003_backfill_resource_checksum
```

已应用 migration 的内容或 checksum 不得被修改；修正必须新增 migration。

## 4. 初始 migration 范围

`0001` 建议只做：

- 创建 MVP collection。
- 安装最低 validator。
- 创建 `mongo_schema_indexes.md` 中批准的 index。
- 初始化 schema migration metadata。
- verify 所有 index/validator 与期望一致。

不要在初始 migration 中写业务 seed。系统内置 Topic/metadata seed 应经过单独、可审计的 bootstrap/application 流程。

## 5. Tenant backfill 规则

业务 collection 都是 tenant-scoped。数据 migration 必须：

- 按明确 TenantId 分区处理，而不是使用无 tenant 条件的业务 update。
- 使用稳定排序键和 batch size。
- 每批完成后保存 tenant + last logical ID checkpoint。
- 可在中断后从 checkpoint 幂等恢复。
- 记录失败 tenant，但不得静默跳过并把 migration 标为 applied。

只有显式的数据库级 verify/discovery 可以全 collection scan；修改 tenant 数据必须保留 tenant boundary。

## 6. Expand / Migrate / Contract

不兼容字段变更使用三阶段：

```text
Expand:
  新旧应用均可工作的 optional 字段/索引

Migrate:
  分批 backfill；读路径兼容新旧 document version

Contract:
  所有数据和应用升级后，收紧 validator/删除旧字段或旧索引
```

Contract 是破坏性步骤，必须独立 migration，并在执行前验证旧应用不会继续写旧格式。

## 7. 事务、并发与幂等

- migration 正确性不依赖多文档 transaction。
- 每个 step 可重入；driver 超时后重新运行必须通过查询实际状态确认。
- collection/index 创建用 stable name 和 spec compare 保证幂等。
- backfill update filter 包含 document schema version，避免重复转换。
- lock 只能防止协作 runner，并不能替代每个 migration 的幂等性。
- 不自动 rollback 已完成的数据变换；失败后修复并前进。
- migration 执行时，应用版本必须与 migration 声明的兼容区间一致。

## 8. 可见性

- Migration trait/runner：`pub(crate)`；仅 library-private bootstrap 或受控 startup hook 使用。若未来提供 migration CLI，binary 只能调用 lib 暴露的窄 `run_migration_command`，不能直接访问 runner。
- 单个 migration implementation：模块私有。
- migration state 不作为普通业务 API 暴露；运维 health 可返回脱敏版本和状态。
- Mongo migration 类型不得进入 core。

## 9. 依赖

- `MongoContext`。
- `mongo_schema_indexes`。
- MongoDB driver。
- 应用版本/build metadata。
- tracing、metrics、clock/runner identity。

不依赖业务 service、Permission Engine、MinIO adapter 或前端。

## 10. 错误与运维行为

- checksum 不匹配：立即失败并要求人工处理。
- 无法获取 lock：另一个 runner 工作时等待/退出，不并发执行。
- lease 丢失：立即停止，不能继续提交 batch。
- verify 失败：数据库标记为 not ready，应用不能继续写不兼容格式。
- destructive contract migration：默认需要显式运维命令/批准，不在普通启动时自动执行。
- 错误日志保存 migration ID、tenant ID 和安全的 cursor，不保存业务 payload 或 secret。

## 11. 非目标

- 不提供通用 down migration 承诺。
- 不迁移 Topic schema 或重算 Entity 业务语义。
- 不自动修改未知 index。
- 不把物理 migration 写入每个 tenant 的 TrustEvent；它进入 operational audit。
- 不把应用启动变成长时间 blocking backfill worker。
- 不迁移 S3/MinIO object bytes。

## 12. TODO / 待 review

- 决定生产环境是否完全禁止应用 auto-migrate；建议独立命令，应用只 verify。
- 定义 migration compatibility range 在 build metadata 中的表达。
- 定义 runner lease 时长、heartbeat 和数据库/主机时钟策略。
- 决定 checkpoint 放在 migration record 还是独立 collection；MVP 可先放 record。
- 设计大 tenant 的限速、暂停、恢复和进度观测。
- 设计 Mongo schema migration 与 projector replay 的先后顺序。
- 为破坏性 migration 建立备份/恢复演练流程，但不把 rollback 当作默认执行路径。
