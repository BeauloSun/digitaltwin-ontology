# 前端显示模型

> 对应未来文件：`frontend/src/display/display_model.ts`

## 职责

- 对生成的 Display DTO 做类型收窄和安全归一化。
- 建立与 Topic 无关的可渲染 discriminated union。
- 表达字段、实体引用、分页、投影新鲜度和可展示 Action。
- 不从原始 Entity、Connection 或 Registry 自行推导业务真相。

## 数据结构 / Props

    type ViewKind =
      | "detail"
      | "table"
      | "card"
      | "graph"
      | "context"
      | "timeline"
      | "document"
      | "dashboard"
      | "custom";

    interface DisplayMeta {
      viewId: string;
      title: string;
      topicId?: string;
      entityId?: string;
      schemaVersion: string;
      projectionVersion?: string;
      stale?: boolean;
      actions: PresentedAction[];
    }

    interface DisplayField {
      propertyId: string;
      label: string;
      dataType: string;
      displayValue: string | null;
      rawValue?: unknown;
      factKind?: string;
      confidence?: number;
    }

    interface DisplayEntityRef {
      entityId: string;
      topicId: string;
      title: string;
    }

    type DisplayView =
      | DetailDisplayView
      | TableDisplayView
      | CardDisplayView
      | GraphDisplayView
      | ContextDisplayView
      | UnsupportedDisplayView;

ContextDisplayView 应区分 hub、ContextMembership 成员和强 Semantic Edge，不能因为同属 ContextScope 就生成 RELATED_TO。

## 公开接口

- DisplayView、ViewKind、DisplayMeta、DisplayField、DisplayEntityRef
- PresentedAction
- normalizeDisplayView(dto): DisplayView
- isDisplayView(value): value is DisplayView

## 内部接口

- normalizeField()
- normalizeEntityRef()
- normalizePagination()
- sanitizePresentationHint()
- toUnsupportedView()

内部归一化只处理展示兼容性，不补造被后端过滤掉的数据。

## 依赖允许 / 禁止

允许：

- api/generated/client 中的 wire DTO type
- 无副作用的 schema/type guard 工具

禁止：

- React、浏览器路由和网络调用。
- 根据 topicId 选择字段或 view。
- 权限判断或敏感字段过滤。
- StoragePointer、database_id、namespace、primary_key。
- 接收服务端下发的可执行 JavaScript。

## 主要流程

1. 接收 DisplayEngine DTO。
2. 校验 kind 和公共 metadata。
3. 归一化对应 payload。
4. 未知 kind 转为 UnsupportedDisplayView。
5. 将稳定 DisplayView 交给 DisplaySurface。

## 错误 / 状态

- 未知 ViewKind：可恢复的 unsupported 状态。
- 缺失必要字段：contract error，不猜测默认业务含义。
- stale=true：保留可读投影并显示新鲜度提示。
- rawValue 只用于后端明确允许的编辑输入，展示默认使用 displayValue。

## 非目标

- ViewRegistry。
- Projection 计算。
- Entity 聚合。
- Action 授权。
- 复杂 UI Builder。

## TODO

- 后端定稿 DisplayView union 和 PresentedAction。
- 明确 timeline、document、dashboard 的 MVP 顺序。
- custom view 只允许本地 renderer allowlist；插件签名和注册协议待定。
- 明确字段 provenance、evidence 和 resource supplement 的展示 DTO。
