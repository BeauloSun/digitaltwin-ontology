# View Registry

> 对应未来文件：`backend/src/registry/view_registry.rs`
> 状态：架构草案；MVP 可由 MetadataStore 持久化，但领域边界独立。

## 职责

- 以内存索引提供 `TenantId + TopicId -> TopicViewConfig` 快速读取。
- 管理少量系统 ViewDefinition 和 tenant Topic 级配置。
- 为 DisplayService 提供“怎么显示”，不提供“要显示的数据”。

## 数据结构

```rust
pub(crate) struct ViewRegistry {
    topic_views: HashMap<TopicKey, TopicViewConfig>,
    definitions: HashMap<ViewId, ViewDefinition>,
    revision: Revision,
}
```

- 一个 Topic 最多一个 active default config。
- View ID 与 renderer kind 不等于 Topic ID。
- registry 中不保存 Entity body、projection、connection 或 permission decision。
- config 引用必须在发布前经过 Topic schema 校验。

## 接口伪代码

```rust
impl ViewRegistry {
    fn get_topic_view(&self, key: &TopicKey) -> Option<&TopicViewConfig>;
    fn insert_topic_view(&mut self, config: TopicViewConfig,
                         expected: Revision) -> Result<Revision, ViewRegistryError>;
    fn replace_topic_view(&mut self, config: TopicViewConfig,
                          expected: Revision) -> Result<Revision, ViewRegistryError>;
}
```

## 可见性

对外读取通过 DisplayService；engine 和 mutation 均为 private。rehydrate/snapshot 只给 MetadataStore adapter 边界使用。

## 依赖与并发

- 允许依赖 Display domain、TopicKey 和 MetadataStore port。
- 禁止依赖 EntityStore、GraphStore、ProjectionStore、React 或数据库 SDK。
- 若采用内存缓存，读锁不能跨 await；更新使用 revision CAS 和 copy-on-write snapshot。
- 缓存缺失允许回源 MetadataStore，不能静默生成业务默认字段。

## 非目标

- 不生成 DisplayView。
- 不做字段级权限过滤。
- 不存每个 Entity 的完整 view config。
- 不执行前端 renderer。

## TODO

1. ViewRegistry 是独立持久化 snapshot，还是 MetadataStore 上的 cache facade。
2. 配置更新如何使 display projection 失效。
3. custom renderer allowlist 的注册来源。
