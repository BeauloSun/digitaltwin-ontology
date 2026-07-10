# Manju 架构 TODO

> 目的：记录外层模块边界、已敲定决策、已删除设计和待确认问题；`arch/` 中保留逐文件架构蓝图。
> 状态：讨论草案。本文档不是最终接口设计，也不代表已经定稿。

## 工作约束

- `architecture-todo.md` 作为外层架构决策和待确认问题记录。
- 当前阶段 `arch/` 只编写 Markdown 架构蓝图，不编写 Rust、TypeScript 或 Python 实现。
- 除目录索引 `arch/README.md` 外，每份 Markdown 必须唯一对应一个未来代码或契约文件，并在文档开头写出目标路径。
- 蓝图至少说明职责、数据结构、接口、对内/对外可见性、依赖方向、错误与并发、非目标和 TODO。
- 只有蓝图通过 review 后，才创建对应实现文件；实现发生变化时应同步更新蓝图。
- Rust 文件名和模块名使用 `snake_case`，例如 `storage_registry.rs`；类型名使用 `UpperCamelCase`，例如 `StorageRegistry`；函数、变量和字段使用 `snake_case`。
- 当前阶段优先讨论“模块是什么、边界在哪里、文件和函数如何命名”，实现细节可以保留 TODO。

## 用户提出的 TODO

### 顶层三端结构

应用先按三端理解：

```text
前端 / 显示端
后端 / 核心架构
数据库 / 存储端
```

后端是核心。前端负责显示和交互，数据库负责基础存储能力，二者都应通过后端定义的接口协作。

### 前端 / 显示端

- 前端是显示端和交互端，不是业务真相来源。
- 当前前端优先开发 Web App。
- 当前前端技术栈敲定为 React + TypeScript。
- Desktop App 和 Mobile App 暂不开发，只作为未来兼容方向保留。
- 前端与后端的主干连接协议敲定为 REST-first。
- 前端也可能需要一个 AI 交互界面，用于：
  - 对话
  - 查询图谱
  - 查看上下文
  - 触发受控操作
  - 展示 AI 分析结果

#### 前端连接协议决策

- App 主协议采用 REST-first + JSON。
- REST API 作为当前 Web App 的主干应用协议，并为未来 Desktop App / Mobile App 保持兼容。
- REST API 用于：
  - 常规读取
  - 常规写入
  - 实体查询
  - 图谱上下文查询
  - 展示数据获取
  - 动作触发
  - 资源元数据访问
- API 合约后续优先使用 OpenAPI / JSON Schema 描述。
- 不采用 REST-only。实时、流式和 AI 工具场景使用补充协议。

补充协议：

- SSE 优先用于：
  - AI token 流式输出
  - 长任务进度
  - 后端单向事件推送
- WebSocket 在需要双向实时通信时使用，例如：
  - 多人协作
  - 高频图谱状态同步
  - 前端与后端之间的持续交互会话
- HTTP MCP Server 作为 AI 工具入口。
- MCP 不替代 App REST API，而是通过后端核心接口访问系统能力。
- 后端内部服务协议暂不提前锁定，未来可按需要评估 gRPC、消息队列或事件总线。
- GraphQL 暂不作为第一阶段主协议，可作为未来只读聚合查询层候选。

### 数据库 / 存储端

- 数据库层需要兼容多数据库。
- MVP 第一批数据库 / 存储适配敲定为 MongoDB + MinIO。
- 不对数据库能力做强假设。
- 数据库只应被要求支持基础通用能力，例如：
  - 读取
  - 写入
  - 修改
  - 删除
  - 基础查询
- 高级能力不应成为核心架构的前置条件。
- 图谱语义和业务规则不应绑定到某一种数据库实现。
- MongoDB 和 MinIO 只是第一批 adapter，不应成为核心模块命名或接口语义。
- 核心接口应优先使用数据库无关命名，例如：
  - MetadataStore
  - StorageRegistryStore
  - GraphStore
  - TrustEventStore
  - ProjectionStore
  - ObjectStore

### 后端 / 核心架构

后端负责核心架构，应同时面向前端、数据库、图谱、AI/MCP、权限和可信能力。

#### 面向前端：显示引擎

- 后端应有显示引擎。
- 显示引擎负责解释如何将图谱展示成 GUI。
- 显示引擎应把后端图谱数据整理成前端可消费的展示结构。
- 后续需要明确：
  - 图谱视图如何表达
  - 实体详情页如何表达
  - 列表 / 表格如何表达
  - 上下文面板如何表达
  - AI 交互界面如何消费图谱上下文

#### 面向数据库：兼容层

- 后端应有数据库兼容层。
- 兼容层应支持配置：
  - 连接哪些数据库
  - 每个数据库承担哪些数据
  - 如何执行数据分配
  - 如何执行数据存储
  - 逻辑数据如何映射到物理数据库
- 上层模块不应直接依赖具体数据库的查询语法或特殊能力。

#### 面向图谱：高性能寻址

- 后端应针对图谱设计高性能、常数级寻址能力。
- 寻址的核心目标是：根据逻辑 ID 快速找到对应数据的数据库存储位置。
- 寻址应区分：
  - 逻辑 ID
  - 物理存储位置
  - 数据所属数据库
  - 数据所属集合 / 表 / 对象空间
- 后续需要设计类似 pointer / registry 的结构，例如：
  - topic id -> topic 定义位置
  - entity id -> entity 存储位置
  - resource id -> resource 存储位置
  - event stream id -> 事件存储位置
  - projection id -> 投影存储位置

#### MCP 模块

- 后端应包含基于 Python 的 MCP 模块。
- MCP 技术栈敲定为 Python。
- MCP 模块应支持 HTTP MCP 服务器。
- HTTP MCP 服务器应随应用启动。
- MCP 模块应通过后端接口访问系统能力，而不是直接访问数据库。
- MCP 模块后续应支持：
  - 查询实体
  - 查询图谱上下文
  - 查询资源
  - 面向 AI 的工具调用
  - 未来受控写操作

#### 权限检测模块

- 后端应有权限检测模块。
- 权限模块当前只在 `arch/` 中编写 Markdown 蓝图，不提前编写 Rust 实现。
- 所有涉及数据库的操作前，都必须强制执行权限检测。
- 用户应能自定义 role 和 permission。
- Role 和 Permission 不应在代码里写死成 enum，而应使用可配置定义。
- StorageRegistry 不定义权限模型；StorageRegistry 的公开服务边界未来只消费权限模块签发的授权证明。
- 权限检测应覆盖：
  - 读操作
  - 写操作
  - 修改操作
  - 删除操作
  - 图谱遍历
  - 资源访问
- 第一版可以先简单实现，但架构上必须保留强制入口。

#### 可信模块

- 后端应有可信模块。
- 所有涉及修改数据库的操作前，都必须强制记录日志。
- 可信模块应覆盖：
  - 创建数据
  - 修改数据
  - 删除数据
  - 创建关系
  - 绑定资源
  - 执行会产生副作用的操作
- 第一版可以先使用软件日志。
- 后续可以继续完善：
  - hash chain
  - 签名
  - 外部锚定
  - 审计视图
  - 更强可信机制

## Codex 补充的参考模块

> 以下内容不是当前必须加入的 TODO，只是后续架构设计时可以逐渐吸收的参考模块。

### API Gateway / 应用边界

- 负责前端面对的 HTTP/API 合约。
- 统一请求、响应和错误格式。
- 在进入核心模块前注入 actor、权限、可信、限流等上下文。

### Graph Core / 图谱核心

- 独立定义图谱概念，不绑定数据库实现。
- 管理实体引用、关系、上下文、遍历和图谱扩展。
- 避免出现硬编码业务模块，例如 `CustomerService`、`TaskService`。

### Action Engine / 动作引擎

- 将用户、系统、AI 的操作定义为受治理的 Action。
- 区分 ActionDefinition 和 ActionExecution。
- 所有有副作用的 Action 都应经过权限检测和可信记录。

### Derivation / Calculation Engine / 派生与计算引擎

- 区分直接修改事实和从事实派生新事实。
- 支持公式、规则、聚合、图查询派生、AI 推断等能力。
- 派生结果应记录输入血缘和可信事件。

### Projection / Read Model Engine / 投影与读模型

- 维护面向前端和 AI 的读取模型。
- 避免每次 UI 或 AI 请求都从原始图谱和事件中重新计算。
- 投影应可重建。

### Search / Retrieval Engine / 搜索与检索

- 提供关键词搜索、语义搜索、图谱上下文检索。
- 返回结果前应执行权限过滤。
- 同时服务前端搜索和 MCP/AI 上下文组装。

### Resource Binding / 资源绑定

- 将文件、URL、对象存储、文档、Git 对象、外部 SaaS 记录等资源绑定到实体。
- 区分资源元数据和物理对象存储位置。

### Integration / Connector Runtime / 集成与连接器运行时

- 管理外部系统和数据接入连接器。
- 将外部数据映射为 Manju 的 Topic、Entity、Resource 或事件。
- 连接器逻辑应和图谱核心语义分离。

### Event Bus / Runtime Events / 运行事件

- 区分可信审计事件和普通运行事件。
- 普通运行事件后续可用于自动化、投影更新、通知、连接器同步等。

### Observability / Operations / 可观测与运维

- 跟踪日志、指标、链路、投影延迟、连接器状态、MCP 调用、权限拒绝和可信日志健康度。

### Configuration / Edition Profile / 配置与版本形态

- 集中管理运行配置。
- 支持本地版、社区版、企业版等不同默认策略。
- 让安全策略和存储策略可配置，而不是写死在核心概念里。

## 已敲定技术决策

### 总体技术栈

- 核心后端：Rust。
- 前端：React + TypeScript。
- MCP：Python。
- 当前开发端形态：Web App。
- 暂不开发：
  - Desktop App
  - Mobile App
- 跨语言通信优先使用 HTTP/JSON，避免第一阶段引入 FFI。
- 接口契约以 OpenAPI / JSON Schema 为主，后续可生成 TypeScript client/types。

推荐职责边界：

```text
React + TypeScript Web App
  -> Rust REST API / SSE / WebSocket
  -> Rust Permission / Trust / Core Modules
  -> Rust Database Compatibility Layer
  -> Database

Python MCP Server
  -> Rust REST API
  -> Rust Permission / Trust / Core Modules
```

### 前端连接协议

- 决策：REST-first。
- 范围：当前 Web App 使用；未来 Desktop App、Mobile App 复用同一套主干应用协议。
- 接口数据格式：JSON。
- 接口描述方向：OpenAPI / JSON Schema。
- 实时补充：SSE 优先，WebSocket 按需引入。
- AI 工具入口：HTTP MCP Server。
- 暂不采用：
  - REST-only
  - GraphQL-first
  - gRPC-first

推荐调用边界：

```text
Frontend
  -> REST API / SSE / WebSocket
  -> Permission Gate
  -> Trust Gate
  -> Backend Core Modules
  -> Database Compatibility Layer
  -> Database
```

### 数据库 / 存储 MVP

- 决策：MVP 兼容 MongoDB + MinIO。
- MongoDB 负责核心结构化数据和图谱相关 metadata。
- MinIO 负责对象资源存储，按 S3-compatible object store 思路设计。
- 当前不引入：
  - PostgreSQL
  - Redis
  - 专用图数据库
  - 向量数据库
  - 全文搜索引擎
- 核心架构不得直接绑定 MongoDB / MinIO 命名。
- Rust 后端应通过数据库兼容层访问 MongoDB 和 MinIO。

MVP 中 MongoDB 可承载：

```text
topics
entities
storage_registry_entries
connection_types
connections
connection_drafts
context_scopes
context_memberships
upload_sessions
resources
resource_bindings
trust_events
trust_operations
operation_outbox
display_projections
search_documents
```

MVP 中 MinIO 可承载：

```text
文件
PDF
图片
文档原文
导入数据包
资源附件
未来导出物
```

推荐抽象与第一批实现：

```text
MetadataStore      -> MongoMetadataStore
StorageRegistryStore -> MongoStorageRegistryStore
GraphStore         -> MongoGraphStore
TrustEventStore    -> MongoTrustEventStore
ProjectionStore    -> MongoProjectionStore
ResourceStore      -> MongoResourceStore
OperationStore     -> MongoOperationStore
ObjectStore        -> S3ObjectStore（部署配置可指向 MinIO）
```

MVP 需要证明的关键路径：

```text
Rust Core
  -> Storage Compatibility Layer
  -> MongoDB Adapter
  -> MinIO Adapter
```

关键能力：

```text
创建 Entity
创建 Connection
创建 ContextScope / ContextMembership
绑定 Resource
创建 UploadSession / complete Resource / 独立绑定
写入 Trust intent + result
读取 EntityContext
生成 Display Projection
权限检查前置
可信日志前置
```

### Rust 接口约定

- 文件命名采用 Rust 社区习惯：
  - 文件 / module：`snake_case`，例如 `storage_registry.rs`
  - struct / enum / trait：`UpperCamelCase`，例如 `StorageRegistry`
  - function / method / variable / field：`snake_case`，例如 `insert_entity`
- 接口草案中优先使用 Rust 的 `Result<T, E>` 表达可能失败的操作。
- 成功但不需要返回数据时，函数返回 `Result<(), Error>`。
- 不使用 `bool` 表达 insert / update / delete 的成败，因为失败原因需要被保留。
- `Ok(())` 表示操作成功且无额外返回值。
- `Err(...)` 表示操作失败，并携带具体错误原因。
- `HashMap::contains_key` 是 Rust 标准库 `HashMap` 自带函数，可用于检查 key 是否已存在。

示例：

```rust
fn insert_entity(...) -> Result<(), StorageRegistryError>
```

含义：

```text
Ok(()) = 插入成功
Err(StorageRegistryError::EntityAlreadyExists) = entity 已存在
Err(StorageRegistryError::TopicNotFound) = topic 不存在
```

### 聚合对象与 Registry 的边界决策

当前采用“有界聚合对象 + 按生命周期拆分的 Store/Registry”，不是一个无限膨胀的 Entity 对象，也不是把每个字段拆进独立 HashMap。

```text
Topic aggregate
  = schema / property definitions / governance / lifecycle

Entity aggregate
  = identity / topic reference / lifecycle / version
  + 有界、随 Entity 同步提交的 current PropertyFacts

独立且可增长的数据
  ConnectionEdge / ConnectionDraft -> GraphStore
  Resource / ResourceBinding       -> ResourceStore
  TrustEvent / Operation           -> TrustEventStore / OperationStore
  Entity 物理位置                  -> StorageRegistryStore + process cache
  ContextMembership / Display      -> rebuildable projections
```

判定规则：同一业务不变量、同一写入生命周期、通常一起首屏读取且有明确大小上限的数据，放进同一 aggregate；可无限增长、独立分页、独立授权、独立保留/恢复或纯物理寻址的数据，只在 aggregate 中保留稳定 ID/摘要，需要时由 application service 组合读取。

这也固定了前端边界：Entity 首屏可以一次得到其当前可显示事实；Connection/Resource 是按需、分页的组合区域；StoragePointer 与 Trust 内部结构永不进入前端 DTO。后端组合读取可使用 `tokio::try_join!` 并行执行彼此独立且都已授权的读取，但写入仍按 Trust operation、CAS、recovery plan 和 outbox 收敛，不能把并发读取误当成跨 Store 原子事务。

对 Rust 而言，这个边界避免把整个图包装成一个长期共享 `Arc<RwLock<Entity>>`，减少锁竞争、clone 与写放大；同时保留 Entity/Topic 领域方法对自身不变量的集中校验。对数据库而言，Mongo document 对应有界 current-state aggregate，跨 aggregate 使用 typed ID 和唯一索引关联，而不是嵌入无界数组。

`design.md` 中的 `Topic Registry: topic_id -> TopicDescriptor` 在本蓝图中由带 `(tenant_id, topic_id)` 唯一索引的 `MetadataStore` 实现逻辑常数级 point read；未来可以在 adapter/service 后增加失效可控的只读 cache，但不再创建一个可绕过 TopicService 的第二套 mutable Topic truth。`Entity Registry: entity_id -> EntityPointer` 则对应当前 `StorageRegistryStore + StorageRegistry cache`。

恢复授权也按副作用边界拆分：一份多记录 `OperationRecoveryPlan` 使用 versioned step manifest，每个 step 有稳定 ID、唯一 target 和 canonical payload fingerprint。`TrustRecoveryGateway` 在重新验证 lease、intent 与加密 plan 后逐 step 签发 grant，并只把plan短借给typed callback；worker只能得到sealed `AuthorizedRecoveryStep<T>`，callback返回后由Gateway按值消费完整plan、phase-typed append result并统一完成domain marker/outbox。Entity body、StorageRegistry entry、Graph approval、Resource completion 的 grant 不能互换，也不存在可写任意 Store 的 whole-plan root capability或用`SystemWriteCapability`伪造result的路径。

### StorageRegistry 设计决策

- 当前 registry 正式收缩为 `StorageRegistry`。
- 文件级蓝图为 `arch/backend/core/registry/storage_registry.md`，未来目标文件为 `backend/src/registry/storage_registry.rs`。
- `StorageRegistry` 只负责实体主体数据的存储寻址。
- `StorageRegistry` 不读取实体正文。
- `StorageRegistry` 不保存 connection / adjacency。
- `StorageRegistry` 不保存 property pointer。
- `StorageRegistry` 不负责图遍历。
- `StorageRegistry` 不负责数据库读写正文。
- `StorageRegistry` 不负责权限模型和可信日志模型。
- `StorageRegistry` 是可重建的进程内 cache；Mongo entry 才是 durable addressing state。
- `StorageRegistry::new()`、cache mutation 和双索引维护均为私有函数，不实现 `Default`，避免外部绕过 service 构造或破坏索引一致性。

当前核心数据结构：

```text
StorageRegistry
  tenants: HashMap<TenantId, TenantAddressSpace>
  next_generation: u64  # process-wide non-reusing allocator

TenantAddressSpace
  topics: HashMap<TopicId, TopicAddressSpace>
  topic_by_entity: HashMap<EntityId, TopicId>
  generation_by_entity: HashMap<EntityId, CacheGeneration>

TopicAddressSpace
  entities: HashMap<EntityId, CachedRegistryEntry>

CachedRegistryEntry
  pointer: StoragePointer
  revision: Revision
  generation: CacheGeneration
  expires_at: MonotonicDeadline
```

`CacheGeneration` 是 process-local 的并发 guard，不替代 durable revision。它由进程级不复用 counter 分配；即使 entry 被 evict，也短期保留 tenant/entity generation tombstone。tombstone 回收后 key 再出现必须分配全新 generation，不能重置复用。cache miss 在 await Store 前捕获 generation，回填时必须 compare-generation，避免 relocate/remove invalidation 后的旧查询结果复活 pointer。`expires_at` 使用进程内 monotonic deadline，不持久化、不受 wall clock 回拨影响。

寻址路径：

```text
TenantId + TopicId + EntityId -> StoragePointer
TenantId + EntityId           -> TopicId + StoragePointer
```

当前 cache engine 内部函数：

```text
new
begin_load / begin_load_by_entity
cache_entry(compare-generation, expires_at)
evict_entry(expected_revision)
apply_committed_invalidation
get
get_by_entity
```

当前 `StorageRegistryAccess` crate 内服务边界：

```text
resolve
resolve_by_entity
register
relocate(expected_revision)
remove(expected_revision)
```

当前 `StorageRegistryStore` 持久化函数：

```text
get
find_by_entity
insert
recover_insert(AuthorizedRecoveryStep<StorageRegistryInsertRecovery>)
replace(expected_revision)
delete(expected_revision)
list_topic_authorized(AuthorizedQuery<RegistryTopicQuery>)
list_topic_for_maintenance(SystemReadCapability, RegistryMaintenanceQuery)
```

设计取舍：

- `EntityId -> TopicId + StoragePointer` 是 canonical Entity URL 的 O(1) 寻址路径；EntityId 在 tenant 内唯一。
- cache mutation 只操作 addressing entry，不删除实体正文，也不创建/删除 Topic metadata。
- 外部模块不直接调用 cache engine，只通过 `StorageRegistryAccess`；handler/API 不暴露 Registry。
- Topic address space 在首条 entry 加载时创建，空后可回收，因此没有 registry `insert_topic/delete_topic` 接口。
- `StorageRegistryStore` 只持久化 storage addressing data，不持久化实体正文。
- `StorageRegistryStore` 以单 entry insert/replace/delete 和 revision CAS 为正式契约，不提供整表 load/store。
- `(tenant, topic, entity)` 与 `(tenant, entity)` 都由数据库唯一索引仲裁；不能只依赖内存锁。
- `(tenant, source_operation_id, source_allocation_id)` 在 active addressing records 中也必须唯一，防止同一 durable placement decision 被复用于不同 addressing key；entry 删除后的历史绑定由 operation recovery plan/未来 allocation ledger 保留，Registry 不是永久幂等账本。
- 细粒度修改历史由可信模块记录，不由 `StorageRegistryStore` 负责。
- register/relocate/remove 必须消费 intent durable append 后签发的 `AuthorizedWrite`；用户/actor resolve/list 必须消费 `AuthorizedRead/AuthorizedQuery`，后台 maintenance list 只能消费下述 scoped system capability。
- 用户/actor list 与后台扫描严格分开：用户路径使用 `AuthorizedQuery<RegistryTopicQuery>`；prewarm/reconciliation 使用 tenant + topic scoped、短期的 `SystemReadCapability(RegistryReconciliation)` 和独立 maintenance query。后台 capability 不进入 API，也不能获得 write/repair 权限。

当前保存策略：

```text
TrustGateway RecordedIntent / AuthorizedWrite
  -> StorageRegistryStore entry-level CAS
  -> 成功后本实例递增 generation 并更新/失效 cache
  -> durable result/operation committed
  -> committed RegistryCacheInvalidationEvent 通知其他实例递增 generation + evict
```

invalidation event 只携带 event/key/kind/committed revision/source operation，不携带可直接安装的 pointer。它只能由 validated constructor 从 durable committed operation outbox envelope 映射，failed/progress/RuntimeEvent 不能构造。Register/Relocate/Remove event 都采用 evict-only 语义；重复或乱序最多增加一次 miss。若 event 延迟/丢失，`expires_at` 限制陈旧窗口；需要强一致的内部读取绕过 cache 或回源 revalidate。

cache 启动/预热和 miss：

```text
resolve cache miss
  -> capture CacheLoadGuard(generation)
  -> Store get/find_by_entity（锁外 await）
  -> generation 未变化才 cache_entry，否则丢弃并受限重试

optional prewarm
  -> Store list_topic_for_maintenance(scoped SystemReadCapability + cursor)
  -> cache entries

user-authorized list（若管理用例确有需要）
  -> Store list_topic_authorized(AuthorizedQuery + cursor)
  -> 只供权限过滤后的内部管理 service；不直接返回物理 pointer
```

StoragePlanner 幂等边界：

```text
StoragePlacementRequest
  identity = operation_id + stable allocation_id + canonical request fingerprint
  constraints = tenant + data kind + logical ID + size/residency

StoragePlacementDecision
  identity + pointer + policy_version + decision_fingerprint
```

- Planner 不持久化 decision，也不直接写 Registry/Entity body。
- 静态 planner 对相同 identity/request/policy version 确定性返回。
- 动态 planner 的 policy version 必须包含容量/健康快照版本，并在同一快照内确定性选择；不同快照的候选必须在第一条正文/registry side effect 前 CAS 写入 operation recovery plan 或未来 durable allocation record，只有 winner 可继续。
- retry/recovery 发现 durable decision 后必须复用，不能重新规划。crash 若发生在 decision durable 前且尚无 side effect，才允许重新调用 planner。
- Registry entry 保存 source operation/allocation ID 与 placement fingerprint用于幂等和对账，但不能代替 side effect 前的 recovery plan。

整表 snapshot/load/store、registry mutation log 和 compaction 不进入当前契约；如果未来引入，只能作为 cache/bootstrap 优化，不能替代 entry-level durable CAS。

### StorageRegistry 容量与内存优化 TODO

> 以下是未来数据量变大后的优化方向，不进入当前 MVP 实现。

当前粗略内存估算：

```text
10 万 entities   ≈ 35MB - 80MB
100 万 entities  ≈ 350MB - 800MB
1000 万 entities ≈ 3.5GB - 8GB
1 亿 entities    ≈ 35GB - 80GB
```

估算前提：

- 当前 cache 结构为 `TenantId -> TopicId -> EntityId -> CachedRegistryEntry`，并有 tenant 内 `EntityId -> TopicId` 二级索引和 generation guard/tombstone。
- 每个已缓存 entity 的 registry 记录粗略按 350B - 800B 估算；双索引额外开销必须用真实 benchmark 修正。
- 如果 `EntityId`、`PhysicalKey`、object path 或 composite key 很长，单条记录可能超过 1KB。
- 当前最占内存的部分大概率是重复字符串，例如：
  - `DatabaseId`
  - `PhysicalNamespace`
  - `StorageKind`
  - 长字符串形式的 `EntityId`
  - 长字符串形式的 `PhysicalKey`

未来优化 TODO：

- 使用真实企业样本数据做内存 benchmark，而不是只依赖理论估算。
- 按 `TenantId + TopicId` 做分片或懒加载；MVP 默认 cache miss 回源，不要求启动时加载全部 registry。
- 引入共享 storage location 表，减少重复字符串：

```text
StorageLocationId -> { database_id, namespace, storage_kind }
EntityId -> { storage_location_id, primary_key }
```

- 在运行时考虑使用 `u64` / `u128` handle 优化内存访问，但持久化逻辑 ID 仍优先保持字符串。
- 评估字符串 interning、`Arc<str>` 或其他共享字符串机制，减少重复分配。
- 在 cache 很大后可增加 bootstrap snapshot/compaction，但 durable mutation 仍保持 Mongo entry-level CAS；snapshot 不是第二事实源。
- 如果单机内存不适合承载完整 registry，再评估 mmap、本地嵌入式 KV、外部索引服务或按 topic/on-demand 缓存。
- 保持 tenant/topic/entity 主索引与 entity/topic 二级索引，因为它们分别支持 topic shard 和 canonical entity lookup。

未来优化后的目标量级：

```text
每 entity registry 记录 ≈ 80B - 200B
1000 万 entities       ≈ 0.8GB - 2GB
1 亿 entities          ≈ 8GB - 20GB
```

`StoragePointer` 当前字段：

```text
database_id
namespace
primary_key
storage_kind
```

字段语义：

- `database_id` 标识具体数据库或存储实例。
- `namespace` 表示集合、表、bucket/prefix 或外部 namespace。
- `primary_key` 表示文档 key、表 row key、对象 path，支持单 key 和 composite key。
- `storage_kind` 标记物理存储形态，例如 document、table row、object 或 custom。

### 标识符设计决策

- `TopicId`、`EntityId`、`DatabaseId` 目前都使用 Rust newtype 包装 `String`。
- 这里的 `Id` 表示稳定、唯一、系统内部使用的逻辑标识符，不表示必须是整数。
- `TopicId` 不等于用户可见的 topic 名称。
- 用户可见名称后续应作为 `TopicName` 存在于 `TopicMetadata` 中。
- `TopicName` 可以重命名；`TopicId` 不应因显示名称变化而变化。
- MVP 阶段不使用 `u64` 作为 `TopicId`，避免提前引入 `name -> id` 映射表、ID 分配器、导入导出冲突和迁移问题。
- 如果未来性能需要，可以在运行时增加 `TopicHandle(u64)` 作为内部优化，但不替代持久化逻辑 ID。

MVP topic id 生成建议：

```text
系统内置 topic：使用人工定义的稳定 slug，例如 topic_entity、topic_resource、topic_trust_event
用户创建 topic：生成 topic_<ulid> 或 topic_<uuid>
用户可见名称：存入 TopicMetadata，不参与 StorageRegistry 寻址
```

示例：

```text
topic_id: topic_01JZK7Y9D3K8Q6M2R5A4V9X0BT
topic_name: Project
```

### Connection / GraphIndex 设计决策

- Connection 暂不进入 `StorageRegistry`。
- 正式 `ConnectionEdge`、`ConnectionDraft` 与 `ContextScope` 通过独立 `GraphStore` 持久化；MVP adapter 是 MongoGraphStore。
- 正向/反向邻接、active endpoint key 和 cardinality slots 使用 Mongo 索引原子仲裁；不能用进程内 HashMap 的“先查后写”保证唯一性。
- `ContextMembership` 是由 committed Context Edge 重建的分页 projection，使用 generation + source stream/sequence 防止旧事件覆盖 re-add；它不是第二业务事实源。
- 运行时图 cache 或专用图数据库只作为未来可替换优化，不能改变 GraphStore contract、Connection current state 或 Trust provenance。
- Kernel / GraphService 负责组合调用：

```text
权限检查
  -> StorageRegistry 寻址
  -> IO 模块读取实体正文
  -> ConnectionIndex / GraphIndex 查询或加载关系
```

### ViewRegistry / DisplayEngine 设计 TODO

- 需要设计 `ViewRegistry`，用于记录 Topic / Entity 应该如何被展示。
- `ViewRegistry` 属于显示 / 视图模块，不属于图谱核心，也不属于 `StorageRegistry`。
- 前端不直接从 `ViewRegistry` 判断业务真相；前端应通过后端 `DisplayEngine` 获取可消费的 view model。
- 推荐调用边界：

```text
Frontend
  -> REST API
  -> DisplayEngine
  -> ViewRegistry
  -> StorageRegistry / GraphIndex / Permission
```

`ViewRegistry` 负责回答：

```text
某个 Topic 默认使用什么视图
某个 Topic 的列表字段、详情字段、预览字段是什么
某个 Topic 是否适合 table / card / graph / timeline / document / custom view
某个 Entity 是否存在少量视图 override
```

`ViewRegistry` 不负责：

```text
读取实体正文
判断权限
保存 connection / adjacency
生成投影数据
执行前端渲染
```

MVP 优先设计 Topic 级 view config：

```text
ViewRegistry
  topic_views: HashMap<TopicId, TopicViewConfig>
```

`TopicViewConfig` 后续可包含：

```text
default_view_kind
list_fields
detail_fields
preview_fields
graph_style
sort_hints
group_hints
custom_view_kind
```

Entity 级 view config 暂不作为默认结构进入 MVP：

```text
entity_view_overrides: HashMap<EntityId, EntityViewConfig>
```

- Entity 级 view config 未来只作为 sparse override，不为每个 entity 默认存一份。
- `ViewRegistry` 应与 `Projection` 区分：
  - `ViewRegistry` 表示“怎么显示”。
  - `Projection` 表示“显示用的数据快照 / read model”。
  - `DisplayEngine` 负责把数据、权限结果和 view config 组装成前端响应。
- 后续如果 `ViewRegistry` 规模变大，也应参考 `StorageRegistry` 的 load / store、snapshot + mutation log、按 topic 分片等策略。

## 已删除 / 暂缓的设计决策

> 以下内容是讨论中明确从当前 MVP 或当前 StorageRegistry 设计中移出的部分，避免后续反复引入复杂度。

### 当前已删除

- StorageRegistry 不再保留 `RegistryRecordStatus`、`Active`、`Tombstoned`。
- StorageRegistry entry 删除语义采用 revision CAS hard delete；Store 成功后再从 cache 双索引移除 Entity pointer，不提供 Topic metadata 删除。
- 删除操作的历史记录不放在 StorageRegistry 中保存，而由可信模块和日志模块负责记录。
- 不在 StorageRegistry 中定义权限 enum、role enum 或固定权限集合。
- 暂不创建权限模块的 Rust 实现；允许先在 `arch/` 中设计权限领域与端口蓝图。
- StorageRegistry 蓝图位于 `arch/backend/core/registry/storage_registry.md`，目标模块位于 `backend/src/registry/`。
- StorageRegistry 不再保留 `StorageMapping`；Topic 不定义默认物理存储落点。
- StorageRegistry 不再保留 `TopicDescriptor`；TenantId 是第一层隔离 key，TopicId 是 tenant address space 内的第二层 key。
- StorageRegistry 不再保留旧的 `EntityPointer` 或 `EntityPointers`。
- `TopicAddressSpace` cache 内部使用 `HashMap<EntityId, CachedRegistryEntry>`；entry 带 TTL/local generation，tenant address space 另保留 generation tombstone；当前 registry 只负责实体主体数据的存储寻址。
- 命名上采用更明确的 `StorageRegistry`，不再使用泛化的 `Registry` / `RegistryIndex`。
- Topic metadata 创建不经过 StorageRegistry；address space 在首条 entry cache/load 时按需建立。
- Entity entry 的 durable insert/replace/delete 由 StorageRegistryStore 单条 CAS 完成，cache engine 只做 `cache_entry/evict_entry/get`。
- 单个 entity 的访问直接返回 `StoragePointer`；不再暴露或维护整包 pointer 容器。
- StorageRegistry 不再保留 `get_topic` / `resolve_topic`；topic 不作为外部读取对象。
- StorageRegistry 不再保留 `update_topic`；普通流程不允许整体替换一个 topic 的内部 `HashMap`。
- StorageRegistryStore 不再保留 `persist_topic_registered` / `persist_topic_deleted` / `persist_entity_registered` / `persist_entity_updated` / `persist_entity_deleted` 等细粒度函数。
- StorageRegistry 不再把整张 cache 或 `StorageRegistrySnapshot` 作为 MVP 持久化单元；durable unit 是单条 `StorageRegistryEntry`。
- StorageRegistry 不再保留 `TopicNotEmpty` 错误；非空 topic 是否允许删除由外层服务确认流程决定。

### 当前暂缓

- StorageRegistry 暂不保存完整 connection / adjacency 结构。
- Connection 后续应由独立 Graph / Connection 模块管理；StorageRegistry 只负责返回实体存储位置。
- Connection 未来可以采用动态加载的 connection map、缓存结构或独立图索引，不与 StorageRegistry 共享内部 HashMap。
- StorageRegistry 暂不保存 resource index pointer、event stream pointer、connection index pointer、schema version 等扩展索引。
- cache snapshot 可在未来作为 bootstrap 优化重新引入，但不能替代 entry-level durable CAS。
- 新数据如何分配到数据库，后续交给数据库兼容层、配置或 storage planner，不由 StorageRegistry 决定。
- StorageRegistry 的 entry 删除不做外部级联删除；当前不提供 registry `delete_topic`，Topic deprecate/迁移由 TopicService 编排。
- 软删除、延迟清理、compaction、历史快照恢复等能力暂不进入 StorageRegistry MVP。

## 待确认技术问题

### 来自用户 TODO 的待确认问题

- AI 交互界面是前端内置页面，还是独立入口？
- 多数据库的数据分配规则由配置文件定义，还是由后端 storage planner 动态管理？
- GraphStore 已固定为持久化 current state + 可重建 projection；仍待基准测试决定 BFS 位于 service/adapter 的阈值，以及何时增加只读 runtime cache。
- 权限 policy 在 Service/PermissionEngine 求值，Store adapter 强制校验不可伪造 capability 与 tenant/query scope，HTTP 层只认证和解析；字段/图遍历还需逐层过滤。
- 可信写入顺序已定为认证/目标授权/command canonicalization → reservation → durable intent → 仅 owner 执行 mutable read、If-Match 与领域/治理校验 → current-state CAS → durable result（含可重放的typed domain post-commit task）→ Gateway callback收敛domain marker → exact-event capability enqueue outbox → marker/barrier任意顺序ack；所有 Existing* 分支在重新授权后直接重放/返回状态，不能先用新current state否决旧请求。只有两组pending集合都为空才Completed。具体transaction grouping、payload上限与recovery退避参数仍待实现ADR。

### 来自 Codex 补充模块的待确认问题

- MVP 不单独部署 API Gateway；Rust HTTP adapter 是 driving boundary，未来部署 gateway 不改变 core contract。
- Action Engine 是否进入第一轮正式接口设计？
- Calculation / Derivation 是否第一阶段只保留接口，不做实现设计？
- Projection 是第一阶段必须设计的可重建 read model，并由内部 operation outbox 驱动。
- Search / Retrieval、AI service 与 MCP 已分别设计，通过公开 Rust API/Projection 协作。
- Resource 与 ResourceBinding 是两个核心聚合，Mongo adapter 只负责其物理 current-state 持久化；UploadSession 是独立 staging runtime state。
- Connector Runtime 是否暂时只作为后续扩展模块？
