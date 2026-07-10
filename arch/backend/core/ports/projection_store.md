# Projection Store Port

> 对应未来文件：`backend/src/ports/projection_store.rs`

## 职责

持久化可重建的 Display、Context、Search 等 read model。Projection 用于加速读取，不是业务事实来源。

## 数据结构与不变量

```rust
pub struct ProjectionKey {
    tenant_id: TenantId,
    projection_id: ProjectionId,
}

pub struct ProjectionSnapshot {
    key: ProjectionKey,
    kind: ProjectionKind,
    subject: SubjectRef,
    payload: CanonicalJson,
    source_streams: Vec<SourceCheckpoint>,
    schema_version: ProjectionSchemaVersion,
    built_at: Timestamp,
}

pub struct SearchProjectionQuery {
    tenant_id: TenantId,
    text: NormalizedSearchText,
    topic_ids: BTreeSet<TopicId>,
    permission_scope_ids: BTreeSet<PermissionScopeId>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}
```

- 每个 projection 显式 tenant 和 source target/stream/sequence checkpoint。
- checkpoint 按 source stream 分别比较；只有同 stream 更高/相等幂等 sequence 可 upsert，不能把不同 stream 的裸 sequence 直接比较。
- projection 可删除重建；业务 mutation 不能只写 projection。
- payload schema 版本化，不能直接等同 REST DTO。
- permission-sensitive projection 必须声明是否预过滤及其 policy revision。
- `upsert_if_newer` 必须先验证 capability destination 的 tenant/projection ID/kind/subject 与 snapshot 完全相等，并验证 snapshot 的 source checkpoint 包含 capability source stream/sequence；合法 source capability 不能写另一个 projection key 或替换任意 payload subject。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait ProjectionStore: Send + Sync {
    async fn get(&self, access: &AuthorizedRead, key: &ProjectionKey)
        -> Result<Option<ProjectionSnapshot>, ProjectionStoreError>;
    async fn upsert_if_newer(&self, access: &ProjectionWriteCapability,
                             snapshot: ProjectionSnapshot)
        -> Result<ProjectionWriteResult, ProjectionStoreError>;
    async fn delete_for_rebuild(&self, access: &SystemWriteCapability,
                                key: &ProjectionKey)
        -> Result<(), ProjectionStoreError>;
    async fn list_stale(&self, access: &SystemReadCapability,
                        /* tenant + kind + checkpoint */)
        -> Result<Page<ProjectionKey>, ProjectionStoreError>;
    async fn search_entities(&self,
                             access: &AuthorizedQuery<SearchProjectionQuery>)
        -> Result<Page<SearchHitProjection>, ProjectionStoreError>;
}
```

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait/snapshot/query/error | `pub` | DisplayService/projector/adapters |
| rebuild system capability | `pub(crate)` | 普通用户不能触发未授权删除 |
| raw Mongo document | adapter private | 物理布局隐藏 |
| REST response mapper | HTTP adapter private | 投影不是 API 合约 |

## 依赖允许与禁止

允许依赖 IDs、canonical payload、permission wrapper、event checkpoint。禁止依赖 Entity mutation、Mongo/BSON、React DTO；ProjectionStore 不调用 source stores。

## 读写流程与并发

operation committed 后，ProjectionWorker 从已验证 outbox 构造 source descriptor，projector 先声明 deterministic destination descriptor，专用 issuer 为这一个 source+destination pair 签发 ProjectionWriteCapability；projector 构建 snapshot 后，Store 同时验证 destination key/kind/subject 与 source checkpoint，再按 checkpoint 幂等 upsert。并发 projector 由 `upsert_if_newer` 仲裁。DisplayService 读取 projection 后仍做 permission filter，并在缺失/过期时选择受限 fallback 或返回 rebuilding 状态。

## 非目标

- 不成为事实源。
- 不执行图遍历、业务计算或权限规则求值。
- 不保证写后立即可见，除非具体用例声明 strong read。

## TODO

- MVP 同步投影还是 outbox 异步 worker。
- payload schema registry 与各 ProjectionKind 的 deterministic destination rule。
- stale threshold、fallback 与前端状态表达。
- rebuild checkpoint/lease。
- permission-aware projection 的缓存隔离。
