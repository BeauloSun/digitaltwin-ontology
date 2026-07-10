# 通用显示表面

> 对应未来文件：`frontend/src/display/display_surface.tsx`

## 职责

- 根据 DisplayView.kind 分派通用 renderer。
- MVP 内部渲染 detail、table、card、graph 和 context。
- 统一处理字段、实体导航、分页、空态、stale 和未知视图。
- 通过 callback 请求 Action 或延迟 supplement，不直接访问 API。

## 数据结构 / Props

    interface DisplaySurfaceProps {
      view: DisplayView;
      selectedEntityId?: string;
      onNavigate(ref: DisplayEntityRef): void;
      onRunAction(action: PresentedAction): void;
      onLoadMore?(cursor: string): void;
      onRequestSupplement?(request: SupplementRequest): void;
    }

    interface SupplementRequest {
      ownerEntityId: string;
      kind: "connections" | "resources" | "history" | "context_members";
    }

    type Renderer = (props: RendererProps) => JSX.Element;

## 公开接口

- DisplaySurface
- DisplaySurfaceProps
- createRendererRegistry(localRenderers?): RendererRegistry

RendererRegistry 按 ViewKind 注册，不按 TopicId 注册。

## 内部接口

- DetailRenderer
- TableRenderer
- CardRenderer
- GraphRenderer
- ContextRenderer
- FieldRenderer
- UnsupportedRenderer
- EmptyState、StaleBanner、PaginationControls

首版保持同文件私有；某个 renderer 复杂后再以同样规则拆分设计文档和代码。

## 依赖允许 / 禁止

允许：

- React
- display/display_model
- 无业务语义的图形、表格和可访问性基础库

禁止：

- HttpClient、生成 API client 或直接 fetch。
- import Topic-specific component。
- 前端自行展开图谱或计算 ContextScope。
- 使用 UI capability 代替后端权限。
- 执行服务端下发的 HTML、脚本或组件代码。

## 主要流程

1. 读取 view.kind。
2. 从本地 allowlist registry 选择 renderer。
3. 渲染后端已经权限过滤的内容。
4. 用户打开 connection/resource/history 时触发 supplement callback。
5. 导航触发 onNavigate；Action 触发 onRunAction。
6. 未知 renderer 显示安全降级和 view id。

## 错误 / 状态

- loading 不属于 DisplaySurface，由 WorkspacePage 管理。
- 空集合、无连接、无资源必须与 403 区分。
- renderer 异常应局部隔离。
- 大图过载时显示截断信息和继续加载入口，不能无限展开。
- stale 投影显示提示但不擅自刷新写状态。

## 非目标

- 数据获取。
- Action 执行。
- AI 流。
- ViewRegistry 编辑器。
- 业务页面模板。

## TODO

- 选择 graph renderer，并验证大图虚拟化与键盘可访问性。
- 定义 table 分页、排序、过滤的后端 cursor 合约。
- 明确 custom renderer 的编译期注册和插件治理。
- timeline、document、dashboard renderer 后续逐个拆文件。
