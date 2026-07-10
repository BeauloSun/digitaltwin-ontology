# `backend/src/config.rs`

> 对应未来文件：`backend/src/config.rs`
> 状态：架构草案。

## 职责

- 将环境变量/配置文件转换为经过验证的运行配置。
- 区分非敏感配置和 secret reference。
- 给 library-private bootstrap composition root 提供数据库、对象存储、HTTP、权限、worker 和限制参数。

## 数据结构

```rust
pub(crate) struct Config {
    pub http: HttpConfig,
    pub mongo: MongoConfig,
    pub object_store: ObjectStoreConfig,
    pub auth: AuthConfig,
    pub recovery: RecoveryConfig,
    pub limits: LimitsConfig,
    pub workers: WorkerConfig,
    pub edition: EditionConfig,
}

pub(crate) struct RecoveryConfig {
    pub key_set_ref: SecretReference,
    pub max_plaintext_bytes: usize,
    pub max_ciphertext_bytes: usize,
    pub max_steps: u16,
    pub capability_ttl: Duration,
}
```

敏感字段使用 `SecretString` 或 secret reference，`Debug` 必须脱敏。对象存储配置使用通用 `endpoint/region/bucket`，核心领域不出现 MinIO 类型。

## 公开性

- 所有配置类型 `pub(crate)`。
- 只有 `Config::load` 和 `Config::validate` 给 library-private bootstrap 使用；binary `main.rs` 不接触 Config。
- 不作为 HTTP response，也不进入 TrustEvent payload。

## 校验

- production 禁止默认密钥、匿名权限和不安全 TLS。
- limit 必须有上界：body、upload、graph depth、page size、SSE connections。
- recovery limits 必须全部非零并有部署硬上界；`max_ciphertext_bytes` 必须容纳允许的 plaintext + versioned AEAD envelope overhead，`max_steps` 不得允许无界 manifest。bootstrap 只在校验后构造 core `RecoveryPlanLimits`。
- `RecoveryConfig.key_set_ref` 只是 secret reference。library-private bootstrap 解析为短生命周期 `SecretBytes` 并立即交给 adapter opaque cipher factory；Config、Debug、TrustEvent 和 operation document 都不保存 key 明文。capability TTL 必须小于等于 recovery lease duration。
- bucket/database/collection prefix 必须符合部署命名规则。
- 单租户默认值也必须生成明确 `TenantId`。

## 依赖允许与禁止

允许依赖 serde/config loader、secret wrapper、URL/size/duration 等值类型。禁止依赖领域 service、Store、Mongo/S3 client 实例、HTTP request 或全局 mutable state；client 由 composition root 根据本配置构造。

## 非目标

- 不执行连接、migration、权限判断或 edition 业务逻辑。
- 不保存 secret 明文，不提供运行中的任意键值配置 API。

## TODO

1. 配置来源优先级和热更新范围。
2. secret manager 的第一版实现。
3. edition profile 是否属于运行配置或独立领域定义。
