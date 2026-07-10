# Display 领域模型

> 对应未来文件：`backend/src/domain/display.rs`
> 状态：架构草案；定义后端显示语义和前端 read model，不定义 React 组件。

## 职责

- 定义 `ViewDefinition`、`TopicViewConfig`、`DisplayView` 和 projection freshness。
- 区分“怎么显示”“显示数据快照”和“业务事实”。
- 为 DisplayService、ProjectionStore 和 HTTP DTO mapper 提供数据库无关模型。

## 数据结构与不变量

```rust
pub struct TopicViewConfig {
    tenant_id: TenantId,
    topic_id: TopicId,
    revision: Revision,
    default_view_kind: ViewKind,
    list_fields: Vec<PropertyId>,
    detail_fields: Vec<PropertyId>,
    preview_fields: Vec<PropertyId>,
    sort_hints: Vec<SortHint>,
    graph_style: Option<GraphStyle>,
}

pub enum ViewKind {
    Detail, Table, Card, Graph, Context, Timeline, Document, Dashboard,
    Custom(CustomViewKind),
}

pub struct DisplayView {
    meta: DisplayMeta,
    body: DisplayBody,
    actions: Vec<PresentedAction>,
}

pub struct ProjectionFreshness {
    source_version: u64,
    built_at: Timestamp,
    state: FreshnessState,
}
```

- 所有字段引用必须存在于目标 Topic schema，或是明确的系统展示字段。
- `custom` 只携带已注册 kind 和数据，不携带可执行代码。
- `DisplayView` 已经过 permission/field filtering，不能包含 `StoragePointer`。
- projection 可以过期和重建，不是业务事实来源。
- Topic 级 config 是 MVP；Entity override 只允许稀疏差异，暂不默认创建。

## 接口伪代码

```rust
impl TopicViewConfig {
    pub(crate) fn create(command: CreateViewConfig, topic: &TopicDefinition)
        -> Result<Self, DisplayError>;
    pub(crate) fn update(&self, command: UpdateViewConfig, topic: &TopicDefinition,
                         expected: Revision) -> Result<Self, DisplayError>;
}

pub fn validate_display_view(view: &DisplayView) -> Result<(), DisplayError>;
```

## 可见性

| 内容 | 可见性 | 说明 |
|---|---|---|
| `ViewKind`、只读 config、DisplayView | `pub` | service/port/HTTP mapper 使用 |
| config mutation | `pub(crate)` | 只允许治理后的 View service/Display service 使用 |
| renderer hint sanitizer | private | 防止 adapter 注入任意前端行为 |
| Mongo projection document | 不属于本文件 | adapter 私有 |

## 依赖

允许依赖 core IDs、Topic 的只读 schema、Action presentation value。禁止依赖 React、HTTP、MongoDB、StorageRegistry、EntityStore 或具体 renderer library。

## 非目标

- 不读取 Entity/Connection/Resource。
- 不做 permission 判断。
- 不生成图布局坐标的持久事实。
- 不允许服务器下发 JavaScript。

## TODO

1. `DisplayBody` 各 variant 的完整 contract。
2. Projection stale 阈值和同步 fallback。
3. ViewDefinition 与 TopicViewConfig 是一个对象还是模板 + binding。
4. Entity sparse override 的治理与缓存键。
