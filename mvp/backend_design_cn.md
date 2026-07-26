# Manju MVP 后端设计

> 状态：工作草案（v0.7）
> 更新时间：2026-07-14
> 设计来源：[`mvp/README.md`](./README.md)

## 1. 文档目的

本文档记录当前已经确认的 Manju MVP 后端概念模型、事实与写入边界、知识与检索架构、Action、Calculation、View 及演进原则，作为后续实现与讨论的基线。

`mvp/README.md` 是产品目标和设计边界的唯一权威来源。本文档是对其中后端部分的技术解释；若两者产生冲突，以 `mvp/README.md` 为准。

当前尚未完全确定的内容集中列在“待解决问题与推进顺序”一节，不应被视为最终约束。

## 2. 核心结论

Manju 的后端核心定义为：

> 一套以 Resource 统一寻址，以 Domain 构成 Semantic Twin，以 Definition 声明校验、操作、计算和呈现规则，以 Evidence Graph 表达 Domain Connection，并由 Hybrid Retrieval 提供查询的企业语义孪生系统。

GraphRAG 是建立在该知识核心之上的派生索引和高级检索能力，而不是 Manju 的主数据模型、事实来源或唯一索引方案。

整体设计原则可以概括为：

1. **统一语义寻址**：进入语义与能力治理目录的一等对象都是 Resource；每个 Resource 恰好属于 Domain 或 Definition。Control-plane Object、Fact Identity 和运行记录可以有稳定 ID，但不因此成为 Resource。
2. **世界与规则分离**：Domain 表示 Semantic Twin 中被管理的对象或概念；Definition 表示系统如何校验、操作、计算和呈现 Domain。
3. **纵横正交**：Project Domain 管理横向业务上下文，Topic Domain 管理纵向语义，TopicTemplate Definition 管理 Property Schema。
4. **自由组合**：使用有明确语义的 Domain Connection 组合业务对象，不建立无类型的混合层级树。
5. **纯关系图**：Connection Identity 独立存储，只表达 Domain 之间的关系；Base/Derived Support 表达其事实依据，二者都不承载或更新 Property Value。
6. **定义独立**：Action、Calculation、View、TopicTemplate 和 ConnectionType 是可独立检索、授权、版本化和复用的 Definition，而不是 Entity 内嵌附属物。
7. **渐进语义**：Entity Domain 注册后立即可用；AI Summary、Generated Alias 和 Type Hint 作为 Artifact 补全，可查询业务 Connection Support 作为 Calculation 派生结果，应用 Canonical Alias、Topic、Schema 或 Base Connection Support 则必须通过 Action。
8. **状态分层**：基础事实、派生事实、不可变 System Ledger 和运行态 State/Artifact 使用不同的写入权限、生命周期和审计模型。
9. **动作修改事实**：Action 是修改基础事实和外部世界的唯一领域入口，但不承载 Calculation 结果、缓存、索引和任务状态等写入。
10. **计算生成结论**：Calculation 只能读取已授权输入并直接写入声明过的派生事实；派生事实可失效、删除和重算，不能伪装成基础事实。
11. **声明式呈现**：需要呈现的 Domain 必须能够解析出 View；View 只定义呈现与交互入口，不授予数据权限或执行权限。
12. **依赖受控**：Definition 之间只允许类型化的 Dependency、Composition 或 Reference；Dependency/Composition 必须固定精确 Version 并保持无环，非求值 Reference 才可以使用受约束的兼容版本选择；Entrypoint 激活必须具有 Domain、Tenant 或 Platform Anchor。
13. **证据优先**：基础/派生 Property 和 Connection Support 都必须可追溯；AI 结果必须保留输入、模型、版本和 Evidence。
14. **混合检索**：Resource、Property、文档、结构化数据、Resource Graph Traversal 和 GraphRAG 分别处理各自擅长的问题。

## 3. 对 README 信息层级的解释

README 当前描述：

```text
Project → Subproject → Topic → Subtopic → Entity
```

后端领域模型将其解释为两棵可以组合的递归树：

```text
Project → Project → ...
Topic   → Topic   → ...
```

- `Subproject` 不是独立类型，而是具有父 Project 的 Project。
- `Subtopic` 不是独立类型，而是具有父 Topic 的 Topic。
- Topic 不必须属于 Project，可以独立存在并被多个 Project 复用。
- Project 与 Topic 都是 Domain；Project 通过 `PROJECT_USES_TOPIC` Connection 使用 Topic，并通过 `ENTITY_IN_PROJECT` Connection 关联 Entity Domain。
- 前端通过 View Definition 和 Binding 将这些 Connection 投影成 `Project → Topic → Entity` 的默认导航层级。

因此，README 中的层级是默认产品 View，而不是必须固化成单一 `parent_id` 的存储结构。Project/Topic/Entity 是三种并列 Domain Type，Project 和 Topic 不属于 Entity 子类型。Project/Topic 层级和成员关系只允许 Base Connection Support，只能由 Action 修改；改变 View 不会改变这些领域关系。

## 4. 核心领域模型

### 4.1 Tenant

Tenant 是组织级数据、权限和资源隔离边界。

- 所有 Tenant Resource、事实和运行数据都必须归属于 Tenant；平台签名 Kernel Resource 是显式 Platform Scope 例外。
- Resource、Domain 和 Entity 的身份解析首先在 Tenant 范围内成立。
- 检索、图查询、后台补全、Action、Calculation 和 View Hydration 必须先应用 Tenant 权限边界。
- Action 校验调用、基础事实目标和外部 Effect 权限；Calculation 校验执行、输入读取和声明派生输出权限；两类 Writer 都不能跨 Tenant。
- 派生结果默认继承输入中最严格的敏感级别，不能因为被计算或显示在 View 中而自动降低权限。

### 4.2 Resource

Resource 是 Manju 中一等语义/能力治理对象的共同根。它只统一以下基础能力，不抹平不同对象的领域语义：

- Owner Scope 内稳定且不可变的 `resource_id`。
- 名称、描述、别名、生命周期和审计入口。
- 独立的 IAM/Policy、版本引用和 API 地址。
- 全文与语义检索所需的安全 Search Card。
- 被其他记录稳定引用、由 UI 或 AI 发现的能力。

每个 Resource 恰好属于一个不可变的 Resource Class：

```text
Resource
├── Domain
│   ├── Entity
│   ├── Project
│   └── Topic
└── Definition
    ├── TopicTemplate
    ├── ConnectionType
    ├── Action
    ├── Calculation
    └── View
```

`Resource` 是寻址与治理抽象，不是一个允许任意对象互连的万能业务类型。Domain 与 Definition 必须使用各自的扩展结构、关系规则和权限语义；`resource_class` 创建后不可改变。

“一等语义/能力治理对象都是 Resource”不等于“所有有 ID 的对象都是 Resource”。Tenant、User、Role、Policy 等 Control-plane Object，Connection/Support/Claim 等 Fact Identity，以及不可变 Version、Revision、Run、Result、Effect、Artifact、Binding、Evidence、文档切片和遥测采样点都可以被精确引用，但默认不是 Resource。只有当一个语义或能力概念确实需要进入统一 Catalog，获得独立权限、生命周期、检索与复用时，才应晋升为 Resource。

Resource 的 Canonical Metadata、生命周期、权限配置和当前 Revision 属于基础配置，只能通过 Action 修改。AI 或 Calculation 可以生成 Resource Summary、Alias Candidate、Type Hint 或其他 Artifact，但不能直接改变 Resource 身份或权威配置。

Domain 与 Definition 都进入统一的 Resource Semantic Index。Search Card 只用于发现；任何执行、校验、计算或渲染都必须在授权后 Hydrate 精确 Resource、Version 和 Binding，不能把索引摘要当作权威 Definition Body。

### 4.3 Domain

Domain 是 Semantic Twin 中被 Manju 正式建模和管理的对象、主体或组织概念。它回答“系统正在描述什么”，既可以对应现实中的员工、设备和事件，也可以是 Project 或 Topic 这类由组织定义、但在业务世界中具有稳定语义的对象。

Domain 不要求必须直接来自某个外部 Source，也不要求一定是物理实体；是否成为 Domain 的关键是它是否需要作为 Semantic Twin 中的稳定主体被寻址、赋值、连接、审计和查询。只有 Domain 可以成为正式 Connection 的端点。

MVP 固定三种 Domain Type：

| Domain Type | 语义 |
| --- | --- |
| `ENTITY` | 人、设备、地点、事件、停机、数据集等具体业务对象 |
| `TOPIC` | 纵向组织语义、约束 Entity 结构的分类对象 |
| `PROJECT` | 横向组合多个 Topic 和 Entity 的业务上下文 |

Domain 的创建、归档、Merge、Split、身份重定向和权威 Metadata 变化都是基础事实变化，只能由 Action 完成。AI 或 Calculation 可以提出 Domain Candidate 和 Identity Candidate，但不能直接创建 Canonical Domain、修改 Source Binding 或执行 Merge。

#### 4.3.1 Entity 与 Canonical Identity

Entity 是表示具体业务对象的 Domain。普通业务分类不要求全部预先写入固定的 `kind` 枚举，而主要通过 Topic、Property、Source Binding、别名和后台语义补全表达。

Entity 使用由 Manju 生成的内部身份。`entity_domain_id` 同时是其 `resource_id`/`domain_id`，必须稳定且不可变，不能直接使用员工号、设备序列号、数据库主键或其他外部业务键。

- 外部 Source、Project、Topic 或 Property 发生变化时，Entity Domain ID 不改变。
- 技术 ID 可以在整个平台全局唯一，但身份解析和去重不能跨越 Tenant 边界。
- Project 不能参与 Entity 唯一性判断，因为同一个 Entity 可以属于多个 Project。
- 外部标识符只能通过 Source Binding 关联到 Entity。

具体 ID 格式和生成算法属于 `BD-08` 的物理 Schema 决策；本节只固定其内部生成、稳定和不可变的语义。

#### 4.3.2 Source Binding

Source Binding 将外部记录身份映射到 Canonical Entity：

```text
(tenant_id, source_id, source_object, external_key)
                         ↓
                  entity_domain_id
```

Source Binding 不是 Connection，也不是 Resource。外部记录不一定是 Entity，它只是在来源系统中的身份载体。

一个 Entity 可以具有来自 PostgreSQL、MongoDB、文档或其他来源的多个 Source Binding。Source Binding 的唯一性、历史版本和重新绑定规则仍在 `BD-01` 中继续确认。

#### 4.3.3 Provisional Entity

当系统无法立即判断一个新来源记录是否对应已有 Entity 时，身份解析不能成为数据输入或系统使用的同步前置条件。MVP 固定以下原则：

> 重复检测是异步、低成本、非阻塞的增强能力，而不是 Entity 创建和使用的前置条件。

具体行为为：

- **不打断用户输入**：系统始终接收输入。身份不确定时，将数据保存为 Staged Record 或创建 Provisional Entity，而不是要求用户先完成去重弹窗；批量接入也不能逐条等待人工判断。
- **不打断系统使用**：Provisional Entity 立即生成机械 Domain Search Card 并进入 Resource Semantic Index，可以在当前授权范围内被搜索、查看和继续使用。查询结果必须明确暴露其 Provisional Identity Status。
- **不投入大量资源**：同步路径只使用已有 Source Binding、强标识符、规范化字段、全文/模糊检索和已有索引的 Top-K 候选；禁止对 Tenant 内 Entity 做全量两两比较，也不默认调用 AI 或为去重单独生成昂贵内容。
- **不自动执行不确定合并**：名称、相似度、Embedding 或 AI 只能产生 Identity Candidate。Provisional Entity 在确认前不能继承候选 Entity 的 Connection、权限、Property 或 Action 能力，Merge 必须由有权限的 Action 完成。

若已有 Source Binding 或确定性强 Identity Key 唯一命中，应优先复用已有 Entity 并增加 Source Binding，不创建重复 Entity。若强标识符发生冲突，系统仍应保存用户输入，但只能进入 Staging/Provisional 与 Identity Review Queue，不能静默创建相互冲突的 Canonical Entity。

快速候选发现应复用 Resource Semantic Index 和确定性索引，只返回少量有解释的候选，并提供以下决策：

```text
USE_EXISTING   → 复用已有 Entity，并建立或迁移 Source Binding
KEEP_SEPARATE  → 保持两个 Entity 独立，并记录 Distinct Decision
REVIEW_LATER   → 保留 Provisional Entity 与 Open Candidate，稍后处理
MERGE_EXISTING → 已存在两个 Entity 时，由授权 Action 执行 Merge
```

这些选项是用户界面的决策语义：Open Candidate 可以作为 Operational/Proposal 状态保存；任何权威 Source Binding 变更、Distinct Decision 或 Merge 都必须由授权 Identity Resolution Action 应用并审计。

`KEEP_SEPARATE` 表示用户确认两条记录属于不同的业务身份，而不是允许系统无理由保留已确认的重复身份。Distinct Decision 必须记录参与判断的 Entity Revision、信号、Actor 和时间，避免相同候选反复消耗资源；相关身份字段发生实质变化时可以重新打开判断。

后台 Identity Resolution 只在出现冲突信号、用户主动请求、批量 Source 首次接入或其他明确触发条件时继续扩展候选。AI 仅用于少量高价值且仍有歧义的候选，输出解释与置信度，不参与 Entity 接入关键路径。

Entity 生命周期至少需要区分 Provisional、Resolved 和待合并/重定向状态；完整的 Candidate、Merge、Split、Archive、Redirect 与 Distinct Decision 状态机将在 `BD-01` 后续讨论中确认。

#### 4.3.4 Identity Resolution 与 AI 边界

身份解析采用分层流程：

```text
已有 Source Binding
        ↓ 未命中
可信且无冲突的 Identity Rule
        ↓ 仍无法确定
标识符 / 关键词 / 向量召回少量候选
        ↓ 仍有歧义
提交 Identity Ingestion Action
        ↓
创建 Provisional Entity 并后台补全
```

名称、Summary、Embedding 或 AI 语义判断只能用于生成 Identity Candidate，不能单独触发 Entity Merge。是否允许基于强 Identity Key 自动绑定，以及 Merge 所需的确定性 Evidence，将在 `BD-01` 后续讨论中确认。

#### 4.3.5 Project

Project 是横向业务上下文，用于组合不同 Topic 下的 Entity。

Project 负责：

- 定义默认 AI 查询上下文。
- 聚合来自多个 Topic 的 Entity。
- 约束跨 Topic Connection 发现的范围。
- 通过 `ENTITY_IN_PROJECT` Connection 组成 Context；Project 局部值存为 Project-scoped Property，资源权限由 IAM/Policy 管理。
- 承载 Project 级摘要、社区和 GraphRAG 派生索引。
- 作为 Insight、Calculation、Action 和 View Resolution 的业务作用域或 Activation Anchor。

Project 可以通过 `PROJECT_PARENT_OF_PROJECT` Connection 递归包含 Project，并由确定性校验保持无环。同一个 Entity 可以通过多条 `ENTITY_IN_PROJECT` Connection 属于多个 Project，但其 Entity Domain ID 保持不变。

Project 树、`ENTITY_IN_PROJECT` Support、Project-scoped 基础 Property 和 Project 共享配置都只能由 Action 修改。Calculation 可以在授权 Project Context 内读取输入并写入声明过的 Project-scoped Derived Fact，但不能通过 Derived Connection Support 建立成员资格或授予权限。

Tenant 只是隔离边界，Project 才是默认上下文边界。因此，以 Entity 为锚点查询图时，推荐的作用域是：

```text
tenant_id + project_domain_id + entity_domain_id + optional_as_of_time
```

#### 4.3.6 Topic

Topic 是纵向语义分类 Domain，用于组织同类 Entity，并为它们选择统一的 TopicTemplate Definition。

Topic 可以：

- 独立于任何 Project 存在，或被一个或多个 Project 使用。
- 通过 `TOPIC_PARENT_OF_TOPIC` Connection 递归包含 Topic，并由确定性校验保持无环。
- 通过版本化 `TopicTemplateBinding` 绑定精确 TopicTemplate Definition Version。
- 为不同 Surface 建立 View Binding，但不把 View Spec 写入 Template Schema。
- 通过系统 Connection 约束允许的子 Topic 和 Entity Conformance。

Topic 不是简单搜索标签，也不等同于固定 `kind`。Topic 本身是 Domain；Property Schema、必填字段、类型、默认值和验证模式属于 TopicTemplate Definition。两者通过 Binding 关联，而不是通过 Connection 混为一个对象。

同一 Topic 在同一有效时间只能有一个 Active TopicTemplateBinding，但可以在不同 Revision 上迁移到新 Template Version。只有遵循同一精确 Template Version 的 Entity 才保证具有完全相同的 Property Schema；模板升级、Binding 变化和 Entity 迁移必须显式记录。

Topic 生命周期、父子结构、TopicTemplateBinding 和 Entity Conformance 都属于基础配置，只能由 Action 修改。Calculation 或 AI 可以产生 Schema/Topic 建议 Artifact，但不能直接改变 Topic Conformance 或 Active Binding。

### 4.4 Definition

Definition 是为了校验、操作、计算或呈现 Domain 而由系统或用户声明的一等 Resource。它回答“系统应如何理解和使用 Domain”，可以被独立寻址、全文/语义检索、授权、版本化、复用和审计，不是 Entity 的内嵌附属物。

MVP 固定以下 Definition Type：

| Definition Type | 作用 |
| --- | --- |
| `TOPIC_TEMPLATE` | 声明 Topic 下 Entity 的 Property Schema 与验证模式 |
| `CONNECTION_TYPE` | 声明 Domain Connection 的关系语义与端点约束 |
| `ACTION` | 声明可执行动作、输入、Effect、审批与能力边界 |
| `CALCULATION` | 声明输入、公式/模型、输出与派生物化契约 |
| `VIEW` | 声明某个 Surface 的呈现结构和交互入口 |

Definition 的稳定 `definition_id` 同时是其 `resource_id`。Definition Body、Dependency、Composition 和 Reference Manifest 必须作为一个不可变 Version Aggregate 由同一 Action 原子创建，并共同进入 Content Hash；它们不能在 Version 创建后单独追加、修改或撤回。改变任何上述内容都必须创建新 Definition Version。发布与退役使用带 `valid_from` 的追加式 Publication Event；Current Published Pointer 是按查询时点重建的投影，不能提前应用未来事件。Search Card 可以摘要其目的、输入、输出、适用范围和依赖，但原始代码、Secret、Capability Token 与未经授权的敏感内容不能进入通用索引。执行或解释时必须授权并 Hydrate 精确 Published Version。

Definition 之间可以存在类型化关系，但不能任意建立图边：

- `Dependency`：运行或编译所必需的硬依赖，必须固定目标精确 Version。
- `Composition`：父 Definition 组合可复用子 Definition，发布后仍固定精确 Version。
- `Reference`：用于说明、导航或可选发现，不自动形成执行依赖。

硬 Dependency 和 Composition 必须在发布时验证类型兼容、权限与 DAG；MVP 拒绝其形成任何自循环或跨 Definition 循环。需要迭代的 Calculation 应在单个 Calculation Version 内声明有界迭代、收敛条件和资源上限，不能用 `A → B → A` 的 Definition 依赖模拟循环。Reference 不进入执行拓扑，也不能绕过权限；即使允许导航型 Reference 构成回路，Resource Graph Traversal 也必须使用 visited set 与深度预算，不能把它解释为运行依赖。

Definition 可以先作为未绑定的 Library 被检索、组合和复用，并不要求每个 Definition 都直接绑定 Domain。但任何可直接运行或解析的 Entrypoint 必须具有一个有效 Activation Anchor：

```text
DOMAIN | TENANT | PLATFORM
```

Publication 与 Activation 是两个正交维度，不把 `ACTIVE` 混入不可变 Version Body：

```text
Version Publication: DRAFT → PUBLISHED → RETIRED
Runtime Activation:  LIBRARY | ACTIVE_ENTRYPOINT
```

`PUBLISHED_LIBRARY` 可以作为两者组合后的只读状态显示；只有 `PUBLISHED + valid Anchor + compatible + authorized` 才是可直接使用的 Active Entrypoint。

Domain 与 Definition 之间通过类型化 Binding/Applicability 关联，不使用 Connection。Binding、Publication、Definition Metadata 以及不可变 Version Aggregate 都属于基础配置，只能由 Action 创建或演进；其中 Dependency/Composition/Reference 只能随新 Version 变化。它们可以投影到 Resource Graph 供查询，但没有 Connection Support、Claim 或 Evidence 语义。

#### 4.4.1 TopicTemplate

TopicTemplate 是版本化 Definition。它声明 Entity Property Schema、允许的子 Topic/Entity 规则和确定性校验模式；一个 Definition 可以被多个 Topic Domain 复用，每个 TopicTemplateBinding 固定精确 Version。

TopicTemplate 建议支持不同强度的验证模式：

| 模式 | 含义 |
| --- | --- |
| `OPEN` | 只要求最小身份字段，允许任意扩展 Property |
| `TYPED` | 校验已定义 Property 和必填 Property，同时允许额外 Property |
| `STRICT` | 只允许模板明确声明的结构 |

模板校验必须是确定性的。AI 可以建议字段映射、Topic 选择或模板演进，但不应替代最终结构校验，也不能直接发布 Version 或修改 Binding。

TopicTemplate Version 由 Property Definition 等从属 Schema 对象组成。这些对象可以具有稳定 ID 以支持引用和迁移，但默认不是顶层 Resource；只有确实需要跨 Template 独立复用、权限、生命周期和检索时，才应晋升为独立 Definition。

#### 4.4.2 ConnectionType

ConnectionType 是版本化 Definition，用于声明一种 Domain Connection 的名称、方向性、允许端点 Domain Type、Cardinality、Scope、系统/业务类别、是否允许 Derived Support，以及 Claim/Evidence 和信任策略。

Connection Identity 引用稳定的 ConnectionType Definition；创建或验证 Support 时必须冻结实际使用的精确 Published Version，并证明该 Version 在提交 `as_of` 对目标 Tenant 具有有效 ConnectionType Activation。无 Anchor 的 Published ConnectionType 只是 Library；Platform Activation 本身不能直接授权向任意 Tenant 写 Connection，Tenant 数据需要该 Tenant 的显式 Activation。已有 Connection 的语义不能因为 Current Published Pointer 改变而静默漂移。ConnectionType 的版本兼容、迁移和物理唯一键规则仍在 `BD-04` 与 `BD-08` 中最终确认。

### 4.5 Property

Property 在 MVP 中表达 Entity Domain 自身的标量或结构化数据，并由其 TopicTemplate/Property Definition 提供 Schema Authority。Project 和 Topic 的核心字段、层级与配置使用类型化 Domain Base Configuration；若未来要开放任意 Project/Topic Property，必须先在 `BD-05` 引入明确的 Schema Authority，不能复用一个无归属 Property Key。Property 不表达 Domain 与另一个 Domain 之间的关系。

#### 4.5.1 Property Definition

TopicTemplate Definition Version 由一组版本化 Property Definition 构成。一个 Property Definition 至少需要定义：

```text
property_id
property_key
display_name
logical_type
required / nullable
cardinality
default_value
constraints
value_scope: GLOBAL or PROJECT
index_mode
searchable
sensitivity
value_origin_policy
```

`property_id` 和 `property_key` 用于稳定寻址，展示名称可以变化。Property 的逻辑类型应能够确定性映射到 SQL 类型；具体采用宽表、类型化 Value Table、JSONB 或物化投影，将在 `BD-08` 中确认。

`value_origin_policy` 决定该 Property 允许由哪条写入路径产生：

| 策略 | 含义 |
| --- | --- |
| `BASE_ONLY` | 只能由 Action 写入基础 Property Value |
| `DERIVED_ONLY` | 只能由 Calculation 写入派生 Property Value |
| `DERIVED_WITH_BASE_OVERRIDE` | 默认使用派生值，但允许 Action 写入明确的基础事实覆盖 |

同一个派生 Property 在 MVP 中默认只有一个 Active Calculation Producer；如果未来允许多个 Producer，必须先定义确定性的选择规则。

Property Definition 是 TopicTemplate Version 中具有稳定 ID 的从属 Schema 对象，但默认不是顶层 Definition Resource。为避免与 Resource Class `DEFINITION` 混淆，物理 Schema 可以将其命名为 `PropertySpec`。只有当某个 Schema 概念确实需要跨 Template 独立复用、授权、生命周期和检索时，才将它晋升为独立 Definition；如果要描述属性本身对应的现实业务概念，则另行建模为 Entity Domain。

#### 4.5.2 基础 Property、派生 Property 与 Scope

同一个 Property Definition 下的值必须区分事实来源：

```text
Base Property Value
  由用户或 Source 独立声明，或由治理规则选择后经 Action 确认
  只能由 Action 创建、修改、覆盖或撤回

Derived Property Value
  由 Calculation Version 根据有版本输入生成
  由 Calculation Engine 直接写入派生事实区
  可以失效、删除和重算
```

基础值和派生值可以通过统一 Property Query 暴露，但不能互相静默覆盖。读取层必须先按 Actor/Policy 过滤可见事实，再根据 `value_origin_policy`、有效时间、Freshness 和显式 Override 规则生成 Authorized Effective Property Projection；该 Projection 是请求/安全上下文相关的可重建只读投影，不是第二个可写事实源。

每类值都可以具有全局或 Project Scope：

```text
GLOBAL Property
  entity_domain_id + property_definition_id + value

PROJECT Property
  entity_domain_id + property_definition_id + scope_project_domain_id + value
```

- `GLOBAL` Property 描述不随 Project 改变的 Entity 数据，例如姓名、出生日期和设备序列号。
- `PROJECT` Property 描述 Entity 在特定 Project Context 中的数据，例如角色、Project 状态和本地展示名称。
- Project-scoped Property 只有在对应 Entity 与 Project 之间存在有效 `ENTITY_IN_PROJECT` Connection 时才有效。
- 资源访问权限属于 IAM/Policy，不作为普通业务 Property 存储。
- 派生值还必须记录 Calculation Version、Run、输入指纹、`as_of`、重现等级和 Freshness。

#### 4.5.3 Source Property Value 与 Resolution

Connection 不参与外部 Property 更新。外部来源字段通过独立的 Property Pipeline 形成来源声明和基础 Property：

```text
External / Staged Source Record
    ↓ Ingestion Action: Source Binding + Field Mapping + Validation
Source Property Value + Source Provenance
    ↓ Resolution Decision in the same or a later authorized Action
Base Property Revision
```

`Source Property Value` 表示某个 Source Binding 为某个 Entity Property 提供的一次有版本声明，并记录来源、观察时间和有效时间。多个来源提供不同值时，由确定性 Property Resolution Rule 选择要写入的基础值，例如权威来源优先、人工覆盖或显式的 latest-wins。

Property Resolution 属于事实治理，而不是业务 Calculation。Resolver 只能在同一 Action 中生成 Effect，或提交后续 Action Request，不能直接写事实表。自动同步必须通过预授权的系统 Action 写入，人工修改必须通过用户 Action 写入；高吞吐来源可以由一个批量 `Ingestion Action Run` 写入整批 Source/Base Property，而不是为每个字段创建独立 Run。Action 之前的 Staged Value 只是 Operational State，不是 Source Property Fact。

如果存在冲突但没有规则，系统必须标记冲突，不能让最后一次同步或 AI 静默覆盖现有值。AI 可以建议 Resolution Rule，但不能未经确认地决定高风险 Property。

#### 4.5.4 Property 与外部关联字段

外部记录中的标量字段进入 Property Pipeline；指向另一个已解析 Entity 的关联字段用于建立 Connection。

例如外部记录：

```yaml
employee_id: 1001
name: Alice
birth_date: 1990-01-01
manager_id: 1002
```

规范结果是：

```text
Alice.name = "Alice"                   Property
Alice.birth_date = 1990-01-01         Property
Alice ──REPORTS_TO──> Bob             Connection
```

基础 Property 中不再保存 `manager_entity_id`，Connection 也不会反向更新 Alice 的任何 Property。来自明确外部关联的 Base Connection Support 由 Ingestion Action 创建；由规则、模型或 AI 推断的业务关系可以由 Calculation 生成 Derived Connection Support。未解析的外部关联值仍可保留在原始 Dataset 中，等待后续 Entity Resolution。

### 4.6 Domain Connection、Definition Binding 与 Dependency

语义/能力模型中存在以下关联，必须分别建模：

| 端点 | 正式术语 | 用途 | 是否进入 Evidence Graph |
| --- | --- | --- | --- |
| Domain → Domain | `Connection` | 表达 Semantic Twin 中真实或组织定义的关系 | 是 |
| Domain/Tenant/Platform ↔ Definition Version | `Binding` / `Applicability` / `Activation` | 表达某个精确 Definition Version 对哪些 Domain 或 Scope 适用 | 否 |
| Definition Version → Definition Version | `Dependency` / `Composition` | 表达固定版本的编译、运行或组合依赖 | 否 |
| Definition Version → Definition 或 Definition Version | `Reference` | 表达固定版本或兼容选择的非求值导航关系 | 否 |

`Connection` 只允许连接 Domain。Binding、Dependency 和 Reference 可以在 Resource Graph 查询投影中表现为边，但它们不是 Connection，不具有 Base/Derived Support、Claim 或 Evidence，也不能写入 `connections` 表。

#### 4.6.1 Domain Connection

后端不使用一个无类型的通用 `parent_id` 连接全部对象，而使用具有明确语义的 ConnectionType Definition：

```text
PROJECT_PARENT_OF_PROJECT
TOPIC_PARENT_OF_TOPIC
PROJECT_USES_TOPIC
ENTITY_IN_PROJECT
ENTITY_CONFORMS_TO_TOPIC
```

上述每一项都是 ConnectionType Definition，它们的实例都是 Connection。`Connection` 是本文档对 Domain Evidence Graph 中事实边的唯一正式术语。

Connection 是独立存储、具有稳定 ID 的从属关系地址/图记录，但不是具有独立 IAM、检索、复用和生命周期的 Resource。Connection Identity 只记录关系本身：

```text
connection_id
source_domain_id
target_domain_id
connection_type_definition_id
scope_project_domain_id
```

Connection Identity 由专用的 Connection Registry Writer 按规范化 Domain 端点、稳定 ConnectionType Definition 和 Scope 组成的唯一 `connection_key` 幂等创建。它是持久、无事实类别的地址登记项：自身不说明关系成立，也不属于 Base 或 Derived；只有 Support 才能使它进入某个授权查询投影。Base Fact Committer 与 Derived Generation Committer 都只能通过这一受限 Registry 接口取得同一个 `connection_id`，不能各自直接写 `connections`。Support 还必须固定创建或验证时实际使用的精确 ConnectionType Version，避免 Definition Current Pointer 变化后旧事实被静默重新解释。

关系为什么存在以及当前是否有效，由一个或多个 Connection Support 表达：

```text
connection_support_id
connection_id
fact_class: BASE or DERIVED
lifecycle_status
valid_from / valid_to
origin_action_effect_id XOR calculation_result_item_id
authorization_scope / sensitivity
```

Support 不是新的图边，而是 Connection 的事实支持与 Provenance。当前图查询必须先按 Actor、Policy Revision、Project、时间和 Fact Policy 过滤 Support，再生成 Authorized Connection Projection；没有可见有效 Support 的 Connection Identity 不作为当前关系返回。

Connection 不包含通用 `value` 或业务 `properties`，也不负责写入、覆盖或同步任何 Domain Property。Connection Support 通过独立的 Claim/Evidence 结构保存声明与证据。

基础 Connection Support 由 Action 写入；派生 Connection Support 由 Calculation 写入。两者支持同一个 Connection Identity，并使用相同的纯关系约束，但具有不同的写入域和 Provenance。系统结构 Connection 只允许基础 Support，业务语义 Connection 才能根据冻结的 ConnectionType Version Policy 允许派生 Support。

Domain 记录中不保存 `connection_ids` 数组。Entity、Project 或 Topic 页面中的 Connection 模块是对 Authorized Connection Projection 的邻接查询，由 Connection Identity 通过 `source_domain_id` 和 `target_domain_id` 引用 Domain。不同 ConnectionType Definition 可以施加不同的唯一性、无环、权限和验证约束。

#### 4.6.2 Definition Binding 与 Activation

Binding 表达 Definition 对 Domain 或 Scope 的适用关系，并且必须使用类型化的权威结构：

| Definition | 类型化 Binding / Activation 来源 |
| --- | --- |
| TopicTemplate | `TopicTemplateBinding`：Topic Domain → 精确 TopicTemplate Version |
| ConnectionType | Tenant/Platform Activation 与端点约束 |
| Action | `ActionApplicabilityBinding`：Domain/Tenant/Platform Anchor + Applicability Contract |
| Calculation | Output/Execution 配置中的 `CalculationActivationBinding` 部分：Domain/Tenant/Platform Anchor |
| View | `ViewBinding`：Domain/Topic/Project/Tenant Context + Surface；Platform Anchor 由签名 Fallback/Release 提供 |

Binding 必须固定精确 Published Version，或显式声明“跟随当前兼容 Published Version”的选择策略；后者在每次使用时仍要冻结实际 Version、Binding Revision 和随解析结果变化的 Version Resolution Token/Epoch。Binding 是 Action 修改的版本化 Base Configuration，只表达适用性，不授予 `resource:read`、`action:invoke`、`calculation:execute`、`view:use` 或目标事实权限。

系统可以从这些类型化权威表生成统一只读 `Definition Activation Projection`，但不能再提供一张可任意写入的通用 Binding 表作为第二事实源。Published Definition 没有 Activation Anchor 时仍可作为 Library 被授权检索和组合；任何可直接校验、执行、物化或解析的 Entrypoint 必须锚定 `DOMAIN | TENANT | PLATFORM`。

`CalculationOutputBinding` 可以在同一物理 Aggregate 中同时携带 Activation Anchor 与输出契约，但概念上必须拆开解释：Anchor 部分产生 Domain/Tenant/Platform ↔ 精确 Calculation Definition Version 的 Activation；输出目标如果是 ConnectionType 等 Definition，则属于精确 Version Dependency 或受约束 Reference，不能投影成 Definition↔Definition Binding。PropertySpec 和 Artifact Contract 等非 Resource 目标只是类型化从属引用。

#### 4.6.3 Definition Dependency、Composition 与 Reference

Dependency 和 Composition 必须从一个不可变 Definition Version 指向另一个精确不可变 Version，并在发布和激活时执行允许类型矩阵、Scope、权限、兼容性及 DAG 校验。自循环和跨 Definition 循环直接拒绝；Calculation 的 Input Selector、Producer Ownership 与 Active Output Binding 所形成的隐式依赖也必须纳入 DAG 校验。

Reference 只用于说明、发现和可选入口，例如 View 引用一个 Action 或 Calculation；它不自动加入执行拓扑，也不授予调用权限。MVP 不允许 Action 通过 Definition Dependency 任意递归编排其他 Action，未来如需编排应引入独立 Workflow 语义。

产品体验可以允许用户自由组织和拖拽对象，但真实领域 Connection 必须保留明确语义。

自由导航和模块化布局由 View Definition、Binding 和 Ephemeral View Spec 表达。展示层级不能改变 Schema 继承、权限或生命周期语义，也不能反向创建领域 Connection。

```mermaid
flowchart LR
    T["Topic Domain 树"] -->|"TopicTemplateBinding"| TT["TopicTemplate Definition<br/>纵向 Schema"]
    E["Entity Domain<br/>唯一业务身份"] -->|"ENTITY_CONFORMS_TO_TOPIC Connection"| T
    E -->|"ENTITY_IN_PROJECT Connection"| P["Project 树<br/>横向：上下文与跨 Topic Connection"]
    P -->|"PROJECT_USES_TOPIC"| T
    E --> G["Evidence Graph<br/>Connection、事实、推断与证据"]
    D["Action / Calculation / View Definition"] -->|"Binding / Applicability"| E
```

### 4.7 Entity 全局 Property 与 Project-scoped Property

为保证 Entity 唯一，同时保持 Connection 的纯关系语义，必须区分 Entity 全局 Property 和 Project-scoped Property。

全局 Entity Property 示例：

```text
name
birth_date
serial_number
```

Project-scoped Property 示例：

```text
role_in_project
project_status
responsibility
local_alias
```

例如，同一个员工在 Project A 中可以是 Engineer，在 Project B 中可以是 Reviewer。`ENTITY_IN_PROJECT` Connection 只记录员工与 Project 的关系，角色差异记录为带 Project Scope 的基础或派生 Property，而不是复制员工 Entity 或写入 Connection。

```yaml
entity: Alice
property: role_in_project
scope_project: Project A
value: Engineer
```

`ENTITY_IN_PROJECT` 使用系统级 ConnectionType Definition。它必须满足确定性约束，并且只有具有可见有效 Base Support 的 Authorized Connection Projection 才能使对应 Project-scoped Property 生效。AI 生成的 Claim 或 Derived Support 不能直接授予访问权限。

### 4.8 事实分类与写入域

Manju 将持久化状态分为四个事实/生命周期类别；Connection Identity 另由无事实类别的持久 Registry 管理，不构成第五种事实：

| 写入域 | 唯一写入者 | 典型内容 |
| --- | --- | --- |
| Base Fact / Configuration | Action Engine 经 Base Fact Committer | Resource Metadata、Domain、基础 Property、Base Connection Support、Definition Version/Publication、Binding、Dependency/Composition/Reference、权限策略 |
| Derived Fact | Calculation Engine 经 Derived Generation Committer | 派生 Property、Derived Connection Support、指标、预测、Assessment、Result |
| Immutable System Ledger | Ledger Appender | Action/Calculation Run、Approval Decision/Event、Effect/Event、Audit、外部 Receipt |
| Operational State / Artifact | 对应系统服务 | Outbox、Job、Lease、缓存、Resource Search Card、Embedding、Resource Graph/GraphRAG Projection、Preference、Ephemeral View Spec |

核心边界是：

```text
Action       → Base Fact Committer
Calculation  → Derived Generation Committer
Support Committer → Connection Registry Writer（仅幂等取得 Identity）
System       → Immutable Ledger Appender / Operational Writer
```

基础事实来自用户或 Source 的独立声明，或由治理规则选择后经预授权 Action 作出的治理决定，并作为后续判断输入。改变业务语义、校验、权限、执行能力、计算定义或共享呈现规则的配置也属于基础事实。任何根据其他事实通过公式、模型、AI 或业务推导规则产生的新结论都属于 Derived Fact，不能以“系统规则”为由绕过 Calculation。

派生事实是某个不可变 Calculation Version 根据有版本输入产生的结论。它不能独立于输入和 Calculation Lineage 被人工原地修改；删除当前物化值后，应能通过保留的输入、版本和执行依赖重新计算。AI 结果可能只能重新推导而不能逐字重现，因此其历史 Run 和关键 Result 仍需按审计策略保留。

System Ledger 不可通过重算恢复，必须满足追加、完整性、保留和访问审计要求；即使 Action 被拒绝、失败、没有 Effect、只读或只包含外部 Effect，也要写入 Ledger。Run、Approval、Effect、Dispatch、Receipt 的身份、输入、决定和事件采用追加记录；其 `current_status`、重试时间等只存在于可重建 Status Projection/Operational State，不能反向改写 Ledger。可重建索引、Embedding 和缓存可以删除重建；Outbox、Job、Lease、Preference 等 Operational State 使用各自生命周期。上述状态都不需要通过 Action，也不能成为基础事实的反向来源。

四类状态应通过独立数据库角色、表或强制约束隔离，不能只依赖代码约定。跨 Base/Derived Fact Domain 的原子提交只允许两个窄接口：Base Fact Committer 原子追加 Base Revision、Effect Outcome Event 和 Fact Outbox；Derived Generation Committer 原子追加 Generation、Result/Materialization、Current Pointer 切换和 Fact Outbox。外部副作用另有第三个受限 `External Dispatch Committer`，只原子追加不可变 Dispatch Intent 与 Durable Delivery Outbox，绝不写 Base/Derived Fact。三者都可实现为受审计的 `SECURITY DEFINER` 数据库过程或等价事务服务，只接受已校验的类型化命令，不能提供通用跨表写权限。普通 Base、Derived、Ledger、Operational 角色仍不能互相写表。Outbox 只是可靠投递记录，不替代不可变 Audit Ledger。将某个派生结果确认并晋升为正式基础事实时，必须执行显式 Action 并保留原 Calculation Lineage；不允许通过更新标记把派生值静默伪装成基础值。

Resource 身份与 Metadata、Domain 状态、Definition Version Aggregate、Publication、Activation/Applicability Binding、Tenant Membership（IAM Control-plane）、Role 和 Policy Binding 都属于 Base Configuration，必须通过授权 Action 创建或演进。Project/Topic 成员语义只由具体 Domain Connection Support 表达，不使用通用 Membership。Dependency/Composition/Reference 是不可变 Version Aggregate 的组成部分，不能在原 Version 上单独修改；它们变化时由 Action 创建新 Version。外部 IdP 可以保持身份权威，但映射到 Manju 的授权绑定仍进入 Action 边界。AI/Calculation 可以生成 Definition 或 Binding Proposal，却不能直接持久化或激活它们。

### 4.9 Action

Action 表达“执行一个受控动作”的意图和过程，重点是执行而不是得出结论。一个 Action 可以只读取设备、抓取数据或返回执行 Artifact；但只要它修改 Manju 基础事实或对外部世界产生副作用，就必须通过 Action。它不是所有数据库写入的总线，也不承载 Calculation 物化、索引更新、缓存和任务状态。

Action 是独立的 Definition Resource，不是 Entity 的附属内容。稳定 Action Definition、不可变 Version、一次 Action Run、Effect、Approval 和 Artifact 使用不同层级：

```text
Action Definition Resource
        ↓ immutable version
Action Version
        ↓ invocation + authorization + optional approval
Action Run
        ↓
Typed Effects / External Effects / Audit
```

Action 至少覆盖以下场景：

- 创建、修改、归档或合并 Entity。
- 创建、修改或归档 Resource/Domain，并更新 Resource Metadata。
- 写入、覆盖或撤回基础 Property Value。
- 创建、更新或撤回 Base Connection Support。
- 创建、发布或退役 TopicTemplate、ConnectionType、Action、Calculation、View Definition Version。
- 激活、更新或撤回 Definition Binding/Applicability/Publication；Dependency、Composition 或 Reference 变化则创建新的 Definition Version Aggregate。
- 以只读方式访问设备、触发数据采集、调用集成脚本并返回受审计的执行结果。
- 控制设备、推进组织工作流或调用具有外部副作用的服务。
- 将派生事实显式晋升为基础事实。

Action Version 可以引用受控代码 Artifact，但代码不能获得数据库、通用网络或原始设备写权限。执行必须分成两个阶段：

```text
Planner / Script Sandbox
        ↓ read-only proxies + declared inputs
Typed Effects
        ↓ current-policy authorization + schema + target-revision validation
Base Fact Transaction or Durable External Effect Dispatch
```

脚本可以通过受限只读代理抓取数据并返回 Result Artifact；任何可能改变外部系统或设备的调用都必须由 External Effect Executor 或受控 Custom Executor 执行。与具体 `action_effect_id` 绑定、预授权且可审计的短期 Capability Token 只能交给这些 Executor，永远不能交给 Script Sandbox。普通 Structured Query 不需要包装成 Action，只有需要脚本、设备能力或受控连接器执行的读取才适合建模为只读 Action。

只读输出默认记录为 `action_run_result` 或受保留策略控制的 Artifact，不自动成为 Base Fact。若需要把采集结果持久化为 Source Property、Base Property 或 Observation，必须由同一 Run 或后续 Ingestion Action 提交相应 Typed Effect。

基础 Effect 示例：

```text
CREATE_ENTITY
CREATE_RESOURCE
UPDATE_RESOURCE_METADATA
ARCHIVE_RESOURCE
SET_BASE_PROPERTY
RETRACT_BASE_PROPERTY
CREATE_BASE_CONNECTION_SUPPORT
RETRACT_BASE_CONNECTION_SUPPORT
CREATE_DEFINITION_VERSION
PUBLISH_DEFINITION_VERSION
RETIRE_DEFINITION_VERSION
ACTIVATE_DEFINITION_BINDING
RETRACT_DEFINITION_BINDING
PROMOTE_DERIVED_FACT
BATCH_INGEST
```

外部 Effect 必须与数据库事务区分。设备控制、第三方 API 等不可回滚副作用需要幂等键、超时、重试、审批、执行回执和必要的补偿或 Reconciliation 过程；不能假设数据库回滚可以撤销外部世界。

Action 授权至少包含两层：

1. Actor 是否可以调用该 Action Version。
2. 本次每个 Effect 是否允许作用于目标 Tenant、Resource、Project、Entity、Property 或 ConnectionType Definition。

隐藏按钮不是授权。Action Run 必须保存 Actor、Action Version、输入、审批、授权快照、幂等键、Before/After Revision、Effect 结果和外部回执。审批等待或脚本规划结束后，在提交 Base Effect 或派发 External Effect 前必须根据当前 Policy Revision 重新授权，并对目标 Revision 执行乐观并发检查；Action 不能通过修改自己的 Definition、Approval Policy 或 Capability Manifest 为当前 Run 扩权。

ActionApplicabilityBinding 是“某个 Action 在什么 Domain/Tenant/Platform Context 下适用”的权威 Base Configuration。自然语言搜索只产生候选：系统先解析 Execution Context 与可能的 Activation Anchor（Domain Linking 可选，并始终考虑 Tenant/Platform），再遍历有效 Binding、解析精确 Published Version，执行 Resource/Invoke/Effect Target 预过滤，在已授权 Version Fragment 内排序并 Hydrate 精确 Action Version。真正执行前仍要按当前 Policy Revision、Binding Revision、Version Resolution Epoch 和目标状态重新授权；兼容 Current Version 改变后，旧 Request/Approval 不得继续执行。Binding 不授予权限，能检索或阅读 Action 也不等于能调用它。

Published Action 没有 Activation Anchor 时是 Library，不能直接调用；可调用 Entrypoint 必须具有 Domain、Tenant 或 Platform Anchor。首批平台签名 Kernel Definition/Version 是唯一 Bootstrap 例外：Kernel Definition 是随系统安装的 Platform-scoped Resource，其不可变 Version 是从属版本记录；二者都标记 `SYSTEM_BOOTSTRAP`，不可由 Tenant 修改或自我扩权。Tenant、Root Principal 和后续 Resource/Definition 均由 Kernel Action 创建；其后所有 Action Definition、脚本 Artifact 和权限策略变化都回到普通 Action 边界。

Action 是逻辑写入边界，不要求每个字段对应一个重量级 Run。数据接入可以使用预授权的 `BATCH_INGEST` Effect，以 Manifest、Source Offset/Item Key、Hash、行数和错误数进行批次级审计；每条基础事实引用具体 Batch Effect 和轻量 Item Offset，而不是为每行创建 Action Run。

Base Revision、不可变 Action Effect Outcome Event 和对应 Outbox Event 必须由 Base Fact Committer 在同一数据库事务内追加，任一失败时不得出现没有成功 Effect 的基础事实。`current_status` 仅由这些事件投影，不在 Ledger 行上原地更新。外部 Effect 不参与基础事实事务；其不可变 Dispatch Intent 与 Outbox 原子提交后，由 External Effect Executor、Receipt 和 Reconciliation Event 推进，重试与当前状态保存在 Operational Projection。Receipt 只能证明命令被接收或执行到某一步；设备实际最终状态必须通过后续读取或 Observation，并经 Ingestion Action 写回 Manju。

### 4.10 Calculation

Calculation 表达“根据已有数据得出可追溯结论”的声明式、版本化过程。它可以使用精确公式、数学模型或 AI，但不能修改基础事实、权限、系统结构或外部世界。

Calculation 是独立的 Definition Resource，不是 Entity 的附属内容。其运行模型为：

```text
Calculation Definition Resource
        ↓ immutable version
Calculation Version
  input schema / selectors
  expression AST or DAG
  output schema
  execution mode
  materialization policy
        ↓
Calculation Run + actual input versions
        ↓
one immutable Generation
        ↓
one or more immutable Result Items
        ↓
Derived Fact Materializations + Current Generation Pointer
```

执行模式至少包括：

| 模式 | 含义 |
| --- | --- |
| `FORMULA` | 类型化精确公式 |
| `MODEL` | 受控统计、优化或机器学习模型 |
| `AI` | 使用模型和 Evidence 进行模糊分析 |
| `HYBRID` | 组合确定性计算与 AI 分析 |

Excel 风格和 LaTeX 风格属于编辑与展示方式，发布时必须编译成类型化、可校验、无外部副作用的 AST/DAG。运行时不直接执行任意公式文本、SQL、Shell 或代码；扩展函数来自受版本控制的允许函数注册表，并校验类型、单位、币种、空值、时间窗口和循环依赖。

Calculation Engine 可以直接写入以下声明过的派生结果，不需要再调用 Action：

- `Derived Property`：利润率、利用率、预测值、风险评分。
- `Derived Connection Support`：规则、模型或 AI 对业务语义关系提供的派生支持。
- `Result Artifact / Dataset`：表格、时间序列、概率分布、解释文本和大型结果；只能写入预先声明的 Dataset Entity 或无 Canonical Entity 身份的 Result Dataset Artifact。

派生物化的创建、失效、删除、回收和重算由 Calculation/Retention 子系统管理，不需要 Action；但它们不能被用户当作普通 Property 原地编辑。需要纠正结果时，应修改基础输入或通过 Action 发布新的 Calculation Version；需要人工认定时则使用晋升 Action。

Calculation 在领域意义上无副作用：写入自己的派生事实是受控物化，不是对基础事实的修改。它不能创建 Canonical Entity、修改 Source/Manual Property、建立权限或层级所依赖的系统 Connection，也不能调用 Action、设备或任意外部写接口。需要把 Result 变成独立业务 Entity 时，先保留 Result，再由 Action 显式创建或晋升。

派生关系仍遵守 Connection 的纯关系原则。分数、置信度、模型解释和输入 Evidence 保存在不可变 Calculation Result Item 或 Connection Claim；Derived Connection Support 只保存生命周期、有效时间和 Result/Claim 引用，Connection Identity 只保存端点、类型和 Scope。每个 Derived Connection Support 必须引用一个 Calculation Result Item 及其 `inferred` Claim。普通 Calculation 只能支持允许的业务语义 Connection，不能支持 `ENTITY_IN_PROJECT`、Topic Conformance、层级、权限或其他系统结构 Connection。

每个 Calculation Run 必须记录本次实际读取的 Resource、Property、Connection、Dataset、Result、版本、成员集合、时间范围、`as_of`、Retrieval/Evidence Bundle、Graph/Index Snapshot 和规范化输入 Hash。Execution Manifest 还必须固定实际函数注册表、Runtime、模型、Prompt、Tool 和 Retrieval Planner 版本。Definition Dependency 描述固定精确 Version 的静态依赖，Run Input 描述一次执行的实际依赖。

一次成功 Run 只产生一个完整 Generation，其中可以包含多个带 Output Scope 的不可变 Result Item 和多个 Property/Connection/Artifact 物化。每个可物化输出通过稳定的 `Calculation Output Binding` 寻址；Binding 明确选择“固定精确 Version”或“跟随当前兼容 Published Version”。系统为每个 Binding 维护只读的单调 `Version Resolution Epoch`：Binding Revision 或兼容选择解析出的 Current Published Version 发生变化时，Epoch 必须递增。Run 永久冻结本次实际 Binding Revision、Version Resolution Epoch、Calculation Version 和单调 Publish Sequence。Current Pointer 使用 `output_binding_id + output_scope` 寻址，但同时保存其 Epoch 与实际 Version。

Generation、Result Item、Materialization、全部目标 Current Pointer 和对应 Derived Fact Outbox Event 必须作为一个完整 Generation 在发布事务中原子提交，不能按单个 Output 部分发布。Derived Generation Committer 只允许 `CURRENT` Run 更新 Pointer，并通过预期旧 Pointer、Binding Revision、Version Resolution Epoch、允许的实际 Version、依赖 Eligibility 和单调 Publish Sequence 执行 Compare-And-Swap；较早调度但较晚完成的 Run 不能覆盖新结果。CAS 成功时全部目标 Pointer 一起切换；CAS 失败时可以原子保留该 Generation 为非 Current 并追加 `SUPERSEDED` Run Event，但不得改变任何 Pointer。历史 `as_of`/固定 Snapshot Run 默认只保存 Generation，不切换 Current。Current Pointer 是“当前版本”的唯一来源，Materialization State 是 Freshness/Rebuildability 的唯一来源；不可变 Run、Generation、Result Item 和领域物化行不重复保存可变状态。

输入变化后的刷新流程为：

```text
Relevant Dependency Changed Under Materialization Policy
        ↓
mark affected materialization STALE
        ↓
enqueue asynchronous recalculation
        ↓
write one new immutable Generation
        ↓
atomically switch Current Materialization
```

禁止在基础事实事务中同步级联重算整个依赖图。`CURRENT` 或动态 Selector 会因新输入、成员集合变化而失效；固定 Snapshot 或历史 `as_of` 结果不会因后来新增数据失效，只有其绑定输入被修正、撤回、权限改变或执行依赖丢失时才失效。Calculation 依赖默认必须形成 DAG；循环仅能作为显式声明了迭代、收敛条件和资源上限的模型存在。重算失败时可以保留旧结果，但查询必须返回 `STALE` 或 `FAILED`，不能把旧值伪装成最新结果。

Calculation 的重现等级至少包括：

| 等级 | 含义 |
| --- | --- |
| `EXACT` | 相同输入和版本得到相同结果 |
| `TOLERANCE` | 在声明的数值误差范围内可重现 |
| `STOCHASTIC` | 可以重新推导，但不保证得到相同结论 |

Calculation Version 声明预期等级，Run 根据实际 Runtime、模型和函数版本记录有效等级；有效等级只能保持或降级，不能比 Definition 声明得更强。

重现等级与可重建状态是两个不同维度。Materialization 还必须标记 `REBUILDABLE | DEPENDENCY_MISSING | NON_REBUILDABLE`；`STOCHASTIC` 仍可重新执行，而模型、输入或 Runtime 已丢失时才属于依赖缺失或不可重建。

AI Run 必须额外保存模型版本、Prompt/Tool 版本、参数、实际 Retrieval/Evidence Bundle、置信度、Token 和成本。重算产生新 Generation，不原地改写历史 Run 或 Result Item。若所需模型或输入快照已经无法取得，相关结果必须按不可重建 Artifact 的保留策略处理，且不能继续声称可以安全删除后恢复。

AI Calculation 使用 Retrieval 或 GraphRAG 时必须固定已提交的 Snapshot ID 和实际命中集合。依赖检查禁止 Calculation 直接或间接读取本次输出的 Current Generation，除非它是显式迭代模型；新派生事实提交后，检索和 GraphRAG 只能通过异步 Outbox/CDC 更新，不能在同一 Run 中形成自反馈环。

CalculationOutputBinding/Execution Binding 是 Calculation 的类型化 Activation 来源。Published Calculation 可以作为无 Anchor 的公式/模型 Library 被引用；只有具有 Domain、Tenant 或 Platform Anchor，且声明了合法输入与输出 Binding 的 Entrypoint 才能执行或物化。Calculation 的显式 Dependency、Input Selector、Producer Ownership 与 Output Binding 必须共同形成无环的有效 Producer Graph。

Calculation 权限与 Action 权限分离。执行者必须具有 `resource:read`、`calculation:execute`、所有输入的读取权限以及声明输出的 `derived:write` 权限；查看结果、检查公式/模型和执行 Calculation 应分别使用类似 `calculation:result:read`、`calculation:inspect`、`calculation:execute` 的权限。结果默认继承所有输入中最严格的可见性和敏感级别，只有显式 Declassification Policy 才能降低。Calculation Service Principal 不能永久继承创建者曾经拥有的权限。

### 4.11 View

View 是版本化、声明式的 Presentation Definition，用于说明 Domain 及其上下文如何被前端显示和交互。所有需要呈现的 Domain 都必须能够解析出 View，但不要求每个 Domain 内嵌一份 UI JSON。

View 是独立的 Definition Resource。一个 View Definition 对应一个 Surface，其 Version 共享同一稳定身份：

```text
View Definition Resource
        ↓ immutable version
View Version
        ↓ selected by
View Binding + Resolution Context
        ↓ policy-filtered data
Resolved View Model
```

View Version 可以引用：

- Property Definition 和允许的展示格式。
- ConnectionType Definition 和邻接查询区域。
- 精确 Calculation Version + `output_key` + Result Selector，或明确的兼容版本范围和重新计算入口。
- 精确 Action Version，或明确的兼容版本范围及其参数表单入口。
- 系统允许的 Card、Table、Chart、Graph、Form 等组件。

View 不允许包含任意 React、JavaScript、HTML、SQL 或可执行代码。TopicTemplate Definition 定义“数据必须是什么结构”，View Definition 定义“这些数据如何呈现”，两者不能合并。

不可变 View Version 不能静态绑定“当前某次 Calculation Result”，否则运行态变化会污染规范 Spec。普通组件绑定 Calculation 输出契约，由 Hydrator 根据 Entity、Project、`data_as_of`、Freshness 和 Result Selector 选择实际 Generation；只有历史快照组件可以显式固定 Result Item。若使用兼容版本范围，Resolved View 和审计必须记录最终解析出的精确 Action/Calculation Version。

View Binding 是类型化 Base Configuration，不属于 Evidence Graph 的业务 Connection。Tenant View Binding 可以结合 Domain、Topic、Project、Tenant Anchor 和 View Version 表达适用范围；Platform Anchor 由独立的签名 Kernel Fallback Release 提供。以下是 Entity Surface 的推荐解析优先级：

```text
请求显式指定、且已对当前 Context 激活的 View
→ Entity + Project Binding
→ Project + Topic Binding
→ Project 默认 Binding
→ Entity Binding
→ Topic Domain 默认 View Binding
→ 父 Topic 继承 View
→ Tenant / Domain Type 默认 View
→ 平台签名 Kernel Fallback Artifact
```

解析请求必须区分 `data_as_of` 与 `view_as_of`：前者决定 Hydrator 读取哪个事实/Calculation 时间点，后者决定采用当时有效的 Binding、Publication 和 View Version，默认 `view_as_of=now`。Current Published Pointer 只可用于 `view_as_of=now`；历史重放必须查询追加式 Binding/Publication Revision，不能用当前 View 配置伪装历史呈现。完整解析键至少包含 Actor、Tenant、Entity、Project Context、Surface、`data_as_of` 和 `view_as_of`。Project Context 决定选取和呈现哪个 Project-scoped Property Value，以及哪些已授权操作可展示，但不能改变 Topic Property Schema。父 Project 的 View 是否传播给后代必须显式声明；Provisional 或未分类 Entity 必须落到 Tenant 默认或平台 Fallback；用户个人排序、折叠和尺寸等保存在 `View Preference`，不污染共享 View Definition，也不能新增字段、Action、Calculation 或扩大查询预算。

View 只控制呈现，绝不授予数据或 Action 权限。View Definition Resource 需要独立的 `resource:read` 与 `view:use` 权限；显式指定不是绕过 Activation 的后门，它只能在对当前 Domain/Tenant/Project/Surface Context 已有有效 ViewBinding 的候选中覆盖解析优先级。没有有效 Binding 的 Published View 只是可设计、检查和复用的 Library，不能 Resolve/Hydrate 为运行时 View。显式指定或由普通优先级命中的 Tenant View 还必须满足目标 Publication 于 `view_as_of` 有效、`PUBLISHED + authorized + compatible`。Binding 只能由 Action 激活到当时有效的 Published Version；Draft/仅编译成功的 Version 不得进入解析，Version 退役后其 Binding 在当前解析中被跳过并继续 Fallback，历史 `view_as_of` 仍可按当时状态重放。后端先根据 IAM、Project Context、Property 敏感级别和 Resource Policy 过滤数据与 View Spec 引用，再生成 Resolved View Model 交给前端渲染；Action 执行和 Calculation 执行都必须在服务端重新授权。无权引用的名称、Schema、组件占位、计数、错误和聚合结果都必须裁剪。高成本或 AI Calculation 不应在每次渲染时隐式执行，默认显示最近的有效结果并提供有权限的显式刷新入口。

规范 Source Spec 与编译 Artifact 必须分离。Action 创建不可变 View Version 后，发布期 Compiler 根据固定 Compiler/Component Registry Version 校验并生成不可变 Compiled View Artifact Instance；其编译内容存入共享的 Content-addressed Blob。Artifact Instance 使用独立 ID 保存 View Version/Platform Kernel Origin 与工具链，避免两个 Origin 产生相同内容时争用一行；只有编译、兼容和安全校验成功的 Version 才能发布。一次 Publication 必须同时固定精确 Artifact Instance ID、Blob ID/Content Hash、Compiler Version 和 Component Registry Version；更换编译器或组件注册表必须创建新 View Version 并重新发布，不能覆盖 Artifact 或悄然改变既有 Published 行为。Published Artifact Instance 必须保留；Blob 丢失时只能以精确工具链恢复相同 Blob ID/Hash，垃圾回收不能让有效 Publication 悬空。运行期 Resolver 只读取被 Publication 固定的 Artifact Instance/Blob，不在每次渲染时重新编译。

View Version 采用 `DRAFT → PUBLISHED → RETIRED` 生命周期；Source Spec 从创建起不可原地修改，“编辑 Draft”实际创建新的 Draft Version，发布与退役由追加式 Publication Event 表达，Binding 指向确定 Version。Definition 的 `current_published_version_id` 只用于 `view_as_of=now` 的设计发现，或在已有有效 Binding 候选中辅助显式按 Definition 选 Version；它不能让未激活 Library 进入运行时解析。Binding 解析永远使用其固定的 `view_version_id`，不得跟随 Current Pointer 漂移；历史 `view_as_of` 使用 Publication 历史。创建、编辑、发布和共享 View 属于基础配置变更，必须通过 Action。Agentic Chat 只能生成受限的 Ephemeral View Spec 或 Draft Proposal；该 Spec 必须先经过 Schema、组件、引用、权限和预算校验，再由 View Resolver 与 Authorized Hydrator 生成 Resolved View Model。任何持久化 Draft View Version、可复用 View 或共享 View 都必须由 Action 创建；发布也必须另由 Action 完成。

Resolved View Model 必须携带联合来源 Trace，不能假设 Fallback 也有 Tenant View Version：`TENANT_VIEW` 返回 `view_version_id + publication_id + artifact_id`，`PLATFORM_KERNEL` 返回 `platform_kernel_bundle_id + artifact_id`；两者都记录 `data_as_of`、`view_as_of`、Binding Trace、Policy Revision 和 Hydration Revision。

View 中修改基础事实的交互调用 Action；重新计算派生事实的交互调用 Calculation。View 自身不执行写入，也不因为展示了某个入口而扩大用户权限。

## 5. 渐进式 Ontology

Manju 不应要求用户在系统可用前手工建立完整 Ontology。

Ontology 采用渐进式设计：

1. 系统只内置少量不可缺少的平台内核；其中 Kernel Action 和系统 ConnectionType 是 Platform Definition Resource，`ENTITY | PROJECT | TOPIC` 等 Domain Type 枚举与 Evidence Contract 则是平台协议，不为寻址方便伪装成 Resource。
2. TopicTemplate Definition 提供用户明确需要的 Property Definition 和约束，并通过 TopicTemplateBinding 被 Topic Domain 复用。
3. 来源标量字段和外键通过 Ingestion Action 分别形成 Source/Base Property 与 Base Connection Support；用户操作也通过 Action 建立基础事实，两条路径相互独立。
4. AI 在后台生成 Domain/Definition Summary、Generated Alias、类型提示和 Schema/Topic 建议 Artifact，并通过 Calculation 生成业务 Derived Connection Support；将建议应用为 Canonical Alias、TopicTemplate Version/Binding 或 Base Connection Support 时必须执行 Action。
5. 被广泛使用的候选语义可以逐步规范化和版本化。

搜索不能依赖完整 `kind` 分类。即使 Entity 只有名称、Source Binding 和少量 Property，也必须立即生成 Domain Search Card；即使 Definition 只有名称、类型和安全目的摘要，也必须能作为 Library 被授权发现。两者统一进入 Resource Semantic Index，但使用 `resource_class` 与 `resource_type` 分区，命中后再 Hydrate 权威事实或精确 Definition Version。

Action、权限和系统结构校验必须使用满足其信任策略的基础事实，不能直接依赖未经确认的 AI 推断。精确或高风险 Calculation 也必须声明并校验输入信任等级；AI Calculation 可以消费候选 Connection、非结构化 Evidence 或其他不确定输入，但必须传播其 Provenance、Freshness 和不确定性，不能因此获得修改基础事实或执行 Action 的能力。

## 6. Evidence Graph：Connection 与 Evidence

Evidence Graph 以 Domain 为节点，以 Connection 为边。`Connection` 是其中事实边的唯一正式术语，不再使用 Assertion、Relation 或 Membership 指代边。一个 Connection Identity 可以同时拥有 Action 写入的基础 Support 和 Calculation 物化的派生 Support；Base/Derived 是 Support 的事实类别，不是 Connection Identity 的互斥类型。

Connection 只表达 Domain 与 Domain 之间的连接。Domain 与标量值之间的信息属于 Property 或 Observation，而不是 Connection。例如 `Alice maintains Pump-002` 是 Connection，`Alice.birth_date = 1990-01-01` 是 Property。Definition、Binding、Dependency 和 Reference 不进入 Evidence Graph。

Connection Identity 至少表达：

```text
connection_id
source_domain_id
target_domain_id
connection_type_definition_id
scope: GLOBAL or PROJECT
scope_project_domain_id when scoped
tenant_id
```

每个事实支持独立表达：

```text
connection_support_id
connection_id
fact_class: BASE or DERIVED
support_status
valid_from / valid_to
origin_action_effect_id XOR calculation_result_item_id
connection_type_version_id
claim_id
authorization_scope / sensitivity
```

Connection 没有业务 Value，也没有 Domain Property Payload。Connection 的置信度、来源声明和 Evidence 位于 Connection Claim/Evidence 层，不作为 Connection Identity 或 Support 的业务 Property。

外部接入可以同时产生 Property 更新和 Connection，但这是两条独立的基础事实写入路径：

```text
Staged scalar field   → Ingestion Action → Source Property Value + Base Property Revision
Staged association    → Entity Resolution → Ingestion Action → Base Connection Support
```

创建或更新 Connection 不会触发 Entity Property 更新，Property Resolution 也不会隐式创建 Connection。

Evidence 用于解释某个 Connection Support 为什么存在。一个 Connection 可以通过多个 Claim 关联多份 Evidence，每份 Evidence 应记录来源、版本和原始位置。对于系统结构 Connection，Evidence 可以是具体 Action Effect、用户操作、来源映射或审计事件，不要求必须是文档切片；对于派生 Support，必须能够追溯到 Calculation Result Item、实际输入和 Evidence Bundle。

Connection Claim 表示某个来源、用户、规则或模型对一条 Connection 的一次独立声明，并记录 Claimant、观察时间、生成方式、置信度和认知状态。Claim 的 `source_id` 表示谁提供外部声明，Writer Origin 表示由哪个 Action Effect 或 Calculation Result Item 写入；一次 Source Ingestion Claim 可以同时具有 Source 和 Action Origin。Claim 只属于来源与证据层，不是图中的边。

每个 Derived Connection Support 必须引用 Calculation 生成的 `inferred` Claim，并按照其冻结的 ConnectionType Version Policy 决定是否进入当前查询投影。Claim 最终独立物化为记录，还是作为 Evidence Link 的扩展结构，将在 `BD-04` 中确认。

同一对端点和类型可能同时获得用户、Source 和 Calculation Claim。撤销或重算某个 Calculation Result 时，只能移除该 Result 提供的派生支持；只要仍有其他有效基础 Claim，规范 Connection 就继续存在。基础与派生支持如何聚合成一条查询边，将在 `BD-04` 中最终确定。

Connection Support 的生命周期、Claim 的认知状态和 Authorized Connection Projection 的有效状态必须分开建模，具体状态机尚待 `BD-04` 最终确认。

候选状态空间包括：

| 层 | 候选状态 | 含义 |
| --- | --- | --- |
| Claim | `asserted / proposed / inferred / verified / rejected` | 某个 Claimant 对关系的认知声明 |
| Support | `active / stale / superseded / retracted` | 某个 Base Revision 或 Derived Generation 是否仍提供支持 |
| Projection | `active / inactive / conflicted` | 汇总当前所有有效 Support 后是否作为图边返回 |

只有候选 Claim 而没有可物化 Support 时，关系不进入 Authorized Connection Projection。撤回一个 Support 不会撤回其他 Support；只要在本次权限和信任策略下仍有可见有效支持，Connection 就继续作为规范化图边返回。

全局 Connection 描述与 Project 无关的连接；Project-scoped Connection 只在特定业务上下文中成立。Project 的图视图由 `ENTITY_IN_PROJECT` Connection 确定的 Entity Domain、可见的全局 Connection 和 Project 局部 Connection 共同构成。

Connection 可以分为两类治理方式：

- **系统结构 Connection**：例如 `PROJECT_PARENT_OF_PROJECT`、`TOPIC_PARENT_OF_TOPIC`、`PROJECT_USES_TOPIC`、`ENTITY_IN_PROJECT` 和 `ENTITY_CONFORMS_TO_TOPIC`。它们属于基础事实，只能由授权 Action 建立，并必须满足确定性约束；Calculation 和 AI 不能用派生结果改变层级、Schema 或权限。
- **业务语义 Connection**：例如 `MAINTAINS`、`OWNS`、`CAUSED_BY`。它们可以作为基础事实来自来源映射或用户 Action，也可以作为派生事实来自规则、模型或 AI Calculation，并根据 Evidence、Fact Class、Freshness 和状态决定是否进入查询结果。

逻辑概念统一不代表所有 Connection 必须使用相同的物理查询路径。权限和层级所依赖的系统结构 Connection 可以建立专用唯一索引、约束或物化投影，但其领域语义仍然是 Connection。

Resource Graph 是覆盖 Evidence Graph 的只读查询投影，而不是第二套可写事实图：

```text
Resource Graph
├── Domain ── Connection ── Domain
├── DefinitionVersion ── Binding / Activation ── Domain | Tenant | Platform
├── DefinitionVersion ── Dependency / Composition ── DefinitionVersion
└── DefinitionVersion ── Reference ── Definition | DefinitionVersion
```

其中只有第一类关系具有 Evidence 语义。Resource Graph Projection 必须从权威 Domain、Connection、类型化 Binding 和 Definition Dependency/Reference 表重建，禁止提供可绕过 Action 的通用 `resource_edges` 写接口。

Tenant 与 Platform 在 Resource Graph 中只作为 Control-plane Scope Anchor 节点出现，不因此成为 Resource，也不参与 Evidence Connection。

## 7. 检索与 RAG 架构

### 7.1 一个 Retrieval Gateway，多个 Retriever

Manju 不建立彼此隔离的多个 RAG 系统，而是在一个统一 Retrieval Gateway 下组合多个检索器。

其中有两个主要语义索引入口：

1. **Resource Semantic Index**：寻找用户自然语言所指向的 Domain，或需要使用和理解的 Definition。
2. **Document Chunk Index**：寻找支持答案的非结构化内容和原始证据。

完整检索能力还包括：

- 结构化数据查询和精确聚合。
- 全文、别名、编号和模糊搜索。
- Resource Graph 的确定性 Binding/Dependency/Reference Traversal，以及 Evidence Graph 多跳扩展。
- 指标、时序和实时数据查询。
- GraphRAG 社区摘要和全局主题检索。

这些能力属于一个 Retrieval Contract，但不代表把所有内容写进一个向量库。Resource Card、Document Chunk、结构化事实、实时数据和 Graph Snapshot 分别保留自己的权威来源与检索策略。

### 7.2 Resource Semantic Index

Resource Semantic Index 可以使用同一物理全文/向量基础设施，但必须按 `resource_class`、`resource_type`、Owner Scope、Tenant、权限和生命周期分区过滤。它包含两类逻辑 Search Card：

```text
Resource Semantic Index
├── Domain Search Card
│   ├── Entity
│   ├── Project
│   └── Topic
└── Definition Search Card
    ├── TopicTemplate
    ├── ConnectionType
    ├── Action
    ├── Calculation
    └── View
```

每个 Resource 创建后都应立即生成不依赖生成式 AI 的安全 Search Card。公共字段至少包括：

```text
resource_id
resource_class
resource_type
owner_scope: TENANT or PLATFORM
tenant_id
canonical_name
known_aliases
description
lifecycle_status
authorization_scope
source_revision
content_hash
```

Domain Card 可以额外包含已授权的 Source Binding 摘要、关键 Property、Topic Path、Project Connection 和 Identity Status。稳定的 Definition Card 可以额外包含：

- Current Published Version、Publication 与 Activation 状态。
- Purpose、Applicability/Anchor、Input/Output 和 Dependency 摘要。
- Action 的 Intent、Effect Category、风险与审批摘要。
- Calculation 的业务目的、公式解释和目标 Property/ConnectionType 摘要。
- View 的 Surface、呈现目的与适用范围。
- TopicTemplate 的 Schema 目的与主要 Property；ConnectionType 的关系语义与端点约束。

Definition Card 适合稳定 Resource/Library 发现，但不能代表所有仍有效的非 Current Published Version。系统还必须为每个允许发现的精确 Version 生成安全的 `Definition Version Search Fragment/Manifest`，至少固定 `definition_version_id`、Publication、Content Hash、Purpose、Input/Output、Effect/Applicability 摘要和授权范围。Binding 已经解析出精确 Version 候选时，只能在这些候选的 Version Fragment 内排序，不能用 Current Card 的语义替代被固定的旧 Published Version。

后台 AI 可以继续补充以下 Artifact：

```text
semantic_summary
generated_aliases
type_hints
keywords
embedding
```

`kind` 或 AI 推断出的类型只能作为过滤和排序信号，不能成为 Domain 可检索的前置条件。Domain Linking 应结合精确标识符、关键词、模糊匹配、向量召回、Project 范围、Topic 路径和来源信息；Definition Discovery 则结合 Resource Type、Purpose、Applicability、Input/Output 与版本状态。

Search Card 可以包含允许索引的 Authorized Effective Property 和 Enrichment Summary，但必须区分内容来源：Base/Derived Property 分别引用 Revision/Generation，`semantic_summary`、Generated Alias 和 Type Hint 默认引用 Enrichment Artifact Version/Freshness。只有被定义为业务 Derived Property 的 Summary 才引用 Calculation Generation。`STALE` 的派生事实或过期 Artifact 要么被排除，要么显式降权。

Definition 全文可检索不等于索引完整 Body。脚本源码、Secret、Capability Token、敏感 Prompt、未经授权的公式 AST 和 Effect 细节不能进入通用 Card。若同一 Resource 内不同字段具有不同权限，索引必须拆成独立 `Resource Search Fragment` 并分别携带授权范围，避免整张 Card 泄漏或过度隐藏。任何内容进入 AI Context 前都必须对精确 Resource、Version、Fragment、Binding 和引用目标再次授权。

AI Summary、Embedding、Keyword、Community 和其他 Enrichment Artifact 即使不包含原文，也可能泄露敏感语义。它们必须记录实际输入 Resource/Fragment/Version、Policy Revision 和生成版本，继承输入组合后的最严格授权范围与最高敏感级，不能扩大可见性；只有显式 Declassification Policy 才能降低。索引构建与 GraphRAG Summary 同样遵循这一 taint 传播规则。

### 7.3 Document Chunk Index

Document Chunk Index 用于索引报告、说明书、会议记录、日志和其他非结构化材料。

每个 Chunk 必须能够追溯到：

- 原始 Document 或 Source。
- Source Version。
- 对应位置或页码。
- 关联 Resource（如果存在）。
- Tenant、Project 和资源权限。

Chunk 默认是检索 Artifact，不需要注册为 Resource。

### 7.4 查询流程

Tenant 与 Actor 是每次检索的必需安全上下文；Project Context 是可选业务上下文。存在 Project 时，它参与范围、权限和排序；不存在时仍可发现独立 Topic、Tenant Resource、Published Library 和 Tenant/Platform Entrypoint，不能把 Project 当作统一检索前置条件。

```text
自然语言问题 + Tenant/Actor + optional Project Context
            ↓
Tenant、Actor、Resource 与 Fragment 权限预过滤
            ↓
意图识别与 Query Planning
            ↓
Domain Linking + Definition Discovery + Document / Structured / Result Retrieval
            ↓
Resource Graph 确定性遍历 + 以候选 Domain 为锚点的 Evidence Graph Expansion
            ↓
精确 Resource / Version / Binding Hydration 与再次授权
            ↓
区分 Base/Derived Fact、Generation、Freshness 与 Definition Authority
            ↓
重排、冲突处理和上下文压缩
            ↓
统一 Retrieval Bundle
            ↓
AI Answer / Insight / Action Proposal
```

顶层 `Retrieval Bundle` 不把 Definition 错称为 Evidence，至少区分：

```text
resource_hits
domain_evidence
definition_contexts
document_evidence
structured_results
graph_paths
snapshot_references
authorization_trace
```

其中 `domain_evidence` 沿用 Evidence Bundle：命中的 Domain、Authorized Effective Property Value 及其 Base/Derived Provenance、Authorized Connection Projection、满足本次权限和信任策略的 Support/Claim、Calculation Version/Run/Generation/Result Item、实际输入、重现等级、Rebuildability、Freshness、原始 Evidence、来源版本、时间范围、权限范围和检索路径。`definition_contexts` 必须记录精确 Definition Version、Publication、Binding Revision、Dependency Manifest 和授权决策。

Retrieval 输出可以用于回答、解释、Action Proposal 或 AI Calculation 输入。AI Calculation 必须保存实际 Retrieval/Evidence Bundle；Action 执行前仍必须重新读取符合其输入策略的权威基础事实与精确 Action Version，并进行确定性校验，不能直接执行 RAG 建议或 Search Card。

### 7.5 Definition 能力发现

“找到有权限执行的 Action”不能只靠向量相似度。权威流程是：

```text
自然语言意图
→ Execution Context / Activation Anchor Resolution
  （可选 Domain Linking + 当前 Tenant + 可用 Platform）
→ 遍历有效 ActionApplicabilityBinding，解析精确 Published Version 候选
→ Publication / Binding / Applicability 有效性过滤
→ resource:discover / resource:read + action:invoke + 静态 Effect Target 预检
→ 只在已授权候选的 Definition Version Search Fragment 内语义排序
→ Hydrate 精确 Published Action Version + Binding Revision + Version Resolution Epoch
→ 返回候选
```

Domain Anchor 不是所有 Action 的前置条件：创建首个 Entity、Tenant 级导入和 Platform 管理 Action 可以通过 Tenant/Platform Anchor 被发现。真正执行时必须根据当前 Policy、目标 Revision、每个 Effect 和审批条件再次授权。搜索阶段的 `preflight_allowed` 不是执行授权。

解释已有派生值时，应从 Property/Result Lineage 反查 CalculationOutputBinding 和精确 Calculation Version，再授权读取公式、模型和输入；寻找可执行 Calculation 时，才通过 Activation/Output Binding 召回精确 Version，在权限过滤后使用相应 Version Fragment 排序。查看 Result 不自动获得 `calculation:inspect`。查询“这个 Domain 当前如何显示”则必须调用 View Resolver；View Search Card 只用于设计发现和复用。

View Resolution 不属于 Retriever。普通 Domain View 通过授权 Domain Read 获取 Property、Connection 和 Result；只有明确声明为 retrieval-backed 的组件才调用 Retrieval Gateway 并消费 Retrieval/Evidence Bundle。View 模块根据有效 Published Tenant View Version 或签名 Platform Kernel Artifact 组装呈现模型，不能反向改变 Domain Read 或检索权限。

## 8. GraphRAG 的定位

GraphRAG 适合：

- Project 内的社区发现。
- 跨文档 Connection 归纳。
- 全局主题、趋势和风险总结。
- 从宏观主题向局部 Domain 钻取。
- 可选的 Definition 依赖影响、系统能力与配置解释。

GraphRAG 不负责：

- Resource 主数据、Canonical Domain Identity 和 Definition Authority。
- TopicTemplate 校验、Binding/Dependency 有效性。
- 权限判断。
- 精确数值计算。
- 高频实时状态。
- Action/Calculation 精确能力发现与执行前最终确认。

GraphRAG 使用两个显式 Snapshot Profile，不能把所有 Resource 无差别灌入同一个社区图。

默认 `DOMAIN_EVIDENCE` Profile 消费已治理的 Project Evidence Graph：

```text
Domain / Authorized Property / Authorized Connection Projection / Support / Claim / Evidence
                    ↓
Project-scoped, permission-scoped, versioned Graph Snapshot
                    ↓
     Community / Summary / GraphRAG Index
```

可选 `RESOURCE_CAPABILITY` Profile 面向“系统有哪些能力”“修改这个 Definition 会影响什么”等查询，可以包含授权的 Domain、Definition、Binding、Dependency 和 Reference 投影。它必须额外冻结 Definition Version、Publication/Activation 状态、Binding Revision、Dependency Manifest、Policy Revision 和 Resource 可见性，并排除源码、Secret、Capability Token 与敏感配置。

Graph Snapshot 必须区分 Base Support、确定性 Derived Support、AI Derived Support 及其 Freshness，并固定输入 Generation。GraphRAG 生成的 Community、Summary 和 Report 属于 Operational Artifact；它们可失效、可重建，不能覆盖基础事实、Calculation Result 或 Definition Body。每个 Artifact 必须保存输入 Resource/Fragment/Version 集合与 Policy Revision，继承输入组合后的最严格授权范围和最高敏感级，不能因“只剩摘要”而扩大可见性。Definition、Binding、Dependency/Reference、输入权限或敏感级变化时，相关 Capability Summary/Community 必须失效。

每个 Snapshot 应具有显式 Eligibility Policy，例如是否包含 Base、确定性 Derived、AI Derived、最低置信度、允许 Freshness 和 Calculation Version。AI Calculation 若消费 GraphRAG，只能读取已经提交的固定 Snapshot；其输出通过 Outbox 异步进入下一次 Snapshot，不能在同一 Run 内反馈到自身输入。

寻找适用 Action/Calculation 的主路径始终是确定性 Resource Graph Traversal、权限过滤和精确 Version Hydration；GraphRAG 只能辅助语义理解、候选排序和宏观解释。

MVP 应先实现 Resource Semantic Index、文档检索、结构化查询、Binding/Dependency Traversal 和一至两跳 Evidence Graph 扩展。只有在真实的全局分析需求出现后，再增加完整 `DOMAIN_EVIDENCE` 社区索引；`RESOURCE_CAPABILITY` Profile 可以更晚启用。

## 9. AI 后台补全架构

### 9.1 即时可用阶段

任意 Domain（Entity、Project 或 Topic）创建后，都必须立即生成机械 Domain Search Card，并建立 Canonical Name、显式 Alias、稳定编号和类型化 Metadata 索引；这一步不依赖生成式 AI。Entity 创建或接入时，再完成以下 Entity 专属流程：

- 通过用户或 Ingestion Action 注册 Entity 和来源信息。
- 通过授权 Action 建立 `ENTITY_CONFORMS_TO_TOPIC` 和 `ENTITY_IN_PROJECT` 等系统 Connection Support。
- 根据 TopicTemplateBinding 固定的精确 TopicTemplate Version 校验 Source Property Value，并通过确定性 Resolution 和 Action 写入基础 Property Value。
- 建立名称、编号、别名和关键 Property 索引。
- 通过 Ingestion Action 导入外键、显式引用等 Base Connection Support。

这些步骤不依赖生成式 AI，不阻塞 Domain 的搜索和使用。Project/Topic 即使尚无成员、模板或 Summary，也必须能通过机械 Card 被立即找到。

Definition 创建或发布后也必须立即生成机械 Definition Search Card，并同步其安全 Metadata、Publication、Activation、Binding 和 Dependency/Reference 摘要。Definition Body、代码和 Secret 不依赖 AI，也不等待 Summary 才可被精确检索；AI 只负责补充更好的语义解释和关键词。

### 9.2 渐进补全阶段

后台 Worker 按优先级异步执行：

1. Domain（Entity、Project、Topic）Summary、别名和关键词生成。
2. Definition Summary、Purpose、Input/Output 和 Applicability 解释补全。
3. Topic、Schema 和类型提示。
4. 同 Project 内的候选 Connection 发现。
5. Project 摘要和局部社区发现。
6. AI Ephemeral View Spec 或 Draft Proposal（持久化 Draft 必须由 Action 创建）。
7. 大型或高价值 Project 的 GraphRAG 索引。

任务优先级应考虑：

- 当前活跃 Project。
- Entity 的查询频率和业务重要性。
- Resource 是否缺少 Summary，或 Domain 是否缺少 Connection。
- 来源内容是否发生变化。
- 用户是否正在等待相关结果。

### 9.3 Connection 发现

禁止对 Project 中所有 Entity 直接执行全量两两 AI 分析。推荐流程：

```text
外键 / 显式引用 / 共现 / 关键词 / 向量相似度
                         ↓
              为每个 Entity 召回 Top-K 候选
                         ↓
     受版本控制的 AI Calculation 在 Run 内判断
       ConnectionType、方向和支持 Evidence
                         ↓
写入 inferred Claim + Derived Connection Support
```

AI Connection Calculation 只能使用允许派生 Support 的业务 ConnectionType Definition/Version。结果无需统一等待人工确认后才能被查询，但必须保留 `DERIVED`、`inferred`、置信度、Evidence 和 Freshness，查询者可以按信任策略过滤；它永远不能生成系统结构 Support、授予权限或覆盖 Base Connection Support。

AI 任务必须支持：

- 内容 Hash 和变更检测。
- 幂等执行。
- 模型、Prompt 和输入版本记录。
- 小模型优先和分层升级。
- 批处理、预算限制和速率限制。
- 失败重试和死信处理。
- 结果失效和重新生成。

Summary、Embedding、类型提示、Definition 语义解释和 GraphRAG Community 属于检索/补全 Artifact；如果 AI 输出成为可被业务查询和依赖的 Property、Connection 或 Assessment，则必须通过 Calculation Run 写入派生事实区。AI 只能生成 Definition Proposal、Ephemeral View Spec 或 Draft Proposal；任何持久化 Definition Version、Binding、Dependency、Draft View Version 和共享 View 都必须由 Action 创建，Published/Active 状态还必须经过授权 Action。

## 10. 不同变化速度的数据

| 数据特征 | 推荐表示方式 | 示例 |
| --- | --- | --- |
| 几乎不变化 | Base Entity Property，通过 Action 修改 | 设备序列号、员工姓名 |
| 中等频率变化 | 将 Table/Dataset 注册为 Entity，记录保留在结构化存储 | 工单表、库存表、利用率历史 |
| 高频实时变化 | 注册设备、指标或数据流 Entity，原始采样保留在实时或时序系统 | 每秒温度、设备实时利用率 |
| 具有独立业务意义的事件 | 可以注册为 Entity | 重大停机事件、事故、审计事件 |
| 普通高频记录 | 作为 Observation、Row 或 Evidence，按需查询 | 遥测点、普通日志行 |

如果停机事件、指标定义或数据表被注册为 Entity Domain，它们统一进入 Resource Semantic Index 的 Domain 分区，不需要为每种业务对象建立单独的语义索引。Action、Calculation、View 等 Definition 进入同一索引的 Definition 分区，也不需要各自建设孤立 RAG。

由公式、模型或 AI 计算出的当前利用率、预测和诊断结论属于派生事实，不因为变化频率低就变成基础 Property。原始高频记录不需要逐点创建 Action Run；它们可以留在受控时序/Source Store，以批次 Manifest 和 Offset 审计，只有写入或改变 Manju Base Fact 时才进入 Action 边界。

## 11. 逻辑数据结构

以下为概念级数据结构，不代表最终 SQL Schema。

### 11.1 Resource、Domain、Definition 与核心对象

```text
tenants
users
tenant_memberships
  tenant_id
  user_id
  membership_status
  origin_action_effect_id
  current_revision_id

roles
policy_bindings
  tenant_id
  subject_id
  resource_scope
  role_or_policy_id
  origin_action_effect_id
  current_revision_id

resources
  id
  owner_scope: TENANT | PLATFORM
  tenant_id nullable
  resource_class: DOMAIN | DEFINITION
  canonical_name
  description
  lifecycle_status
  authorization_scope
  current_revision_id

domains
  resource_id
  domain_type: ENTITY | PROJECT | TOPIC

entities
  domain_id
  identity_status

projects
  domain_id

topics
  domain_id

entity_source_bindings
  id
  tenant_id
  source_id
  source_object
  external_key
  entity_domain_id
  binding_method
  confidence
  binding_status
  valid_from / valid_to
  current_revision_id

identity_candidates
  id
  tenant_id
  left_entity_domain_id
  right_entity_domain_id
  matching_signals
  confidence
  candidate_status

definitions
  resource_id
  definition_type: TOPIC_TEMPLATE | CONNECTION_TYPE | ACTION | CALCULATION | VIEW
  current_published_version_id nullable
  current_publish_event_id nullable
  publication_projected_as_of
  publication_event_sequence_watermark
  next_publication_boundary_at nullable

definition_versions
  id
  definition_id
  version
  body_schema_version
  content_hash
  intended_usage: LIBRARY | ENTRYPOINT
  origin_kind: ACTION_EFFECT | SYSTEM_BOOTSTRAP
  created_by_action_effect_id nullable
  origin_bootstrap_id nullable
  created_at
  unique(definition_id, version)
  unique(definition_id, id)

definition_publication_events
  id
  definition_id
  definition_version_id
  event_type: PUBLISH | RETIRE
  event_sequence
  target_publish_event_id nullable
  target_publish_event_type nullable: PUBLISH
  valid_from
  origin_kind: ACTION_EFFECT | SYSTEM_BOOTSTRAP
  origin_action_effect_id nullable
  origin_bootstrap_id nullable
  recorded_at
  unique(definition_id, event_sequence)
  unique(definition_version_id, event_type)
  unique(id, definition_id, definition_version_id, event_type)
  unique(target_publish_event_id) where event_type = RETIRE
  FK(definition_id, definition_version_id)
  FK(target_publish_event_id, definition_id, definition_version_id, target_publish_event_type)

definition_version_dependencies
  id
  source_definition_version_id
  target_definition_version_id
  dependency_kind: DEPENDS_ON | COMPOSES | INHERITS | READS_OUTPUT_OF
  dependency_manifest_hash
  origin_kind: ACTION_EFFECT | SYSTEM_BOOTSTRAP
  created_by_action_effect_id nullable
  origin_bootstrap_id nullable

definition_version_references
  id
  source_definition_version_id
  reference_kind
  target_definition_id
  version_selection_mode: PINNED | COMPATIBLE
  pinned_target_version_id nullable
  compatibility_contract nullable
  origin_kind: ACTION_EFFECT | SYSTEM_BOOTSTRAP
  created_by_action_effect_id nullable
  origin_bootstrap_id nullable

topic_template_definitions
  definition_id

topic_template_versions
  definition_version_id
  validation_mode
  schema_contract

topic_template_bindings
  id
  topic_domain_id
  topic_template_definition_version_id
  valid_from / valid_to
  binding_status
  current_revision_id
  origin_action_effect_id

connection_type_definitions
  definition_id

connection_type_versions
  definition_version_id
  source_domain_type_constraints
  target_domain_type_constraints
  directionality
  cardinality_policy
  scope_policy
  acyclic_policy
  system_or_business
  allow_derived_support
  claim_evidence_policy

connection_type_activations
  id
  connection_type_version_id
  anchor_kind: TENANT | PLATFORM
  tenant_id nullable
  valid_from / valid_to
  current_revision_id
  origin_action_effect_id

definition_activation_projections
  definition_version_id
  resolved_publish_event_id
  publication_as_of
  anchor_kind: DOMAIN | TENANT | PLATFORM
  anchor_domain_id nullable
  tenant_id nullable
  activation_source_kind
  activation_source_id
  binding_revision
  version_resolution_token
  effective_from / effective_to
  projection_version

base_fact_revisions
  id
  tenant_id
  fact_type
  fact_id
  revision
  operation: CREATE | PATCH | RETRACT
  payload_schema_version
  payload_kind: SNAPSHOT | PATCH | TYPED_REVISION_REF
  snapshot_or_patch_or_typed_revision_ref
  previous_revision_id nullable
  effective_from / effective_to
  authorization_scope
  sensitivity
  origin_kind: ACTION_EFFECT | SYSTEM_BOOTSTRAP
  origin_action_effect_id nullable
  origin_bootstrap_id nullable
  recorded_at

base_fact_current_projections
  tenant_id
  fact_type
  fact_id
  current_revision_id
  projected_state
  projection_version
```

`resources` 是稳定 Identity Root 和 Current Projection，`domains`/`definitions` 及其类型表是互斥扩展。`resource_class` 与扩展表中的 `domain_type`/`definition_type` 创建后不可改变；数据库必须以互斥 FK、约束触发器或受限 Committer 保证一个 Resource 只落入一个 Class/Type。Domain 在 MVP 中必须是 Tenant-scoped，Definition 可以是 Tenant- 或 Platform-scoped。Tenant 不能修改 Platform Definition，只能在授权下引用、绑定或导入。

Project 与 Topic 的父子结构分别通过 `PROJECT_PARENT_OF_PROJECT` 和 `TOPIC_PARENT_OF_TOPIC` Connection 表达。若为查询性能保留 `parent_project_domain_id` 或 `parent_topic_domain_id`，它们只能是只读物化投影，不能成为第二个可写事实源。

`tenant_memberships`、Role 和 Policy Binding 属于 IAM 控制平面，不属于 Domain Evidence Graph。除非未来明确将 User 建模为 Entity Domain，否则它们不需要改为 Connection；但 Manju 本地权威授权变化仍必须引用特权 Admin/Kernel Action Effect。

`definition_versions` 为所有 Definition Type 提供公共不可变 Version Identity；TopicTemplate、ConnectionType、Action、Calculation、View 的 Version 表以 `definition_version_id` 作为主外键保存类型化 Body。`definitions.current_published_version_id`、`current_publish_event_id`、`publication_projected_as_of`、`publication_event_sequence_watermark` 和 `next_publication_boundary_at` 只是由 Publication Event 生成的 Current Projection 字段，不能直接更新；Current Version/Event 必须属于同一 Definition 且在投影时点有效，Watermark 证明已消费的最新 Event，下一边界用于确保未来定时事件不会因没有新写入而漏生效。

Publication 状态机必须固定为：一个 Version 最多 `PUBLISH` 一次；只有已生效且尚未 Retired 的 Version 可以安排一次 `RETIRE`；Retired Version 不得重新发布。`event_sequence` 在同一 Definition 内唯一并由受限 Publication Writer 单调分配；Event 的 `(definition_id, definition_version_id)` 必须通过复合 FK 属于同一 Version Owner。`PUBLISH.target_publish_event_id/type` 必须为空，`RETIRE.target_publish_event_type` 必须固定为 `PUBLISH`，并通过包含目标类型的复合 FK 指向同一 Definition、同一 Version 的原始 `PUBLISH` Event；一个 Publish Event 最多被一次 Retire Event 引用。发布新 Version 不自动 Retire 旧 Version。

在任意 `as_of`，一个 Publication 仅在 `PUBLISH.valid_from <= as_of` 且不存在 `RETIRE.valid_from <= as_of` 的目标事件时有效；`current_published_version_id` 从这些有效 Publication 中选择 `PUBLISH.event_sequence` 最大者，当前 Version 退役时回退到上一有效 Version，否则为 `null`。普通 Action 产生的事件必须满足 `valid_from >= recorded_at`，Retire 还必须满足 `RETIRE.valid_from >= target PUBLISH.valid_from`；MVP 不允许用普通写接口回填或回溯改写 Publication 历史，初始化迁移只能在上线前通过单独校验流程完成。

未来生效的 Publish/Retire 绝不能提前改变 Current、Binding Eligibility 或历史查询。到达任一定时生效边界时，调度器必须触发 Current Pointer、Activation Projection、Version Resolution Epoch、依赖反向校验以及索引/GraphRAG 失效；即使没有新数据库写入也一样。但调度器只是加速机制：任何用于执行、校验、物化或 View 解析的权威 `now` 读取，都必须验证 `publication_event_sequence_watermark` 已覆盖当前已记录事件，并且 `publication_projected_as_of` 未跨过 `next_publication_boundary_at`；若 Watermark 落后或边界已到而 Projection 尚未推进，必须先同步按 Event 重建或 Fail Closed，不能读取过期 Current。固定 Version 的 Binding、Activation 或硬 Dependency 在目标 Retire 生效后立即失去当前 Eligibility；历史 `as_of` 始终按当时已生效的 Publication Event 重放。

`definition_version_dependencies` 的目标必须是精确、不可变、已发布 Version。发布和激活时必须进行允许类型矩阵、Scope/权限、完整依赖闭包、隐式 Producer Graph 与 DAG 校验；Reference 不进入执行 DAG。统一 Activation 只从 TopicTemplateBinding、ActionApplicabilityBinding、Calculation Binding、Tenant ViewBinding 和 ConnectionType Activation 等具有 `definition_version_id` 的类型化权威表生成只读 Projection，不提供第二套通用写入口。签名 Platform View Fallback 没有普通 Definition Version，只进入独立 Kernel Fallback Resolver Projection，不得伪造 Definition Activation。

所有 Definition 子类型必须共享一组数据库级 Type/Ownership Constraint：类型化 Definition/Version 扩展的 `definition_type` 必须匹配；Pinned Version 必须属于 Binding 引用的同一 Definition；Version Selection 解析结果必须满足正确 Type、`as_of` Publication 与兼容契约；Run 使用的精确 Version 必须符合冻结的 Binding Revision 与该类型的 Version Resolution Token。Calculation 的 Token 是 `version_resolution_epoch + resolved_calculation_version_id`。TopicTemplateBinding 只能连接 Topic Domain 与 TopicTemplate Version；Action/Calculation Binding 只能引用各自 Type；View Binding 的 Version 必须属于同一 View Definition 且 Surface 相同；ConnectionType Version 必须属于相应 ConnectionType Definition。这些约束应使用复合 FK、唯一键、Check Constraint 和受限 Validator/Committer 共同强制。

所有带 Activation Anchor 的类型化 Binding 还必须遵守同一 Tagged Union 与 Tenant 矩阵：`DOMAIN` 只接受非空 `anchor_domain_id`，执行 Tenant 由该 Domain 唯一确定；若物理表为 RLS 冗余保存 `tenant_id`，它只能是相等的生成/校验列，不是第二个 Anchor 输入。`TENANT` 只接受非空 `tenant_id` 且 `anchor_domain_id` 为空。`PLATFORM` 要求两者都为空，并且被激活的 Definition 必须属于 Platform Scope。Tenant-owned Definition 只能激活在自己的 Tenant；Platform Definition 可以作为 Platform Library/Entrypoint，也可以通过显式 `TENANT` 或 `DOMAIN` Binding 实例化到某 Tenant，但不能用无 Tenant 的 `PLATFORM` Binding 直接读取或写入该 Tenant 的数据。

TopicTemplate 可以先以 Published Library 存在并被多个 Topic 复用；Active TopicTemplateBinding 必须固定精确 Published Version。若为性能保留 Topic 当前 Template Projection，它只能由 Binding 重建，不能成为第二事实源。Template 升级不能自动迁移已有 Entity，Topic Conformance 必须固定 Template/Binding Revision，并由 Action 显式迁移。

每个 Base Aggregate 必须选择一种且仅一种权威历史形式：使用自己的类型化不可变 Revision 表，并由 `base_fact_revisions` 引用；或直接把完整 Snapshot/Patch 写入 `base_fact_revisions`。Patch 链必须能够从保留的 Snapshot 完整重建任意 Revision。`resources`、`entity_source_bindings`、`tenant_memberships`、Definition Current Pointer 等单行结构只能是带 `current_revision_id` 的类型化 Current Projection/Identity Root，或数据库 View；它们不是可绕过 Revision 直接更新的第二事实源。

所有 Base Fact Revision 都必须追溯到产生它的 Action Effect；只有平台签名 Kernel 记录使用互斥的 `SYSTEM_BOOTSTRAP` Origin。Action Run 本身及其审计记录不需要再由另一个 Action 创建。Base Fact Committer 负责校验 `previous_revision_id`、追加 Revision、更新 Current Projection、追加 Effect Outcome Event 与写入 Outbox，业务模块不得直接修改 Projection。

### 11.2 Property

```text
property_definitions
  id
  topic_template_definition_version_id
  owner_scope: TENANT | PLATFORM (derived)
  tenant_id nullable (derived)
  property_key
  display_name
  logical_type
  required
  nullable
  cardinality
  constraints
  value_scope: GLOBAL | PROJECT
  index_mode
  searchable
  sensitivity
  value_origin_policy:
    BASE_ONLY | DERIVED_ONLY | DERIVED_WITH_BASE_OVERRIDE

base_property_value_revisions
  id
  tenant_id
  entity_domain_id
  property_definition_id
  scope_project_domain_id nullable
  typed_value
  resolution_status
  revision
  origin_action_effect_id
  authorization_scope
  sensitivity
  valid_from / valid_to

derived_property_values
  id
  tenant_id
  entity_domain_id
  property_definition_id
  scope_project_domain_id nullable
  typed_value
  calculation_result_item_id
  input_fingerprint
  as_of
  valid_from / valid_to

authorized_effective_property_projections
  tenant_id
  authorization_context_hash
  policy_revision
  as_of
  fact_policy
  entity_domain_id
  property_definition_id
  scope_project_domain_id nullable
  selected_fact_kind
  selected_value_id
  selected_generation_or_revision
  freshness_status

source_property_value_revisions
  id
  tenant_id
  entity_domain_id
  property_definition_id
  source_binding_id
  scope_project_domain_id nullable
  typed_value
  observed_at
  valid_from / valid_to
  source_value_status
  revision
  origin_action_effect_id
  source_offset_or_item_key
  authorization_scope
  sensitivity

property_resolution_rules
  id
  tenant_id
  property_definition_id
  rule_type
  rule_config
  priority
  updated_by_action_effect_id

source_property_value_evidence
property_fact_provenance
```

`property_definitions` 是 TopicTemplate Definition Version 的从属 PropertySpec，不因具有稳定 ID 而自动成为 Resource。它的 Owner Scope 和可选 Tenant 必须从所属 TopicTemplate Definition Version 继承，不能独立填写；Platform TopicTemplate 因而可以携带 Platform PropertySpec，再通过 Tenant TopicTemplateBinding 应用于具体 Tenant。Property Value 表仍必须固定实际 Tenant，且 Subject Domain、Project Scope、Conformance 与 Schema Binding 都属于该 Tenant。MVP 的全部 Property Value 都必须以 Entity Domain 为 Subject。`Staged Source Value → Ingestion Action → Source Property Value / Base Property Revision` 是独立于 Connection 的确定性事实治理流。`source_property_value_revisions` 与 `base_property_value_revisions` 分别保存不可变的来源声明 Revision 和规范基础 Revision；`derived_property_values` 保存 Calculation Generation。Source Value 和 Provenance 保留来源输入及解析依据。批量写入的 Source/Base Fact 共同引用一个 `BATCH_INGEST` Effect，并通过 Offset/Item Key 定位批内项目。

`calculation_output_bindings` 是 Active Producer 与物化目标的唯一映射事实源；当 `target_kind=PROPERTY_DEFINITION` 时，它直接引用派生 Property Definition，不再另建一份 Property-to-Calculation 版本选择表。一个派生 Property 在同一实际 Scope 的 Active Producer 唯一性由 Binding 激活校验与只读 Ownership Constraint Projection 共同保证，精确 Version 或兼容跟随策略也只在该 Binding 中声明。Derived Property Value 只有在其 Result Item 所属 Generation 被相同 Binding/Scope/Binding Revision/Version Resolution Epoch/实际 Version 的 Current Pointer 选中时才有 Current 资格；保留的 Superseded/Snapshot Generation 不进入默认 Effective Projection。读取时必须先按 Actor/Policy 过滤可见的 Base/Derived Fact，再由 `authorized_effective_property_projections` 按来源策略选择当前可读值；否则不可见派生值可能阻止回退到可见基础值。该 Projection 可以按 Authorization Context、Policy Revision、`as_of` 和 Fact Policy 计算或缓存，但不能被业务 API 直接写入。基础 Revision 与派生 Generation 即使具有同一个 Property Key 也不得相互覆盖。

`scope_project_domain_id` 为空表示全局 Entity Property；非空表示 Project-scoped Entity Property，并要求该 Entity 与 Project 存在有效 `ENTITY_IN_PROJECT` Connection。具体 typed value 列、唯一约束、宽表或物化投影策略将在 `BD-08` 中确认。

### 11.3 Connection

```text
connections
  id
  tenant_id
  connection_key
  source_domain_id
  target_domain_id
  connection_type_definition_id
  scope_project_domain_id nullable
  created_at

base_connection_support_revisions
  id
  tenant_id
  connection_id
  support_status
  valid_from / valid_to
  revision
  origin_action_effect_id
  connection_type_version_id
  claim_id
  authorization_scope
  sensitivity

derived_connection_supports
  id
  tenant_id
  connection_id
  calculation_result_item_id
  connection_type_version_id
  claim_id
  valid_from / valid_to

entity_topic_conformance_revisions
  id
  tenant_id
  entity_domain_id
  topic_domain_id
  connection_id
  base_connection_support_revision_id
  topic_template_binding_id
  topic_template_binding_revision
  topic_template_definition_version_id
  validated_payload_hash
  validation_status: VALID
  validated_at
  origin_action_effect_id
  unique(base_connection_support_revision_id)

authorized_connection_projections
  connection_id
  tenant_id
  authorization_context_hash
  policy_revision
  as_of
  fact_policy
  source_domain_id
  target_domain_id
  connection_type_definition_id
  scope_project_domain_id nullable
  active_base_supports
  active_derived_supports
  effective_status
  effective_valid_from / effective_valid_to
```

`connections` 只保存稳定的 Domain 关系身份；Identity 行本身不代表当前关系成立。`connection_key` 是对 Tenant、规范化 Domain 端点、稳定 ConnectionType Definition 和 Scope 的规范化键，并具有唯一约束。普通兼容 Version 升级不改变 Connection Identity；若关系业务语义发生不兼容变化，应创建新的 ConnectionType Definition。

Connection 必须通过复合 FK、类型化唯一键或受限 Registry Committer 强制以下一致性，不能只依赖应用校验：`source_domain_id` 与 `target_domain_id` 都属于 `connections.tenant_id`；非空 `scope_project_domain_id` 属于同 Tenant 且 `domain_type=PROJECT`；`connection_type_definition_id` 的类型必须为 `CONNECTION_TYPE`，Owner Scope 只能是同 Tenant 或受信 Platform；每个 Support 的 `connection_type_version_id` 必须属于该 Connection 引用的同一 Definition，并在提交 `as_of` 对 `connections.tenant_id` 具有有效 Activation；Connection、Support、Claim、Writer Origin 和 Result/Effect 的 Tenant/Connection 必须完全一致。任何跨 Tenant Domain 边、用无 Anchor Library/仅 Platform Activation 的 ConnectionType 写 Tenant 关系，或借用其他 Definition Version/Claim 的 Support 都必须在数据库边界被拒绝。

专用 Connection Registry Writer 在接收已验证的 Base/Derived Support 提交时幂等 `ensure identity`；Base/Derived Writer 没有直接写 Registry 的权限，Registry 也不能创建有效图边。每个 Support 固定实际用于端点、Cardinality、Derived Policy 和 Evidence Policy 校验的精确 `connection_type_version_id`，避免 Current Published Pointer 变化后历史事实漂移。`base_connection_support_revisions` 与 `derived_connection_supports` 是同一个 Connection 的两个写入域。Derived Support 只有在其 Result Item 所属 Generation 被相同 Binding/Scope/Binding Revision/Version Resolution Epoch/实际 Version 的 Current Pointer 选中时才有 Current 资格；多个不同 Calculation Binding 可以对同一 ConnectionType/Identity 提供彼此独立的当前 Support。图查询必须先按 Actor/Policy 过滤有 Current 资格的 Support，再由 `authorized_connection_projections` 判断关系是否有效；否则不可见或 Superseded Support 会泄露关系存在。Projection 可以按 Authorization Context、Policy Revision、`as_of` 和 Fact Policy 计算或缓存，但不能被业务 API 直接写入。删除某个派生 Generation 也不能删除仍有可见基础支持的 Connection。

为了权限判断、无环校验或高频查询，可以为特定系统 ConnectionType 建立专用唯一索引、约束或物化投影。系统结构 Connection 只允许存在基础 Support。Connection 不包含业务 Property；Topic Conformance 的 Template/Binding Revision 和验证状态等类型特有系统状态，应存入引用基础 Support 的专用结构。`BD-04` 与 `BD-08` 仍需确认 `connection_key` 的精确规范化、方向、并发建键和物理事务实现，但“专用 Registry Writer、Identity 无事实类别、Support 决定关系有效性”的边界已经固定。

`entity_topic_conformance_revisions` 是 `ENTITY_CONFORMS_TO_TOPIC` Base Connection Support 的一对一类型化扩展；`base_connection_support_revision_id` 必须唯一。它不复制 `valid_from/valid_to` 或 Lifecycle，二者完全继承所引用的 Base Support Revision，避免第二个有效期事实源。复合 FK/受限 Committer 必须证明 Conformance 与 Support 的 Tenant、Connection、Entity/Topic 端点、`origin_action_effect_id`、TopicTemplateBinding Revision 和精确 Template Version 完全一致。只有确定性校验结果为 `VALID` 时，Base Fact Committer 才能在同一事务提交 Active `ENTITY_CONFORMS_TO_TOPIC` Support 与其 Conformance Revision；`INVALID`、异常或未完成结果只能进入不可变验证 Ledger、Operational Attempt 或 Proposal，不能创建有效 Support。

Current Conformance Eligibility 还要求 Conformance 保存的 `topic_template_binding_revision + topic_template_definition_version_id` 与该 Topic 在查询 `as_of` 的 Active TopicTemplateBinding 完全一致。Binding/Template 升级后，旧 Support/Conformance 保留历史但立即失去 Current Eligibility；它不能被新 Schema 静默解释。迁移 Action 必须按新 Template 重新校验并产生新 Support/Conformance Revision，在完成前 Entity 明确处于 `SCHEMA_MIGRATION_REQUIRED` 或未符合当前 Topic 的状态，而不是继续伪装为已符合。

### 11.4 Knowledge 与 Evidence

```text
connection_claims
  id
  tenant_id
  connection_id
  writer_kind: ACTION | CALCULATION
  claimant_kind / claimant_id
  source_id nullable
  claim_status
  derivation_method
  confidence
  valid_from / valid_to
  observed_at
  origin_action_effect_id nullable
  calculation_result_item_id nullable

evidence_items
connection_claim_evidence
fact_lineage
sources
source_versions
datasets
dataset_fields
documents
document_chunks
observations
```

`connection_claims` 是当前概念模型中对来源声明的表示。`origin_action_effect_id XOR calculation_result_item_id` 确定唯一 Writer Origin；`claimant_kind/claimant_id` 和可选 `source_id` 独立表示谁声称该关系。Source 与 Action Origin 可以同时存在。Support 与 Claim 必须满足同一 Tenant、同一 `connection_id` 的复合引用约束：Base Support 的 Claim 必须为 `writer_kind=ACTION` 且 `origin_action_effect_id` 与 Support 一致；Derived Support 的 Claim 必须为 `writer_kind=CALCULATION`、`claim_status=inferred`，且 `calculation_result_item_id` 与 Support 完全一致。该约束必须通过复合外键或受限 Committer 强制，不能只由应用约定；因此 Support 不可能借用另一条 Connection 或另一 Run 的 Claim。

`connection_claim_evidence` 将 Claim 连接到一份或多份 Evidence；`fact_lineage` 为 Property、Connection 和 Result 提供统一向上游输入追踪。具体物理形式、Claim 状态机以及多个 Claim 如何汇聚为 Connection Projection，将在 `BD-04` 中确认。

### 11.5 Action

```text
action_definitions
  definition_id

action_versions
  definition_version_id
  input_schema
  effect_contract
  capability_manifest
  code_artifact_id nullable
  approval_policy

action_applicability_bindings
  id
  action_definition_id
  version_selection_policy: PINNED | CURRENT_COMPATIBLE
  pinned_action_version_id nullable
  compatibility_contract nullable
  anchor_kind: DOMAIN | TENANT | PLATFORM
  anchor_domain_id nullable
  tenant_id nullable
  applicability_contract
  effect_target_contract
  valid_from / valid_to
  binding_status
  current_revision_id
  updated_by_action_effect_id

action_applicability_binding_version_resolutions (read-only projection)
  action_applicability_binding_id
  binding_revision
  version_resolution_epoch
  resolved_action_version_id
  resolved_publish_event_id
  resolved_publish_event_sequence
  publication_as_of
  eligibility_status

action_requests
  id
  execution_scope: TENANT | PLATFORM
  tenant_id nullable
  action_version_id
  action_applicability_binding_id
  binding_revision
  version_resolution_epoch
  requested_by
  requester_authorization_context_id
  normalized_input_hash
  requested_effect_scope_manifest_hash
  request_snapshot_hash
  requested_at

action_approval_events
  id
  action_request_id
  approver_id
  decision
  approved_request_snapshot_hash
  policy_revision
  decision_payload
  recorded_at

action_approval_status_projections
  action_request_id
  current_approval_status

action_runs
  id
  execution_scope: TENANT | PLATFORM
  tenant_id nullable
  action_request_id
  action_version_id
  action_applicability_binding_id
  binding_revision
  version_resolution_epoch
  actor_id or service_principal_id
  principal_authorization_context_id
  project_domain_id nullable
  idempotency_key
  authorization_snapshot
  requested_at

action_run_events
  id
  action_run_id
  event_type
  event_payload
  recorded_at

action_run_status_projections
  action_run_id
  current_status
  started_at / finished_at

action_effects
  id
  action_run_id
  effect_type
  target_kind / target_id
  effect_idempotency_key
  expected_before_revision nullable
  effect_manifest_id nullable
  item_count nullable

action_effect_outcome_events
  id
  action_effect_id
  event_type
  before_revision / after_revision nullable
  result_payload nullable
  recorded_at

action_effect_status_projections
  action_effect_id
  current_status
  before_revision / after_revision nullable
  success_count / failure_count nullable

action_effect_item_events
  id
  action_effect_id
  item_key / source_offset
  target_kind / target_id
  event_type
  result_payload nullable
  recorded_at

action_effect_item_status_projections
  action_effect_id
  item_key / source_offset
  current_status

action_run_results
  id
  action_run_id
  result_schema
  inline_value_or_artifact_id
  sensitivity
  retention_policy
action_artifacts

external_effect_dispatches
  id
  action_effect_id
  target
  payload_hash
  dispatch_idempotency_key
  created_at

external_effect_attempts
  id
  external_effect_dispatch_id
  attempt_number
  attempt_event
  result_or_error nullable
  recorded_at

external_effect_status_projections
  external_effect_dispatch_id
  current_status
  next_retry_at
  reconciliation_status

external_effect_receipts
  id
  external_effect_dispatch_id
  external_receipt_key
  receipt_payload
  received_at

external_effect_reconciliation_events
  id
  external_effect_dispatch_id
  event_type
  event_payload
  recorded_at

ingestion_manifests
ingestion_checkpoints
```

Action Version Body 从创建起不可原地修改，Publication/Retirement 与 `definitions.current_published_version_id` 是由公共追加式 Definition Publication 记录生成的只读投影。Action Request、Run、Effect、Dispatch 的身份和输入创建后不变；Approval Decision、Run/Effect Outcome、External Attempt、Receipt 和 Reconciliation 只追加事件。所有 `*_status_projections` 都是可重建 Operational State，不属于不可变 Ledger，也不能成为权限或事实来源。Base Fact Committer 是唯一可以在一个受限事务中追加 Base Revision、`action_effect_outcome_event=COMMITTED` 和 Fact Outbox 的入口；External Dispatch Intent 与它自己的 Durable Outbox 使用另一个受限事务。

每个 Action Run 必须强制引用一个 Action Request，并与被批准的 `action_version_id + normalized_input_hash + applicability_binding_id/revision + version_resolution_epoch + requested_effect_scope_manifest_hash` 完全一致。Approval Event 必须固定 `approved_request_snapshot_hash`；动态规划出的 Typed Effect 只能是已批准 Effect Scope 的子集，不能在 Approval 后扩大目标。任何字段不匹配都必须创建新 Request 并重新审批，不能把旧 Approval 复用于新 Version、输入、Binding 或 Effect Target。

`action_applicability_bindings` 是 Action Activation 的唯一权威来源，并生成公共 `definition_activation_projections`。`CURRENT_COMPATIBLE` 通过只读 Version Resolution Projection 解析实际精确 Version；解析结果变化时即使 Binding Revision 不变，也必须递增 Epoch。Request/Run 固定实际 Version、Binding Revision 与 Epoch，等待审批后提交前必须重新检查当前 Resolution、Binding 和 Policy；Epoch 已变化时旧 Approval/Run 失去 Eligibility。

Request/Run 的 `execution_scope + tenant_id` 必须与所选 Anchor 构成同一个 Tagged Union：Domain/Tenant Anchor 产生 `TENANT + exact tenant_id`，Platform Anchor 产生 `PLATFORM + null`。`PLATFORM` Run 必须同时满足 `project_domain_id=null`，Principal、被引用的 Resource/Fact Input 和只读代理全部属于 Platform Scope；普通标量参数不因此获得跨域能力。`TENANT` Run 的非空 Project 必须属于同一 Tenant，Principal 和被引用 Input 也必须属于该 Tenant，或具有显式记录的受限委托。Request/Run 必须冻结对应 Principal Authorization Context。Effect、Result 和 Dispatch 继承该执行 Scope，不能自行切换 Tenant。创建首个 Tenant 只允许平台签名 Kernel Action 使用 Capability Manifest 明确列出的 `BOOTSTRAP_TENANT` Typed Effect；它不是普通 Platform Run 任意读写 Tenant 数据的跨域后门。无有效 Anchor 的 Action 只能作为 Library。Binding 只表达适用性，搜索、调用和每个 Effect 仍分别执行 Resource、Invoke 与 Target 权限检查。

Action Script 只返回符合 `effect_contract` 的 Typed Effect；`capability_manifest` 声明只读代理、允许 Effect、Secret Handle、资源限制和超时。`authorization_snapshot` 用于审计而不是替代提交前的当前权限检查。平台 Kernel Version 使用签名 Bootstrap Origin，其余 Version 必须引用创建它的 Action Effect。

### 11.6 Calculation

```text
calculation_definitions
  definition_id

calculation_versions
  definition_version_id
  execution_mode: FORMULA | MODEL | AI | HYBRID
  input_schema / selectors
  expression_ast_or_model_ref
  output_schema
  materialization_policy
  declared_reproducibility_class

calculation_output_bindings
  id
  tenant_id nullable
  calculation_definition_id
  output_key
  version_selection_mode: PINNED_VERSION | FOLLOW_CURRENT_COMPATIBLE
  pinned_calculation_version_id nullable
  version_compatibility_contract nullable
  target_kind:
    PROPERTY_DEFINITION | CONNECTION_TYPE | DATASET_ENTITY | RESULT_ARTIFACT
  target_property_definition_id nullable
  target_connection_type_definition_id nullable
  target_connection_type_version_id nullable
  target_dataset_entity_domain_id nullable
  target_artifact_contract_key nullable
  anchor_kind: DOMAIN | TENANT | PLATFORM
  anchor_domain_id nullable
  scope_selector
  materialization_mode: CURRENT | SNAPSHOT_ONLY
  scope_update_mode: FULL_REPLACE | DELTA
  binding_status
  valid_from / valid_to
  current_revision_id
  updated_by_action_effect_id

calculation_output_binding_version_resolutions (read-only projection)
  calculation_output_binding_id
  binding_revision
  version_resolution_epoch
  resolved_calculation_version_id
  resolved_publish_event_id
  resolved_publish_event_sequence
  publication_as_of
  eligibility_status
  resolved_at

calculation_runs
  id
  execution_scope: TENANT | PLATFORM
  tenant_id nullable
  calculation_version_id
  actor_id or service_principal_id
  principal_authorization_context_id
  project_domain_id nullable
  trigger_type
  as_of
  input_fingerprint
  effective_reproducibility_class
  execution_manifest
  authorization_snapshot
  requested_at

calculation_run_events
  id
  calculation_run_id
  event_type
  event_payload
  recorded_at

calculation_run_status_projections
  calculation_run_id
  current_status
  started_at / finished_at

calculation_run_inputs
  calculation_run_id
  input_kind / input_id
  input_owner_scope: TENANT | PLATFORM
  input_tenant_id nullable
  input_version_or_generation
  input_time_range
  input_content_hash
  selector_snapshot_id nullable
  resolved_member_set_hash nullable
  retrieval_or_evidence_bundle_id nullable
  graph_or_index_snapshot_id nullable

calculation_run_output_bindings
  calculation_run_id
  calculation_output_binding_id
  binding_revision
  version_resolution_epoch
  resolved_calculation_version_id
  publish_intent: SWITCH_CURRENT | SNAPSHOT_ONLY
  publish_sequence
  expected_current_scope_set_hash nullable
  result_scope_set_hash nullable

calculation_run_output_scopes
  calculation_run_id
  calculation_output_binding_id
  output_scope_key
  operation: UPSERT | RETRACT
  expected_current_generation_id nullable
  expected_pointer_sequence nullable
  expected_version_resolution_epoch

calculation_generations
  id
  calculation_run_id
  created_at
  unique(calculation_run_id)

calculation_result_items
  id
  calculation_generation_id
  calculation_output_binding_id
  output_key
  output_scope_key
  output_kind
  typed_value nullable
  result_artifact_id nullable unique
  confidence nullable
  authorization_scope
  sensitivity

calculation_current_generations
  calculation_output_binding_id
  output_scope_key
  binding_revision
  version_resolution_epoch
  resolved_calculation_version_id
  calculation_generation_id
  publish_sequence
  switched_at

derived_property_producer_ownerships (constraint projection)
  tenant_id
  property_definition_id
  output_scope_key
  calculation_output_binding_id
  binding_revision
  unique (tenant_id, property_definition_id, output_scope_key)

derived_materialization_states
  calculation_result_item_id
  target_kind / target_id
  lifecycle_status
  freshness_status
  rebuildability_status

calculation_invalidations
calculation_result_artifacts
  id
  blob_id
  artifact_contract_key
  owner_scope: TENANT | PLATFORM
  tenant_id nullable
  created_at
```

Calculation Version Body 从创建起不可原地修改，Publication/Retirement 与 Definition 的 `current_published_version_id` 由公共追加式 Definition Publication 记录生成只读投影。Calculation 的显式静态依赖统一写入 `definition_version_dependencies` 并固定精确目标 Version；发布与激活还必须结合 Input Selector、Active Producer Ownership 和 Output Binding 检查隐式计算 DAG。

`calculation_output_bindings` 是版本化 Base Configuration，也是输出到 Property/ConnectionType/Dataset/Artifact 目标和 Calculation Activation Anchor 的唯一映射事实源。四组类型化目标列必须通过 XOR Check Constraint 保证恰好一组有效，并分别使用真实 FK；`CONNECTION_TYPE` 同时固定属于同一 Definition 的稳定 ID 与精确 Published Version，Artifact Contract Key 必须存在于该 Calculation Version 的不可变 Output Schema。不得用一个无法建立外键的通用多态 `target_id`。

Calculation Target 还必须满足执行 Tenant 矩阵：`DOMAIN` Anchor 的执行 Tenant 来自 Anchor Domain，`TENANT` Anchor 来自 Binding Tenant，`PLATFORM` Anchor 没有业务 Tenant。Run 的 `execution_scope + tenant_id` 必须冻结相同的 Tagged Union，Result Item、Materialization 和 Result Artifact 继承它。`PLATFORM` Run 必须满足 `project_domain_id=null`，Principal 和全部 Input 都是 Platform Scope；`TENANT` Run 的非空 Project、全部 Tenant Input 和 Principal/显式委托必须归属于同一 Tenant。`calculation_run_inputs` 冻结每项输入的 Owner Scope/Tenant，Input Resolver 和 Committer 都必须拒绝 Scope 混用。

Property Definition 必须经当前 TopicTemplate/Schema Binding 解析到同一执行 Tenant，Dataset Entity Domain 也必须属于该 Tenant；Connection 物化的全部端点和 Project Scope 同样必须属于该 Tenant。ConnectionType Definition 只能属于同一 Tenant，或属于受信 Platform 且其精确 Version 在提交 `as_of` 对该 Tenant 具有有效 Activation。任何 Binding 都不能引用另一 Tenant 的 Property/Dataset/Domain 目标。Platform Definition 若要向 Tenant 数据物化，必须先创建该 Tenant 的 `TENANT` 或 `DOMAIN` Binding，再以该 Binding 运行；Tenant-less `PLATFORM` Binding 只能产生 `owner_scope=PLATFORM, tenant_id=null` 且符合声明 Contract 的 Result Artifact，不能直接物化 Tenant Property、Dataset 或 Connection。

`calculation_result_artifacts` 使用独立 Artifact Instance ID 保存 Contract 与 Owner Scope/Tenant，并由一个 Result Item 唯一引用；内容通过 `blob_id` 指向共享的 Content-addressed `artifact_blobs`。相同内容可以跨 Result/Tenant 复用同一只读 Blob，但不能共享 Artifact Instance；Blob 不携带权限或 Lineage，任何访问、保留和删除判断都必须从 Result Item/Artifact Instance 出发。这样不会因两个 Tenant 产生同一 Content Hash 而覆盖 Owner、Contract 或 Provenance。

Output Binding 只能实例化所选 Calculation Version Aggregate 已声明的 Output Contract；若目标是 ConnectionType Definition，其精确 Version 必须已出现在该 Calculation Version 的 Dependency/Reference Manifest 中。Binding 不能在 Version Aggregate 之外凭空新增 Definition↔Definition 关系。

`PINNED_VERSION` 必须固定精确 Calculation Version，`FOLLOW_CURRENT_COMPATIBLE` 必须保存兼容契约并通过 `calculation_output_binding_version_resolutions` 解析实际 Published Version。该 Projection 由 Binding Revision、查询 `as_of` 与 Definition Publication 共同决定；每次解析出的 Version/Eligibility 变化都递增 `version_resolution_epoch`，即使 Binding Revision 没变也一样。未来 Publication 不能提前参与解析；到达其 `valid_from` 边界必须使受影响解析重新计算。无有效 Domain/Tenant/Platform Anchor 的 Published Calculation 只能作为 Library。单值 Derived Property 在每个实际 Output Scope 只能有一个 Active Producer；Action 激活 Binding 时校验静态 Scope 重叠，Derived Generation Committer 再通过 `derived_property_producer_ownerships` 的唯一键校验动态 Scope。该 Ownership 表只是从 Binding/Current Materialization 生成的约束投影，由 Derived Generation Committer 与 Pointer 在同一事务中原子 claim/release，业务 API 不能直接写入，因此不是第二个映射事实源。ConnectionType 允许多个 Calculation Producer 分别产生独立 Claim/Support，不应用 Property 的 Producer 唯一约束。

Calculation Run 的请求、Definition Version、已冻结 Input Manifest 和 Output Binding Snapshot 不可改写；执行状态通过追加 `calculation_run_events` 记录，Status Projection 可重建。Generation 和 Result Item 从创建起不可变。Result Item 的 Binding、`output_key`、目标与实际 Version 必须符合冻结的 Binding Revision 与 Version Resolution Epoch。`calculation_current_generations` 是 Current 的唯一事实源，`derived_materialization_states` 是 Freshness/Rebuildability 的唯一事实源；Property、Connection 和检索中的同名字段只能是只读投影。

一次成功 Run 只生成一个完整 Generation，Result Item 携带各自 Output Scope。Run 在每个 `(binding, output_scope_key)` 粒度冻结预期 Pointer/Sequence/Epoch；Current Pointer 使用相同的键并保存产生它的 Binding Revision、Version Resolution Epoch 与精确 Version。`calculation_run_output_scopes.operation` 是 Scope Operation 的唯一事实源，Result Item 不重复保存 Operation，并必须通过 `Generation → Run + Binding + Scope` 与 Manifest 一致。`FULL_REPLACE` Generation 必须同时携带预期 Current Scope Set Hash 与完整 Result Scope Set Hash，并在同一事务中撤回新集合里消失的旧 Scope；若提交时 Current Scope Set 已改变则整个 CAS 失败。`DELTA` Generation 必须为每个触及 Scope 显式给出 `UPSERT | RETRACT`，不得以“未出现”暗示删除。`RETRACT` 保留不可变 Manifest/Lineage 和可选解释 Result Item，但原子删除该 Scope 的 Current Pointer，不创建指向“空值”的当前结果。Committer 对所有 Scope 执行单调 `publish_sequence`、逐 Scope 预期值、Binding Revision、Version Resolution Epoch 与 Version Eligibility CAS，任一 Scope 不满足时不改变任何 Pointer。

Derived Generation Committer 还必须强制实际物化目标与冻结 Binding 一致：Property 物化的 `property_definition_id` 必须等于 `target_property_definition_id`，实际 Entity 必须在提交 `as_of` 具有匹配该 PropertySpec 所属 TopicTemplate Version 的 Current Valid Conformance；Connection 物化经 Registry 解析出的 Definition/Version 必须等于 `target_connection_type_definition_id + target_connection_type_version_id`，并满足目标 Tenant 的 Activation Eligibility；Dataset 同样校验精确 Entity/Tenant；Result Artifact 必须匹配 `target_artifact_contract_key`，且其 Owner Scope/Tenant 与 Run Execution Scope 相同。每个实际 Domain/Project/Output Scope 还必须满足冻结的 `scope_selector`。这些约束使用复合外键、XOR Check Constraint、受限 Committer 校验或三者共同执行，不能只验证 Result Item 而放任物化行指向其他目标。

Binding Revision 或 Version Resolution Epoch 发生变化时，旧 Pointer 立即失去 Current Eligibility 并触发失效/重算；因此 `FOLLOW_CURRENT_COMPATIBLE` 解析到新 Current Published Version 时，即使 Binding 行未修改，旧 Version Generation 也不得继续作为 Current。读取层不得继续返回旧 Pointer，只有新 Epoch/Version Generation 成功发布后才恢复 Current。历史或 `SNAPSHOT_ONLY` Run 不得切换 Current。Generation 可从 Result Item 唯一确定，Property/Connection 物化不重复保存 `calculation_generation_id`。大型结果进入对象存储、预声明 Dataset Entity 或 Result Dataset Artifact；创建新的 Canonical Dataset Entity 仍然需要 Action。

### 11.7 View

```text
view_definitions
  definition_id
  surface

view_versions
  definition_version_id
  spec_schema_version
  source_spec
  compatibility_contract

view_compile_runs
  id
  view_version_id
  compiler_version
  component_registry_version
  requested_at

view_compile_run_events
  id
  view_compile_run_id
  event_type
  event_payload
  recorded_at

view_compile_status_projections
  view_compile_run_id
  current_status

compiled_view_artifacts
  id
  blob_id
  origin_kind: VIEW_VERSION | PLATFORM_KERNEL
  view_version_id nullable
  platform_kernel_bundle_id nullable
  compiler_version
  component_registry_version
  artifact_content_hash
  signature nullable
  created_at

view_publications
  id
  definition_publication_event_id unique
  view_definition_version_id unique
  compiled_view_artifact_id
  artifact_content_hash
  compiler_version
  component_registry_version

view_reference_specs
  definition_version_reference_id
  output_key_or_selector nullable

view_bindings
  id
  tenant_id
  scope_kind:
    TENANT | TOPIC_DOMAIN | PROJECT_DOMAIN |
    PROJECT_TOPIC | ENTITY_DOMAIN | ENTITY_PROJECT
  project_domain_id nullable
  topic_domain_id nullable
  target_domain_id nullable
  surface
  view_version_id
  inheritance_mode
  binding_status: ACTIVE | RETIRED
  valid_from / valid_to
  updated_by_action_effect_id
  current_revision_id

platform_view_fallback_versions
  id
  surface
  compiled_view_artifact_id
  platform_kernel_bundle_id
  release_sequence
  effective_from
  signature

view_preferences
  tenant_id
  actor_id
  project_domain_id nullable
  entity_domain_id nullable
  surface
  preference_data
  version

resolved_view_origin_trace (response contract)
  origin_kind: TENANT_VIEW | PLATFORM_KERNEL
  view_version_id nullable
  view_publication_id nullable
  platform_kernel_bundle_id nullable
  compiled_view_artifact_id
  data_as_of / view_as_of
  binding_trace
  policy_revision / hydration_revision
```

`view_versions.source_spec` 是由 Action 创建的不可变 Definition Version Body。`compiled_view_artifacts` 是具有独立 Instance ID 的 Operational Artifact，保存 Origin、工具链和 `blob_id`；真正的 Compiled Spec 内容由共享 `artifact_blobs` 按 Content Hash 寻址。相同 Blob 可以被多个 Artifact Instance 安全复用，但 Blob 本身不保存 Tenant、Origin、权限或 Lineage，访问必须经过有权限的 Artifact Instance。`view_publications` 是公共 `definition_publication_events` 中 `PUBLISH` Event 的类型化扩展，同时固定 Artifact Instance ID 与三项验证字段，不建立第二套 View Publication Event/Status 事实源。Publication Validator 必须强制 Artifact 为 `origin_kind=VIEW_VERSION`、`artifact.view_version_id = publication.view_definition_version_id`，且 Blob Content Hash、Compiler、Component Registry、Reference、Definition Dependency 与兼容检查全部一致；Platform Fallback 则必须使用 `origin_kind=PLATFORM_KERNEL`、匹配同一 Kernel Bundle 并通过签名验证，两种 Origin 使用 XOR Check Constraint。若 Blob 损坏，只能以保留的精确工具链恢复相同 Blob ID/Hash；有效 Publication 的 Artifact Instance 及其 Blob 引用不得删除。发布与退役使用公共 Definition Publication Event，由 Action 产生 Base Configuration Revision；Current Status 是可重建投影，而不是 System Ledger 状态。一个 View Definition 只对应一个 Surface，Binding 的 Surface 必须与被引用 Definition 一致。View 对 Action/Calculation 等的引用使用公共 `definition_version_references`，`view_reference_specs` 只扩展其 Selector，不重复存储目标关系。

`view_bindings` 是类型化呈现配置和 View Activation 权威来源，而不是业务 Connection；如果使用单个多态表，必须使用 Check Constraint 保证每种 `scope_kind` 的字段组合合法。Action 只能把 Binding 激活到当时有效的 Published Version；Resolver 也必须在 `view_as_of` 重新校验 Publication，Draft、仅编译成功或当时已 Retired 的 Version 不参与解析。Binding 永远固定 `view_version_id`；`definitions.current_published_version_id` 只用于设计发现，或在当前 Context 已有有效 Binding 的候选中辅助显式选择，不能覆盖 Binding 或让 Library 获得运行时资格。共享 Definition、Version、Publication 和 Binding 属于基础配置，通过 Action 修改；个人 Preference 和 Ephemeral View Spec 属于呈现运行态，不进入领域事实图。

最终 Fallback 不是引用某个 Tenant Domain 的伪 `SYSTEM` Binding，而是随平台发布、经过签名验证的 Kernel Compiled Artifact。`platform_view_fallback_versions` 位于显式 Platform Scope，没有 `tenant_id`、普通 Tenant View Definition 或用户可写 Binding；它以追加 Release Sequence 保留历史，Resolver 按 `view_as_of` 选择当时最新的有效签名版本。每个受支持 Surface 必须始终存在一个。它只能提供安全的基础组件和 Authorized Hydration 占位，不拥有任何业务数据权限。

### 11.8 System Ledger 与 Operational State

```text
immutable_audit_events
ledger_integrity_checkpoints

outbox_events
delivery_checkpoints
job_leases
run_effect_dispatch_status_projections
definition_publication_status_projections

artifact_blobs
  id: content-addressed
  content_hash unique
  storage_ref
  media_type
  size_bytes
  created_at

resource_search_cards
  resource_id
  resource_class / resource_type
  source_revision
  current_published_version_id nullable
  authorization_scope / sensitivity
  content_hash

resource_search_fragments
  id
  resource_id
  definition_version_id nullable
  fragment_kind
  source_revision_or_publication_id
  input_resource_or_fragment_refs
  policy_revision
  authorization_scope / sensitivity
  content_hash
resource_embeddings
chunk_embeddings
topic_property_projections
definition_activation_projections
resource_graph_projections
graph_communities
community_summaries
ephemeral_view_specs

enrichment_jobs
enrichment_artifacts
calculation_recompute_jobs
```

Action/Calculation Run 的不可变请求、Approval Decision、Effect/Dispatch Intent、所有 Outcome/Event、Receipt 和 `immutable_audit_events` 共同构成不可变 System Ledger；它们不能与可重建索引采用相同清理策略。`current_status`、重试计划和当前 Publication 等 Status Projection 属于可重建投影：Run/Effect/Dispatch 状态来自 Ledger Event，Publication 状态来自 Base Configuration Revision；两者都不能原地改变各自历史。Outbox、Checkpoint 和 Lease 是可靠投递/协调状态，不替代 Audit；Resource Search Card/Fragment、Embedding、Resource Graph Projection、Community 和 Ephemeral View Spec 属于可重建或有 TTL 的 Artifact。

`artifact_blobs` 只按内容寻址保存不可变字节，不承载 Tenant、权限、Origin、Contract 或 Lineage；Calculation/View 等类型化 Artifact Instance 使用独立 ID 引用 Blob 并保存这些治理字段。同一 Blob 可以去重复用，只有在不存在任何受保留 Instance 引用时才能垃圾回收；调用方不能凭 Blob ID 绕过 Instance 授权。

`resource_search_cards` 保存稳定 Resource 的公共可发现 Metadata；当同一 Resource 的字段具有不同权限，或 Definition 的非 Current Published Version 仍可被 Binding 使用时，`resource_search_fragments` 按权限和精确 `definition_version_id` 拆分安全可索引内容。Definition Card/Fragment 不保存源码、Secret 或 Capability Token。AI 生成 Fragment 还必须记录实际输入引用与 Policy Revision，并继承最严格授权范围和最高敏感级。`resource_graph_projections` 只能由 Domain Connection、类型化 Binding、Dependency 和 Reference 重建，不能成为可写 Resource 关系源。

所有 Tenant-scoped 表必须携带或能够确定 `tenant_id`。权限过滤必须在数据查询、Calculation 输入解析、View Hydration 和候选召回阶段完成，不能在 AI 生成答案后再补做过滤。Base、Derived、Ledger、Operational 与 Connection Registry 使用独立数据库角色；Base/Derived Fact 跨域入口只有参数和目标表都受限的 Base Fact Committer 与 Derived Generation Committer，外部派发另由只写 Ledger Intent + Durable Outbox 的 External Dispatch Committer 承担，三者都不能退化为通用事务账号。Outbox/CDC 将两类事实变更异步传播到搜索、GraphRAG 和缓存。

## 12. 建议的 MVP 系统架构

MVP 推荐采用模块化单体 API、独立异步 Worker、PostgreSQL 和对象存储，不应过早拆分大量微服务。

```mermaid
flowchart TB
    C["Web / Desktop Clients"] --> API["Authenticated API / Policy Enforcement"]
    MC["MCP Clients"] --> MG["MCP HTTP Gateway"]
    MG --> API

    API --> ACT["Action API<br/>invoke + approve"]
    API --> CALC["Calculation API<br/>execute + inspect"]
    API --> READ["Resource / Domain / Property / Structured Read"]
    API --> RET["Retrieval Gateway<br/>Resource + Document + Graph"]
    API --> VIEW["View Resolver"]

    READ --> RR["Resource Registry<br/>Domain Store + Definition Catalog"]
    RET --> DISC["Domain Linking / Definition Discovery"]
    DISC --> RG["Resource Graph Projection<br/>Binding + Dependency/Reference Traversal"]

    ACT --> AP["Action Policy / Approval"]
    AP --> AR["Action Runner / Script Sandbox"]
    AR --> EV["Effect Validator / Authorizer"]
    EV -->|"Definition Effects"| DV["Definition Publication / Activation Validator<br/>exact Version + compatibility + DAG"]
    DV -->|"Definition Base Effects"| BTX
    EV -->|"ordinary Base Effects"| BTX["Base Fact Committer<br/>Revision + Effect Event + Outbox"]
    BTX --> BS["Base Fact Store"]
    EV --> ETX["External Dispatch Committer<br/>Intent + Outbox"]
    ETX --> XOUT["Durable External Effect Outbox"]
    XOUT --> XE["External Effect Executor"]
    XE --> EXT["External Systems / Devices"]
    XE --> REC["Receipt / Reconciliation"]

    CALC --> IA["Input Authorization"]
    IA --> CR["Calculation Runner<br/>Formula / Model / AI"]
    CR --> DF["Derived Generation Committer"]
    DF --> DTX["Generation + Pointer + Outbox<br/>Atomic Transaction"]
    DTX --> DS["Derived Fact / Lineage Store"]

    BTX -->|"same PostgreSQL transaction"| CREG["Connection Registry Writer<br/>idempotent identity only"]
    DTX -->|"same PostgreSQL transaction"| CREG
    CREG --> CG["Connection Identity Registry"]

    BS --> INV["Dependency Invalidation / Recompute Queue"]
    DS --> INV
    INV --> CR

    BS --> READ
    DS --> READ
    RET --> READ
    READ --> HYD["Authorized View Hydrator"]
    RET -->|"retrieval-backed components only"| HYD
    VIEW --> HYD

    ACT --> LED["Immutable System Ledger"]
    CALC --> LED
    BTX --> LED
    ETX --> LED
    REC --> LED

    BTX --> OUT["Fact Outbox / CDC"]
    DTX --> OUT
    OUT --> RG
    OUT --> IDX["Resource Semantic Index / Document Index<br/>Resource Graph / GraphRAG Artifacts"]
    IDX --> RET
    OUT --> CACHE["Operational Cache / Jobs"]

    SRC["PostgreSQL / MongoDB / S3 / CSV / Parquet / Streams"] --> ING["Connector / Batch Ingestion Action"]
    ING --> ACT
    SRC --> READ

    CR --> OBJ["Object Storage / Result Dataset"]
    BS --> VC["Publish-time View Compiler"]
    VC --> VA["Compiled View Artifact / Component Registry"]
    EV -->|"PUBLISH_VIEW_VERSION"| PV["View Publication Validator"]
    BS --> PV
    VA --> PV
    PV -->|"artifact validated Definition Effect"| DV
    BS --> VREG["Definition Catalog / View Binding Store"]
    VREG --> VIEW
    KF["Signed Platform View Fallbacks"] --> VIEW
    VIEW --> VA
    VA --> HYD
    HYD --> VM["Resolved View Model"]
```

`PUBLISH_VIEW_VERSION` 必须先经过 View Publication Validator 生成 Artifact Validation Proof，再进入通用 Definition Publication/Dependency/DAG Validator；通用 Validator 对缺少该 Proof 的 View 发布 Effect 直接拒绝，不能通过普通 Definition 路径绕过编译与 Artifact 校验。

主要模块包括：

- IAM、Tenant 和资源级 Policy Enforcement。
- 最小 Kernel Action、Typed Effect、Approval、Script Sandbox、Effect Validator、Base Fact Committer 和外部 Effect Outbox/Reconciliation。
- Resource Registry、Domain Store、Definition Catalog，以及 Resource/Domain/Definition 的基础配置命令。
- Entity、Project、Topic Domain，TopicTemplate/ConnectionType Definition，精确 Version、Publication、类型化 Binding、Dependency/Reference 和 Activation/DAG Validator。
- Source Property Value、Base/Derived Property Value、Authorized Effective Property Projection 和 Property Resolution。
- Connector、Catalog、Dataset 和统一结构化 Query。
- Connection Registry Writer、Domain Connection Identity、Base/Derived Support、Claim、Evidence、Evidence Graph 和 Resource Graph Projection。
- Calculation Definition/Version、Formula/Model/AI Runner、Lineage、Generation、Invalidation 和 Derived Generation Committer。
- Resource Semantic Index（Domain/Definition Card 与权限化 Fragment）、Document/Graph/Structured Retrieval Gateway，以及 Definition Capability Discovery。
- 异步 Enrichment Worker。
- View Registry、发布期 Compiler、独立 Artifact Instance + Content-addressed Blob、Publication Validator、Binding Resolver、双 `as_of` Trace、Authorized Data Hydrator 和 Component Registry。
- 不可变 System Ledger、事实 Outbox/CDC 和 Operational Artifact 管理。
- MCP HTTP 网关适配层；它仅通过 HTTP 调用版本化 API，不直接调用 Application Services 或存储适配器。

MVP 可使用 PostgreSQL、JSONB、全文检索、递归 Resource/Connection 查询和 pgvector 完成核心能力。Evidence Graph 与 Resource Graph 可以先由关系表和只读投影提供，不需要立即引入专用图数据库。Base、Derived、Ledger、Operational 和 Connection Registry 即使部署在同一个模块化单体中，也应使用不同数据库角色和接口边界；Fact 提交只暴露 Base/Derived 两个受限 Committer，外部派发只暴露独立的 Ledger–Outbox Committer。专用图数据库应在图规模、查询深度和性能需求明确后再决定是否引入。

## 13. 推荐实现顺序

1. 事实分类、Tenant、IAM/RAM、Resource/Domain/Definition 根 Schema、Audit、Outbox、独立 Writer Role、受限 Composite Committer、Connection Registry Writer 和最小 Platform Kernel Action/Typed Effect。
2. Definition Version/Publication、Dependency/Reference、类型化 Activation Binding、兼容与 DAG Validator，并通过 Kernel Action 实现 Resource、Entity、Project、Topic、Source Binding、基础 Property 和系统 Connection 的命令接口。
3. TopicTemplate/ConnectionType Definition、TopicTemplateBinding、Property Definition、Base/Derived 来源策略、版本化 Schema，以及签名 Platform Fallback、Basic Card/Detail View、最小 View Compiler、基础 Component Registry、Binding Resolver 和 Authorized Hydration。
4. Connector、批量 Ingestion Action、Property Resolution、Dataset Catalog 和统一结构化 Query。
5. Calculation Definition/Version、CalculationOutputBinding、类型化 Formula AST、Derived Generation Committer、Lineage、Generation、Producer DAG、Invalidation 和异步重算。
6. Resource Search Card/Fragment、Domain/Definition 全文与语义检索、Document/Chunk/Embedding、精确 Version Hydration 和统一 Retrieval Contract。
7. Connection Claim/Evidence、Evidence Graph、Resource Graph Projection、Definition Capability Discovery 和一至两跳 Graph Traversal。
8. 完整 View Compiler、Project/Topic Override、复杂组件、Retrieval-backed 组件及 Action/Calculation 交互入口。
9. AI/MODEL/HYBRID Calculation、异步 Summary/别名/Topic 提示、AI Derived Connection Support，以及 `Ephemeral View / Draft Proposal → Action 创建 Draft` 流程。
10. `DOMAIN_EVIDENCE` Project 社区摘要与按需 GraphRAG、可选 `RESOURCE_CAPABILITY` Profile、通用 Action Script Sandbox、IoT/外部 Effect、MCP 和高级工作流。

最小 Action Kernel 必须先于所有基础事实写接口实现；Resource 根结构、Definition Version、Binding 与 DAG Validator 必须早于可执行 Action/Calculation/View 的开放创建。但通用脚本执行、复杂审批、IoT 和补偿工作流可以后置。Calculation 的确定性核心必须早于 AI Connection 和 GraphRAG，使派生事实从第一天就具有统一 Lineage 和失效机制。

## 14. 必须保持的系统不变量

1. 每个进入语义/能力治理目录的一等对象是且仅是一个 Resource，并且恰好属于 `DOMAIN` 或 `DEFINITION`；Resource Class/Type、ID 和 Owner Scope 创建后不可静默改变。Control-plane Object、Fact Identity 和运行记录即使具有稳定 ID，也不自动成为 Resource。
2. Project、Topic 和 Entity 是并列 Domain Type；TopicTemplate、ConnectionType、Action、Calculation 和 View 是并列 Definition Type，Definition 不属于 Entity，也不是 Entity 附属内容。
3. 只有 Domain 可以成为 Connection 端点。Domain↔Definition 使用类型化 Binding/Applicability；Definition↔Definition 的 Dependency/Composition 固定精确 Version，非求值 Reference 可以使用固定 Version 或受约束兼容选择。它们都不是 Connection，也没有 Support/Claim/Evidence。
4. Evidence Graph 只包含 Domain、Connection 及其事实证据；Resource Graph 是由 Evidence Graph、类型化 Binding、Definition Dependency/Composition 和 Reference 联合生成的只读投影，不能提供通用可写 `resource_edges`。
5. Definition Version 从创建起不可变。硬 Dependency/Composition 必须固定精确 Published Version，并在发布和激活时形成经过类型、Scope、权限与兼容校验的 DAG；Reference 不构成执行依赖，也不授予权限。Publication Event 在同一 Definition 内具有唯一单调 Sequence，Retire 必须引用原 Publish；Current/Eligibility 只使用 `valid_from <= as_of` 的已生效事件。Retired Version 不得重新发布，任何固定该 Version 的 Binding、Activation 或硬依赖在 Retire 生效时立即失去当前 Eligibility 并触发反向重验；未来事件不得提前生效。权威运行时读取必须验证 Publication Watermark/Next Boundary，Projection 过期时同步重建或 Fail Closed。
6. Published Definition 可以没有 Activation Anchor 并作为 Library 存在；任何直接校验、执行、物化或解析的 Entrypoint 必须具有有效的 `DOMAIN | TENANT | PLATFORM` Anchor。Anchor 必须满足 Tagged Union 与 Tenant 一致性矩阵；无 Tenant 的 Platform Binding 不能直接访问或物化 Tenant 数据。Activation/Binding 只表达适用性，不授予资源读取或执行权限。
7. 每个 Resource 都可以生成权限化 Search Card；Resource Semantic Index 只负责发现，任何事实查询、Action 执行、Calculation 解释/执行或 View 解析都必须授权并 Hydrate 权威事实、精确 Definition Version 和 Binding Revision。
8. Search Card/Fragment 不得包含源码、Secret、Capability Token 或未经授权的敏感 Body；权限必须在召回前与内容进入 AI Context 前分别校验。AI 生成的 Summary、Embedding、Keyword 和 Community 必须追踪输入 Fragment/Version/Policy，并继承最严格授权范围与最高敏感级，不能扩大可见性。
9. 一个业务对象在同一 Tenant 内只有一个 Entity Domain 身份；Entity Domain ID 由 Manju 生成、稳定且不可变。Entity 加入多个 Project 时不复制，只增加 `ENTITY_IN_PROJECT` Base Connection Support。
10. 外部业务键只能通过 Source Binding 使用；名称、Embedding 或 AI 相似度只能生成 Identity Candidate，不能单独触发 Merge。身份无法立即确定时创建可搜索的 Provisional Entity，不继承另一个 Entity 的权限或 Action 能力。
11. Topic 可以不属于任何 Project，并可被多个 Project 复用；Project 和 Topic 各自通过类型化 Connection 递归成树且禁止循环，二者通过 `PROJECT_USES_TOPIC` 组合，不建立无语义的混合父子边。
12. Topic Domain 通过 TopicTemplateBinding 固定精确 TopicTemplate Definition Version；遵循同一版本的 Entity 使用相同 Property Definition 集合。每个 Active `ENTITY_CONFORMS_TO_TOPIC` Base Support Revision 必须有且只有一个 Tenant、端点、Action Origin、Binding Revision 与 Template Version 完全一致且校验为 `VALID` 的 Conformance Revision；失败校验不得创建有效 Support。Current Conformance 还必须匹配查询时点的 Active TopicTemplateBinding；Template 升级不自动迁移 Entity，旧 Conformance 只保留历史并进入待迁移状态。
13. Base Fact 和 Base Configuration——包括 Resource Metadata、Domain、Definition Version Aggregate/Publication、Binding 与 Manju IAM Binding——只能由经过授权的 Action Effect 创建或演进。Dependency/Composition/Reference 随 Version Aggregate 原子创建且不可独立修改；任何变化都创建新 Definition Version。
14. AI/Calculation 可以生成 Resource、Schema、Definition 或 Binding Proposal，但不能直接持久化或激活 Canonical Resource/Definition。所有应用 Proposal 的变化仍必须经过 Action。
15. Action 对 Base Fact 的逻辑修改必须追加可完整重建的 Revision 或 Retraction Revision；历史 Revision 不原地修改或物理删除，单行表只能是引用 `current_revision_id` 的 Current Projection，法定数据清除使用独立受审计流程。
16. Base Revision、不可变 Action Effect Outcome Event 和对应 Outbox Event 必须由受限 Base Fact Committer 在同一事务追加，不得出现没有成功 Effect 的基础事实。
17. Action 必须分别校验 `resource:discover/read`、`action:invoke` 和每个 Effect Target 权限；自然语言发现、Applicability Binding 或搜索预检都不构成执行授权。Request/Approval/Run 必须冻结精确 Version、Binding Revision、Version Resolution Epoch、Execution Scope、输入与 Effect Scope；Platform Run 不得携带 Tenant Project/Principal/Input，Tenant Run 的 Project/Principal/Input 必须归属或明确委托到同一 Tenant。审批或规划结束后，提交/派发前还要根据当前 Policy、Binding Resolution 与目标 Revision 重新授权；跨域创建首个 Tenant 仅允许签名 Kernel 的显式 Bootstrap Effect。
18. 外部设备、第三方系统和组织工作流副作用只能经过已授权的 External Effect Dispatch 执行，不能由 Script Sandbox 直接调用。Action Script 只能使用声明过的只读代理并返回 Typed Effect，不能持有事实表、通用网络或原始设备写凭据。
19. 外部 Receipt 只证明命令执行进度，不证明物理最终状态；实际状态必须通过后续读取/Observation 和 Ingestion Action 写回。平台签名 Kernel Action/Definition 是唯一 Bootstrap 例外，不可由 Tenant 修改、自我扩权或绕过后续 Action 边界。
20. Calculation 只能写入 Definition/Output Binding 声明且与执行 Scope/Tenant 一致的派生 Property、派生业务 Connection Support、Dataset 或 Result Artifact，不能跨 Tenant 物化，也不能写基础事实、身份、Source Binding、Schema、权限、系统结构 Connection 或外部世界，亦不能自动继承 Action 权限。Platform Run 不得携带 Tenant Project/Principal/Input；Tenant Run 的这些对象必须属于或明确委托到同一 Tenant。Property 物化必须满足当前 Schema Conformance；ConnectionType 必须对目标 Tenant 激活；Result Artifact Instance 必须携带与 Run 相同的 Owner Scope/Tenant，并与纯内容 Blob 分离。Platform Definition 要写 Tenant 数据必须先通过该 Tenant 的显式 Binding 实例化。
21. Calculation 的显式 Definition Dependency、Input Selector、Producer Ownership 和 Active Output Binding 必须共同形成无环 Producer Graph；迭代只能封装在单个 Version 内，并声明收敛条件和资源上限。
22. 每个 Derived Fact 必须记录 Calculation Version、Run、实际输入版本、Generation、`as_of`、Lineage、有效重现等级、Rebuildability 和 Freshness。
23. 一次成功 Calculation Run 产生一个完整 Generation；全部 Result Item、Materialization、各 Output Scope 的 Current Pointer 和 Derived Fact Outbox 必须跨 Scope 原子发布。Output Binding 是 Producer/Target/Version Policy 的唯一映射源，Scope Manifest 是 Upsert/Retract 的唯一操作源。
24. 单值 Property 每 Scope 只有一个 Active Producer，ConnectionType 允许多个独立 Producer。Committer 必须校验实际目标/Scope 与冻结 Binding 一致；Run 和 Pointer 都保存 Binding Revision、Version Resolution Epoch 与 resolved Version，并执行 Eligibility、单调 Sequence 和预期值 CAS。`FULL_REPLACE` 原子撤回消失 Scope，`DELTA` 显式 Upsert/Retract；Binding Revision 或 Epoch 改变后旧 Pointer 立即失去 Eligibility，历史/Snapshot Run 不切换 Current。
25. 动态 Current 结果在相关输入或成员变化后失效；固定 Snapshot/历史 `as_of` 结果只在其绑定依赖被修正、撤回、权限变化或丢失时失效。将 Derived Fact 晋升为 Base Fact 必须通过显式 Action，并复制固定 Generation 的值与 Lineage Snapshot。
26. Base、Derived、Immutable Ledger、Operational 和 Connection Registry Writer 必须隔离；只有目标表和命令均受限的 Base/Derived Committer 可以完成 Fact Domain 跨域原子提交，External Dispatch Committer 只能完成 Ledger Intent–Durable Outbox 原子提交且不能写 Fact。Run、Audit、Outbox、Index、Cache、Projection 和 Job 不需要递归通过 Action 创建。
27. System Ledger 的请求、决定、Intent、Outcome、Receipt 和 Event 必须追加且不可改写；Current Status/重试等仅是 Operational Projection。Ledger 不可与可重建 Artifact 使用相同清理策略，Outbox/CDC 不替代 Audit Ledger。
28. Connection Identity 是由专用 Registry Writer 按稳定 ConnectionType Definition 幂等创建的纯关系地址，不包含业务 Property Value、Fact Class、置信度或来源，也不更新 Domain Property；它是否有效完全由授权后可见 Support 决定。
29. 每个 Connection Support 必须冻结实际校验所用的精确 ConnectionType Version，并证明该 Version 在提交 `as_of` 对 Connection Tenant 具有有效 Activation；Published Library 或仅有无 Tenant Platform Activation 的 ConnectionType 不能直接支持 Tenant Connection。Base/Derived 属于 Support；同一 Connection 的多个 Support 必须独立，删除派生 Generation 不得删除仍有其他有效 Support 的关系。
30. 每个 Derived Connection Support 必须引用同一 Result Item 和 `inferred` Claim；Support/Claim 必须在 Tenant、Connection、Writer Origin 上通过复合约束一致，Base Support 同样必须与其 Action Effect Claim 一致。系统结构 Connection 永远只允许基础 Support。
31. Domain 不保存 Connection ID 列表；Connection 模块通过 Authorized Connection Projection 邻接查询生成。
32. MVP 的 Property Subject 必须是 Entity Domain；全局 Entity 值和 Project 局部 Entity 值都使用 Property，后者通过 `scope_project_domain_id` 限定。Project/Topic 任意 Property 需等待独立 Schema Authority 设计。Base Property Revision 与 Derived Property Generation 不得相互静默覆盖，Effective Property 只是权限相关的确定性只读投影。
33. Source Property Value 必须由 Ingestion Action 写入；Action 前的 Staged Source Value 只是 Operational State。Property Resolution 只能生成 Action Effect/Request，不能直接写事实表。
34. Property Pipeline 独立于 Connection；已解析为 Domain–Domain 关系的关联字段只生成 Connection Support，不再写入标量 Property。高频原始数据不直接灌入 Evidence Graph；批量接入使用 `BATCH_INGEST` Manifest 与轻量 Item Offset，而不是每行一个 Action Run。
35. Summary、Embedding、Resource Graph/GraphRAG Community 和 Ephemeral View Spec 默认是 Operational Artifact；进入业务 Property、Connection 或 Assessment 查询的 AI 结论必须成为 Calculation Result。
36. AI Calculation 使用 Retrieval/GraphRAG 时必须固定 Snapshot、实际命中 Resource/Fragment 和版本集合，且不得直接或间接读取自己的 Current Output，除非为显式迭代模型。
37. 权限过滤发生在 Resource/Document 检索、Graph Traversal、Calculation 输入解析、View Spec 裁剪、View Hydration 和 Action 执行时，而不是答案或页面生成后。看见 Calculation Result 不自动获得公式/模型的检查权限。
38. Action 执行不能只依赖 RAG 上下文；如果使用派生事实，还必须校验其 Version、Lineage、Freshness 和 Rebuildability。适用 Action/Calculation 的权威发现路径是精确 Binding Traversal 与权限校验，GraphRAG 只能辅助排序和解释。
39. 每个需要呈现的 Domain 在给定 Actor、Project Context、Surface、`data_as_of` 和 `view_as_of` 时都必须解析到 `TENANT_VIEW`（有效 Context Binding + Published Version + Publication + Artifact）或 `PLATFORM_KERNEL`（Kernel Bundle + Artifact）；显式 View 选择也不能绕过 Binding Activation。每个受支持 Surface 必须有不属于任何业务 Tenant、且经过签名验证的 Platform Kernel Fallback Artifact。
40. View 只控制呈现，不能改变 Topic Schema、Connection、事实、数据权限或 Action/Calculation 执行权限；查询“当前如何显示”的权威路径是 View Resolver，不是 View Search Card。
41. AI 只能生成 Ephemeral View Spec 或 Definition/Draft Proposal；Resolved View Model 必须由 View Resolver 和 Authorized Hydrator 生成，任何持久化 Draft/Published View Version 都必须由 Action 创建。
42. View 中的基础事实写入只能调用 Action，派生事实刷新只能调用 Calculation，并在服务端重新授权。
43. 所有 Definition Version Aggregate 都不可原地修改，Dependency/Composition/Reference 变化必须由 Action 创建新 Version。Published View 还必须固定精确 Compiled Artifact Instance、Content-addressed Blob Hash 与工具链；Active View Binding 只能固定当时有效的 Published Version。共享 Definition Metadata、Publication 与 Binding 的变化属于 Base Configuration，必须通过 Action。

## 15. 待解决问题与推进顺序

本节是后续设计讨论的工作队列。每个问题使用稳定编号，避免多轮讨论中丢失上下文。

状态定义：

| 状态 | 含义 |
| --- | --- |
| `未开始` | 尚未进入正式讨论 |
| `讨论中` | 已有候选方案，但仍存在未确认决策 |
| `已确认` | 设计结论已经写入对应正式章节 |
| `已实现` | 设计已经实现并通过验证 |
| `延后` | 明确不属于当前交付阶段 |

### 15.1 问题清单

| 编号 | 优先级 | 问题 | 预期产物 | 状态 |
| --- | --- | --- | --- | --- |
| `BD-00` | P0 | Resource、Domain 与 Definition Contract | 根类型、版本、Binding、Dependency、Activation 与检索规范 | 讨论中：根模型与关键不变量已确认 |
| `BD-01` | P0 | Entity Identity 与 Source Binding | Entity 身份、来源绑定和合并规范 | 讨论中：3 项基础原则已确认 |
| `BD-02` | P0 | TopicTemplate 与 Property 精确语义 | Definition Version、Binding、Property Schema、继承、来源策略和版本规范 | 讨论中：Schema 与事实分层基线已确认 |
| `BD-03` | P0 | Project Context 与权限传播 | Context、Project Connection 和授权规范 | 未开始 |
| `BD-04` | P0 | Connection、Support、Claim 与 Evidence 状态模型 | Connection Identity/Projection、Support 生命周期、来源声明和证据规范 | 讨论中：纯关系及多 Support 模型已确认 |
| `BD-05` | P1 | Property、Entity、Dataset、Event 与 Observation 边界 | 数据表示和生命周期规范 | 未开始 |
| `BD-06` | P1 | Retrieval Contract | Resource/Definition Discovery、Retrieval Bundle 和检索编排规范 | 未开始 |
| `BD-07` | P1 | AI Enrichment Protocol | 后台任务、成本和质量控制规范 | 未开始 |
| `BD-08` | P2 | 物理 Schema、模块和 API 边界 | PostgreSQL Schema、事务和服务接口 | 未开始 |
| `BD-09` | P2 | GraphRAG 启用与演进条件 | GraphRAG 快照、预算和重建规范 | 未开始 |
| `BD-10` | 横切 | MVP Scope 与验收标准 | 交付边界、参考场景和质量指标 | 未开始 |
| `BD-11` | P0 | Action 与 Base Fact Contract | Typed Effect、权限、审计、脚本和外部副作用规范 | 讨论中：基础事实写入边界已确认 |
| `BD-12` | P0 | Calculation 与 Derived Fact Contract | DSL、Lineage、Generation、失效和重算规范 | 讨论中：直接写派生事实边界已确认 |
| `BD-13` | P1 | View Definition 与 Resolution Contract | View DSL、Binding、权限裁剪和呈现接口 | 讨论中：声明式呈现边界已确认 |

推荐依赖顺序：

```text
BD-00 Resource/Domain/Definition ─┐
BD-01 Identity ───────────────┐
BD-02 Topic/Property ─────────┤
BD-03 Project/Permission ─────┼──→ BD-11 Action/Base Fact
BD-04 Connection/Evidence ────┤
BD-05 Data Boundaries ────────┘

BD-00 + BD-02 + BD-03 + BD-04 + BD-05 + BD-11
                    ↓
          BD-12 Calculation/Derived Fact

BD-00 + BD-04 + BD-05 + BD-12 ─────→ BD-06 Retrieval
BD-00 + BD-02 + BD-03 + BD-11 ─────→ BD-13 Core View
BD-12 ─────→ Calculation-backed View Components
BD-06 ─────→ Retrieval-backed View Components

BD-06 + BD-12 + BD-13 ─────→ BD-07 AI Enrichment
        ↓
BD-08 Physical Schema / API
        ↓
BD-09 GraphRAG

BD-10 MVP Scope / Acceptance 横跨并验证全部阶段
```

### 15.2 `BD-00`：Resource、Domain 与 Definition Contract

已确认：

- Resource 是进入语义/能力治理目录的一等对象共同根；每个 Resource 恰好属于 Domain 或 Definition。Control-plane Object、Fact Identity、Version、Run、Result、Effect、Artifact、Binding、Support、Claim 和 Chunk 即使可被精确引用，默认也不是 Resource。
- Project、Topic、Entity 是并列 Domain Type；TopicTemplate、ConnectionType、Action、Calculation、View 是并列 Definition Type。
- 只有 Domain 可以成为 Connection 端点；Domain/Tenant/Platform↔Definition Version 使用类型化 Binding；Definition Version 的 Dependency/Composition 固定精确 Version，非求值 Reference 可以指向固定 Version 或使用受约束的 compatible Definition 选择。
- Definition 可以作为无 Anchor 的 Published Library 被检索和复用；直接使用的 Entrypoint 必须具有 Domain、Tenant 或 Platform Activation Anchor。
- Activation Anchor 使用严格 Tagged Union：Domain 决定 Tenant、Tenant 显式给出 Tenant、Platform 不携带 Tenant/Domain；无 Tenant 的 Platform Binding 不得直接访问或物化 Tenant 数据。
- 硬 Dependency/Composition 固定精确 Version 并形成 DAG；迭代 Calculation 必须封装在单个 Version 内。
- Publication Event 具有同 Definition 唯一单调 Sequence 和 `valid_from`；Retire 精确引用原 Publish，Current/Eligibility 只使用查询时点已生效事件，定时边界会失效相关 Projection/Epoch。
- Domain/Definition 都进入 Resource Semantic Index；Search Card 只负责发现，精确事实、Version、Binding 与权限才是运行时权威。
- Evidence Graph 只表达 Domain Connection；Resource Graph 只读投影额外包含 Binding、Activation、Dependency 和 Reference。

仍需确认：

- Resource 的归档/删除、Draft 废弃，以及 Platform/Tenant Definition 的复制、引用和升级规则；公共 Publish/Retire 状态机已经固定。
- 哪些从属 Schema 对象应长期保持子记录，哪些条件允许晋升为独立 Definition Resource。
- Definition Type 的允许 Dependency/Composition/Reference 矩阵，以及版本兼容契约的统一表达。
- 各类型 Binding 的 Revision、时间有效性、冲突、继承、撤回和 `CURRENT_COMPATIBLE` 解析规则。
- Activation Projection 的统一响应契约，以及 Library、Entrypoint、Published、Active、Retired 等正交状态的最终命名。
- Resource Metadata、Alias、归档、重定向和跨 Tenant/Platform 引用的权限与审计规则。

完成标准：给定任意一等对象，能够确定它是否是 Resource、属于哪个 Class/Type、如何版本化和授权、可以建立哪种关联、何时可直接使用，以及 AI 应如何安全发现并 Hydrate 它。

### 15.3 `BD-01`：Entity Identity 与 Source Binding

已确认：

- Entity 使用 Manju 生成的稳定、不可变身份；外部业务键只能作为 Source Binding。
- 无法立即完成身份判断时，创建可搜索的 Provisional Entity，不阻塞接入。
- 名称、Embedding 和 AI 语义判断只能生成 Identity Candidate，不能单独执行 Merge。
- Identity Candidate 可以由规则、检索或 Calculation 生成；Source Binding、Merge、Split 和 Redirect 属于基础事实变化，必须由 Action 完成。

仍需确认：

- 一个 Entity 关联多个来源记录时的约束。
- 来源主键变化和来源重建时如何保持 Entity 身份稳定。
- 强 Identity Key 的定义，以及哪些确定性条件允许自动绑定。
- 重复 Entity 的候选检测、合并、拆分和错误回滚机制。
- Alias 与 Merge 的区别，以及旧 Entity ID 的重定向行为。
- Merge 后 Source Binding、Connection 和权限如何迁移或重新计算。
- 来源记录删除后，Entity 应解除绑定、归档还是删除。
- Project、Topic 和 Entity 的删除、归档与引用完整性规则。

完成标准：能够明确回答“两个来源记录何时代表同一个 Entity”，并能在错误匹配后无损恢复。

### 15.4 `BD-02`：TopicTemplate 与 Property 精确语义

已确认：

- Entity Property 由 TopicTemplate Definition Version 的 Property Definition 定义；Topic Domain 通过 TopicTemplateBinding 固定精确 Version。
- 遵循同一 TopicTemplate Version 的 Entity 使用相同的 Property Schema。
- Connection 是独立纯关系对象，不保存或更新 Entity Property Value。
- Entity 全局值与 Project 局部 Entity 值都使用 Property，通过 `scope_project_domain_id` 区分；MVP 不开放缺少 Schema Authority 的任意 Project/Topic Property。
- Property Value 分为 Action 写入的 Base Revision 和 Calculation 写入的 Derived Generation，二者不能静默覆盖。
- Property Definition 使用 `BASE_ONLY | DERIVED_ONLY | DERIVED_WITH_BASE_OVERRIDE` 限制来源。
- 外部 Property 更新使用独立的 `Staged Source Record → Ingestion Action → Source Property Value / Base Property Revision` 流程。
- `ENTITY_CONFORMS_TO_TOPIC` 的 Active Base Support 与成功 Conformance Revision 一对一；Tenant、端点、Action Origin、Binding Revision 和 Template Version 必须完全一致，失败校验不进入事实图。
- Current Conformance 必须匹配查询时点的 Active TopicTemplateBinding；Template 升级后旧 Support 只保留历史并进入待迁移状态，新 Support 必须重新校验后由 Action 创建。

仍需确认：

- Entity 是否必须具有 `ENTITY_CONFORMS_TO_TOPIC` Connection，以及未分类 Entity 如何存在。
- MVP 是否只允许一个 `PRIMARY_SCHEMA` Topic。
- 是否支持不参与 Schema 合并的 Secondary Classification。
- 子 Topic 是否继承父 Topic 的 TopicTemplateBinding。
- Property Definition 的继承、覆盖、冲突、默认值和稳定 ID 规则。
- Template 升级时已有 Entity 的批量迁移编排、失败恢复、兼容窗口和 UI 状态表达。
- `OPEN / TYPED / STRICT` 对未知字段和错误字段的具体行为。
- Project 是否允许 Topic 的局部配置，以及哪些部分不可覆盖。
- Property Resolution Rule 的作用域、优先级、冲突和人工覆盖规则。
- Authorized Effective Property Projection 的选择、权限回退、冲突暴露、Freshness 和历史 `as_of` 语义。
- 同一个 Derived Property 是否严格限制一个 Active Producer，以及迁移 Producer 时的 Generation 切换规则。

完成标准：给定 Topic Domain、TopicTemplateBinding/Version 和 Entity Payload，系统可以确定性地判断其是否合法。

### 15.5 `BD-03`：Project Context 与权限传播

需要确认：

- Project 查询默认只包含直接 `ENTITY_IN_PROJECT` Connection，还是包含后代 Project 中的 Connection。
- 是否采用显式 `EXACT | INCLUDE_DESCENDANTS` Context Mode。
- 父子 Project 之间的 Entity、Connection 和权限继承规则。
- `PROJECT_USES_TOPIC` 是否只表示 Project 使用该 Topic；默认不自动加入 Topic 下全部 Entity。模板选择属于 Schema 配置，展示选择由 `BD-13` 的 View Binding 处理。
- Entity 属于多个 Project 时，Project-scoped Property 和局部 Connection 如何选择。
- 全局 Entity、`ENTITY_IN_PROJECT` Connection 和 Topic 的授权模型。
- 全文、向量、结构化查询和图扩展如何在召回前应用相同权限。
- 没有 Project Context 时允许执行哪些搜索和查询。
- Action 的 Project-scoped Base Effect 权限，以及 Calculation 的输入读取、派生输出和敏感级别传播规则。
- 同一 Entity 在不同 Project 下的 View 选择和数据裁剪规则。
- Domain/Definition Resource、Activation Binding 与 Project Context 的发现、读取、调用和执行权限如何组合。

完成标准：给定 Actor、Tenant、Project 和 Entity Domain，可以确定其可见 Property、Connection、Evidence、Definition、Calculation、Resolved View 和可执行 Action。

### 15.6 `BD-04`：Connection、Support、Claim 与 Evidence 状态模型

需要确认：

- Base/Derived Support 的 `active / stale / superseded / retracted` 生命周期状态转换。
- Authorized Connection Projection 的 `active / inactive / conflicted` 计算、权限过滤和缓存规则。
- Claim 的 `asserted / proposed / inferred / verified / rejected` 认知状态转换。
- 哪些来源和用户 Action 可以直接建立 active Base Support。
- 哪些业务 ConnectionType Definition Version 允许 Formula/Model/AI Calculation 直接物化 Derived Support。
- AI Derived Support 的默认查询可见性、Evidence 要求、置信度和信任过滤策略。
- Derived Support 晋升为 Base Support 时的 Action、审批和 Lineage 规则。
- 全局 Connection 与 Project-scoped Connection 的继承和可见性。
- `valid_time`、`observed_at` 和系统记录时间的区别。
- ConnectionType Definition 是否允许动态产生，以及如何逐步规范化、发布、激活和版本化。
- Connection Identity 引用稳定 Definition、Support 固定精确 ConnectionType Version 后，版本兼容、迁移和不兼容新 Definition 的规则。
- 已固定专用 Connection Registry Writer 与幂等 `connection_key` 边界；仍需确认 Key 的精确规范化、方向、并发建键、冲突处理和跨 Generation 稳定规则。
- Writer Origin、Claimant 和 Source Provenance 的组合与约束。
- 多个 Claim/Support 对同一 Connection 时如何合并 Evidence、置信度和状态。
- 冲突 Claim 是并存、降权、替代还是人工裁决。
- Evidence 删除、过期或权限变化后，Claim 与 Connection 如何失效。
- 同一关系的 Base Revision 与 Derived Generation 如何在权限过滤后聚合为 Authorized Connection Projection。
- Calculation 重算、撤销或失效时如何只移除其派生支持，不影响其他有效 Claim。

完成标准：任意 Connection 都可以回答“它有哪些 Base/Derived Support、谁或哪个 Calculation 在什么时间、根据什么 Evidence 声称它存在、每个 Support 是否有效，以及为什么当前 Projection 可见”；Connection Identity 本身不被错误标成单一 Base 或 Derived。

### 15.7 `BD-05`：Property、Entity、Dataset、Event 与 Observation 边界

需要确认：

- 一个对象何时只是记录、何时成为 Resource，以及成为 Domain 后何时应使用 Entity、Project 或 Topic 的确定性判断标准。
- Table/Dataset 注册为 Entity 后，原始记录保留在哪里、如何查询。
- 什么情况下将数据行映射为 Entity。
- 普通 Event 与具有独立业务意义的 Event Entity 如何区分。
- 高频指标值和遥测如何建模为 Observation 或时序数据。
- Base Property、Derived Property、Source Property Value、Calculation Result 与 Observation 的边界。
- Base Fact、Derived Fact、Source of Truth、Immutable System Ledger、Operational State/Artifact 和平台缓存之间的边界与优先级。
- Snapshot、增量同步、Freshness、过期和删除传播规则。
- 动态数据是否以及何时生成摘要、Embedding 或 Connection。
- 高频 Source/Observation 何时只保留在外部或时序系统，何时通过批量 Ingestion Action 进入 Manju Base Fact。
- 大型 Calculation Result 何时保存为 Dataset/Artifact，何时物化为 Property 或 Connection。

完成标准：任意输入或输出都可以明确落入 Resource/Domain/Definition、Base/Derived Property、Connection Support/Projection、Dataset、Event、Observation、Document、Evidence、System Ledger 或 Operational State/Artifact，并知道其唯一写入者和生命周期。

### 15.8 `BD-06`：Retrieval Contract

需要确认：

- 统一 `RetrieveRequest` 的 Actor、Tenant、Project、时间、Resource Type、Fact Policy 和查询参数。
- Resource、Document、Structured、Resource Graph、Evidence Graph、Realtime 和 GraphRAG Retriever 的调用条件。
- Domain Linking 的关键词、模糊匹配、向量、Topic、Project 与 Source 信号如何融合。
- Definition Discovery 如何组合 Purpose、Input/Output、Applicability、Activation、精确 Binding Traversal 和语义排序。
- 自然语言寻找“当前有权限执行的 Action/Calculation”时，`resource:discover/read`、调用/执行、Effect/Output Target 和二次授权的统一契约。
- 多 Retriever 的候选合并、重排、去重和冲突处理。
- Graph Expansion 的默认深度、节点和 Token 预算。
- 无 Project Context、无 Domain 命中、无适用 Definition 或数据过期时的降级行为。
- `BASE_ONLY | BASE_AND_CURRENT_DERIVED | DERIVED_ONLY` 等 Fact Policy 是否进入统一请求。
- 顶层 `RetrievalBundle` 中 `resource_hits`、`domain_evidence`、`definition_contexts`、`document_evidence`、Structured Result、Graph Path、Snapshot 与 Authorization Trace 的统一响应 Schema。
- `domain_evidence` 内 Effective Property、Base/Derived Provenance、Connection、Calculation Result、Generation、Freshness 和 Evidence 的子契约。
- 检索 Trace、来源引用、权限范围和版本信息。
- 召回率、延迟、成本和上下文长度目标。
- AI Calculation 如何固定它实际使用的 Retrieval/Evidence Bundle，以及派生事实或 Definition Version 失效后如何传播到索引。
- Resource Search Fragment 的权限粒度、安全 Definition Card、精确 Version Hydration 和源码/Secret 排除规则。
- Retrieval Response 与 Resolved View Model 的接口边界。

完成标准：相同权限和上下文下，同一个问题可以通过稳定接口返回可追溯的 Retrieval Bundle；寻找能力时可以证明候选来自哪个精确 Definition Version/Binding，寻找事实时可以复现 Evidence Bundle，二者都不会把搜索命中误当作授权或权威内容。

### 15.9 `BD-07`：AI Enrichment Protocol

需要确认：

- Domain/Definition Summary、Alias、Topic Hint、Connection Candidate 和 Community 的任务类型。
- AI 建议 Property Mapping 或 Resolution Rule 时的权限边界。
- 哪些 AI 输出只是 Operational Artifact，哪些必须作为 AI Calculation 的 Derived Fact。
- AI 建议被接受为 Topic、Schema、Identity 或 Base Connection Support 时如何生成独立 Action Request。
- Resource/Definition Version 新建、内容更新、Publication/Binding 变化、用户访问和定时任务的触发规则。
- 内容 Hash、幂等键、依赖关系和结果失效机制。
- Summary、Embedding、Keyword、Community 的输入 Fragment/Version/Policy Trace、授权范围与敏感度 taint 传播，以及禁止摘要扩大可见性的规则。
- Project 内 Top-K Connection 候选的生成算法和数量上限。
- 小模型优先、模型升级、人工复核和分层重试策略。
- Tenant、Project 和任务类型的预算、配额与优先级。
- 失败重试、死信、取消、重新生成和审计。
- 用户即时请求与后台慢速补全如何协调。
- AI Ephemeral View Spec/Draft Proposal 经校验后由 Action 创建持久化 Draft，再由发布 Action 形成 Published View 的流程。

完成标准：AI 不在 Domain/Definition 基础可发现性的关键路径上；每个 AI Artifact 或 Derived Fact 都可以追踪成本、输入、版本、状态和证据，并且不能绕过 Action/Calculation/View 各自的写入与权限边界。

### 15.10 `BD-08`：物理 Schema、模块和 API 边界

需要确认：

- PostgreSQL 表、主键、外键、唯一约束和索引。
- Tenant 字段、RLS 和资源 Policy Enforcement 的实现位置。
- Base/Derived/Ledger/Operational/Connection Registry Writer 的数据库 Role、表级约束和禁止旁路机制，两个受限 Fact Committer，以及独立 External Dispatch Ledger–Outbox Committer 的具体实现。
- Base Fact Revision 与 Current Projection 的表结构、Snapshot/Patch 策略和重建检查。
- Resource/Domain/Definition 根表、公共 Definition Version/Publication、类型化 Binding、Dependency/Reference、Activation Projection 和生命周期约束。
- Publication `valid_from/as_of`、Definition 内唯一单调 Event Sequence、Retire→Publish 复合 FK、定时边界调度和 Current/Activation/Resolution Epoch 失效机制。
- Publication Projection 的 Event Watermark、Next Boundary 读时保护，以及过期时同步重建或 Fail-Closed 的物理实现。
- Activation Anchor Tagged Union、Owner/Execution Tenant 复合约束，以及 Platform Definition 经 Tenant/Domain Binding 实例化后才能写 Tenant 数据的数据库边界。
- Action/Calculation Run 的 Execution Scope 与 Project、Principal、Input、Effect/Result 的复合 Tenant 约束，以及唯一 Kernel Bootstrap Effect 的数据库/API 边界。
- 共享 Content-addressed `artifact_blobs` 与 Calculation/View Artifact Instance 的独立身份、Owner/Origin/Contract、引用保留和垃圾回收约束。
- Entity、Property、Source Property Value、Resolution、Domain Connection Identity/Support、Claim、Evidence、Action Effect Outcome Event 和 Calculation Generation 的事务边界。
- Immutable Ledger、Durable Job Queue、Lease、Outbox/CDC 和 Audit 的独立 Schema 与保留策略。
- 模块化单体内部的 Domain Module 边界。
- 唯一权威对外 HTTP API（REST/SSE/Action/Calculation/View）、通过 HTTP 消费该 API 的 MCP 网关，以及内部 Worker Contract。
- Resource Search Card/Fragment、pgvector、全文索引、Connection/Resource Graph Projection 和对象存储的职责。
- Property 采用宽表、类型化 Value Table、JSONB、生成列或物化投影的选择标准。
- Connection Registry 的 `connection_key` 规范化与唯一约束、Base/Derived Support 分表或统一 Support 表加 XOR 约束的物理选择，以及 Authorized Current Projection 的刷新方式。
- Action Script Sandbox、Secret Handle、Capability Manifest 和外部 Effect Reconciliation 的实现边界。
- Calculation AST/DAG Runner、函数注册表、Lineage，以及 View Compiler/Component Registry、Publication Pin 和签名 Platform Fallback 的模块边界。
- Definition Dependency DAG、Calculation 隐式 Producer Graph、Publication/Activation Validator 和 Resource Capability Discovery 的模块边界。
- Derived Generation Committer 对 Output Binding Revision、Publish Sequence、Pointer CAS 和跨 Output Scope 原子发布的物理约束。
- `FOLLOW_CURRENT_COMPATIBLE` 的 Version Resolution Epoch/Resolved Version Projection、Publication 变更失效和 Epoch CAS 的物理约束。
- `FULL_REPLACE` Scope Set Hash、`DELTA` 操作 Manifest、Binding Revision 失效与旧 Scope 撤回的索引/事务实现。
- 数据迁移、Schema Version 和向后兼容策略。

完成标准：可以据此编写数据库 Migration、API Contract 和模块骨架，而不需要再次解释领域语义。

### 15.11 `BD-09`：GraphRAG 启用与演进条件

需要确认：

- 哪类真实查询需要社区级或全局 GraphRAG。
- `DOMAIN_EVIDENCE` 与可选 `RESOURCE_CAPABILITY` 两种 Snapshot Profile 的启用条件和隔离规则。
- Project Evidence Graph Snapshot 的 Domain 成员、权限、时间、Base/Derived Fact Policy、Generation 和版本语义。
- Resource Capability Snapshot 的 Definition Version、Publication/Activation、Binding Revision、Dependency Manifest、Policy Revision、安全内容与失效规则。
- Community、Summary 和 Report 的重建触发条件。
- 增量更新与全量重建的边界。
- 每 Tenant/Project 的索引成本和查询预算。
- GraphRAG Artifact 的可见性、过期和删除传播规则。
- GraphRAG Summary/Community 如何继承输入的最严格权限与最高敏感级，并在输入 Policy/Sensitivity 变化后失效。
- GraphRAG Operational Artifact 何时需要通过正式 Calculation 产出可查询业务事实。
- 何时从 PostgreSQL Connection 表演进到专用图数据库。
- GraphRAG 相对于普通 Hybrid Retrieval 的质量提升门槛。
- 为什么 Action/Calculation 主发现路径仍使用精确 Resource Graph Traversal，以及 GraphRAG 仅参与排序/解释的边界。

完成标准：只有在真实质量收益大于索引和维护成本时才启用 GraphRAG，并且能够随时重建或替换实现。

### 15.12 `BD-10`：MVP Scope 与验收标准

需要确认：

- README 中 `*` 与 `**` 标记的确切含义、优先级和交付阶段。
- MVP 必须支持与明确延后的能力。
- 一套包含员工、设备、Dataset、实时指标、停机事件和文档的参考数据集。
- 跨两个 Project 复用同一 Entity 的验证场景。
- Domain Linking、Definition Discovery、TopicTemplate/Property 校验、Source Property Resolution、Project-scoped Property、Project 权限、结构化查询、Connection 发现、Calculation 失效重算、View Resolution 和 Evidence 引用的端到端问题集。
- Resource/Domain 命中率、Definition 候选准确率、Evidence 准确率、权限泄漏为零、延迟和 AI 成本等验收指标。
- Action 执行前的权威状态确认和审计验证。
- 绕过 Action 直接修改 Base Fact、Calculation 越权写 Base Fact、View 泄露隐藏数据时均必须被拒绝的安全测试。
- 批量 Ingestion Action、Derived Generation 原子切换、AI 非确定性重算和 Derived-to-Base 晋升的验收场景。
- 并发新旧 Calculation Run 乱序完成、历史 `as_of` Run 不覆盖 Current，以及 Binding 升级后 Version Eligibility 的验收场景。
- `FOLLOW_CURRENT_COMPATIBLE` 在 Binding Revision 不变但 Current Published Version 改变时递增 Version Resolution Epoch、旧 Pointer 立即失效且旧 Run 无法提交为 Current 的验收场景。
- 未来生效 Publish/Retire 不提前改变 Current；到达 `valid_from` 时即使没有新写入也会更新 Current、Activation 与 Resolution Epoch，并可按历史 `as_of` 重放的验收场景。
- Scheduler 延迟时，Publication Watermark/Next Boundary Guard 会同步重建或拒绝执行，绝不继续运行已到期 Retire Version 的验收场景。
- 动态 Scope 从 A/B/C 缩为 A/B 时 C 被撤回、DELTA 显式删除，以及多 Scope CAS 任一冲突时零部分发布的验收场景。
- 同一 Entity 在两个 Project 中解析不同 View、展示不同 Project-scoped Property 且不改变身份的验证场景。
- Draft/Retired View 不参与当前 Binding 解析、历史 `view_as_of` 可重放旧 Publication、Platform Fallback 返回联合来源 Trace 的验证场景。
- Published View Artifact Instance/Blob 分离、Blob 内容寻址恢复、工具链/Hash 校验，以及 Publication Validator 拒绝错误 Origin/Blob 的验证场景。
- 同一 Connection 同时具有 Base/Derived Support，撤销派生 Generation 后基础关系仍可见的验证场景。
- Action 被拒绝、External Effect 部分失败、Receipt 与设备实际状态不一致时 Ledger、Outbox 和 Reconciliation 的验证场景。
- AI Ephemeral View Spec 不能绕过 Resolver/Hydrator 直接返回未授权数据的安全场景。
- 从自然语言定位 Domain，再发现适用且有权限 Action，冻结精确 Action Version/Binding，并在执行前拒绝过期授权的验收场景。
- 从一个 Derived Property 反查 CalculationOutputBinding、精确 Calculation Version、公式/模型与 Lineage，并验证“可读结果但无权检查公式”的场景。
- Published Library 无 Anchor 时可被授权检索但不可直接执行；Activation 不授予权限；Definition Dependency 循环必须在发布/激活时被拒绝。
- Domain Connection 与 Definition Binding/Dependency 在 Resource Graph 可联合查询，但只有前者进入 Evidence Graph 和 Support/Claim 流程。
- 一个 Active `ENTITY_CONFORMS_TO_TOPIC` Support 只能对应一个 `VALID` Conformance Revision；跨 Tenant、错端点、错 Binding/Template/Action Origin 或失败校验全部被拒绝的验收场景。
- TopicTemplateBinding 升级后旧 Conformance 不再进入 Current Schema Projection，Entity 显式显示待迁移，只有新模板重新验证成功后才恢复 Current Conformance 的验收场景。
- Domain/Tenant/Platform Anchor 非法字段组合、跨 Tenant Property/Dataset/Connection 物化，以及 Tenant-less Platform Binding 写 Tenant 数据均被拒绝；同一 Platform Definition 经 Tenant Binding 后可合法物化该 Tenant 数据的验收场景。
- Platform Run 携带 Tenant Project/Principal/Input、Tenant Run 混入其他 Tenant Input 均被拒绝；只有签名 Kernel `BOOTSTRAP_TENANT` Effect 能创建首个 Tenant 的验收场景。
- 两个 Tenant/两个 View Origin 产生相同内容时共享 Blob 但保持不同 Artifact Instance、Owner/Contract/Origin/Lineage，且无法凭 Blob ID 绕过授权的验收场景。
- Published Library ConnectionType 未对目标 Tenant Activation 时不能创建 Base/Derived Support；显式请求无当前 Context ViewBinding 的 View 只能检查、不能 Resolve/Hydrate 的验收场景。
- Binding 固定非 Current Published Version 时，能力发现必须使用对应 `definition_version_id` 的安全 Search Fragment，而不能被 Current Definition Card 误导。
- 无 Domain 的 Tenant/Platform Action 仍能被发现；未授权 Fragment 不进入语义 Top-K；AI Summary/Embedding/Community 不得泄露其敏感输入的验收场景。

完成标准：可以用固定数据和问题集判断每一阶段是否达到可交付状态，而不是只判断功能是否存在。

### 15.13 `BD-11`：Action 与 Base Fact Contract

已确认：

- Action 表达受控操作，可以只读采集或返回 Result；它是创建、修改、覆盖或撤回 Base Fact/Base Configuration，以及产生外部副作用的唯一领域入口。
- Calculation Result、System Ledger、缓存、索引和任务状态不需要包装成 Action。
- Action 是独立 Definition Resource；公共 Definition Version/Publication 与 Action Version Body、Run、Effect、Approval 和 Artifact 使用不同层级结构。
- ActionApplicabilityBinding 是 Activation/Applicability 的唯一权威来源；Published Library 可无 Anchor，但可调用 Entrypoint 必须具有 Domain/Tenant/Platform Anchor，且 Binding 不授予执行权限。
- Action Script 只使用受限只读代理，没有数据库、通用网络或原始设备写权限；它只能返回声明过且经过再次授权/校验的 Typed Effect。
- Base Effect 通过受限 Base Fact Committer 原子追加 Fact Revision、不可变 Effect Outcome Event 和 Outbox；Current Status 只是 Event Projection。External Effect 通过不可变 Dispatch Intent、Durable Outbox、Executor、Attempt/Receipt/Reconciliation Event 和 Operational Status Projection 执行。
- Action 同时校验调用权限与目标 Effect 权限，提交/派发前按当前 Policy 重新授权，并保留版本、授权快照、Before/After Revision 和回执。
- Action 能力发现必须经过 Domain Linking、有效 Binding Traversal、Definition 语义排序、Resource/Invoke/Effect 权限过滤和精确 Published Version Hydration；执行时重新授权。
- 高频数据接入使用一个 `BATCH_INGEST` Effect、Manifest 和 Item Offset 承载多条事实写入。
- 平台签名 Kernel Version 是唯一 Bootstrap 例外；Manju 本地 IAM 变化和后续 Definition 均回到 Action 边界。
- Base Fact 的权威历史是可完整重建的追加 Revision，单行结构只是带 `current_revision_id` 的 Current Projection。
- Action/Calculation Request、Run、Approval Decision、Effect/Dispatch Intent、Outcome/Event、Receipt 和 Audit 属于不可变 System Ledger；Status Projection 属于运行态，Outbox 不替代 Audit。
- Request/Run 的 Execution Scope 与 Project、Principal、Input、Effect/Result 必须形成同一 Platform/Tenant Tagged Union；创建首个 Tenant 只能使用签名 Kernel Manifest 明确声明的 Bootstrap Typed Effect。

仍需确认：

- MVP Typed Effect 的最小集合、版本兼容和组合规则。
- 单个 Action Run 内多条 Base Effect 的事务、并发控制和部分失败语义。
- Source Property Resolution 自动触发系统 Action 的授权、幂等和冲突处理方式。
- Action Request、Approval、Run、Effect 和外部 Receipt 的完整状态机。
- ActionApplicabilityBinding 的 Selector、Anchor、Version Compatibility、时间有效性、冲突、继承和撤回规则。
- Base Revision、Effect Outcome Event 和 Outbox 的受限 Composite Committer、数据库授权与故障注入协议。
- Kernel Bootstrap 签名、升级、恢复、Root Principal 初始化和防止自我扩权的具体协议。
- Script Sandbox 的语言、Artifact 签名、只读代理、Secret Handle、文件和资源限制。
- 外部 Effect 的 Outbox、重试、超时、取消、补偿和 Reconciliation 契约。
- 长时间工作流、定时 Action、人工任务和子 Action 的编排边界。
- `PROMOTE_DERIVED_FACT` 的复制、引用、有效时间、审批和撤销语义。
- Action Run、输入、敏感数据、日志和外部回执的保留策略。
- 法定数据清除与不可变 Revision/Ledger 之间的合规处理。

完成标准：给定 Actor、Action Version、输入和目标 Context，系统能够在执行前确定允许的 Effect，在执行后证明每项基础事实和外部变化由谁、依据哪个版本、通过何种授权产生，并能安全处理重试和部分外部失败。

### 15.14 `BD-12`：Calculation 与 Derived Fact Contract

已确认：

- Calculation 是独立 Definition Resource，是版本化、声明式、无基础事实和外部世界副作用的派生规则。
- Calculation Engine 可以直接写入 Definition 声明的 Derived Property、Derived Business Connection Support 和 Result Artifact，不需要 Action 发布。
- Calculation 不能修改 Canonical Entity、Base Property、Source Binding、权限、Schema、系统结构 Connection 或外部系统。
- 派生事实必须记录 Version、Run、实际输入/Snapshot、Generation、Lineage、`as_of`、重现等级、Rebuildability 和 Freshness，并支持失效与异步重算。
- 一次成功 Run 产生一个完整 Generation 和多个不可变 Result Item；全部 Output Scope 作为一个 Generation 原子发布，Current Pointer 以稳定 Output Binding 为键并通过单调 Sequence/CAS 防止旧 Run 覆盖新结果。
- Output Binding 明确选择固定精确 Version 或跟随当前兼容 Published Version；Run 冻结 Binding Revision、Version Resolution Epoch 和实际 Version，历史/Snapshot Run 不切换 Current。
- Output Binding 是 Producer、Target 和 Version Policy 的唯一映射源；Current Pointer 保存 Binding Revision、Epoch 与 resolved Version，并在 Binding Revision 或兼容解析 Epoch 变化后立即失效。
- Output Binding 的 Property、Dataset 和实际 Connection Domain 目标必须与执行 Tenant 一致；Platform Calculation 若写 Tenant 数据，必须先通过该 Tenant 的 Domain/Tenant Binding 实例化。
- Result Artifact 固定 Owner Scope/Tenant 并继承 Run Execution Scope；Property 物化校验 Entity Current Conformance，ConnectionType 物化校验目标 Tenant Activation。
- Artifact Instance 与 Content-addressed Blob 分离；相同字节可去重复用，但 Owner、Contract、Lineage 和权限不能随 Blob 合并。
- Published Calculation 可以作为无 Anchor Library 被引用；可执行/物化 Entrypoint 必须通过 Output/Execution Binding 锚定 Domain/Tenant/Platform。
- Definition Dependency 必须固定精确 Version，并与 Input Selector、Producer Ownership、Output Binding 共同构成无环 Producer Graph。
- 单值 Derived Property 在每个实际 Scope 只有一个 Producer Ownership；ConnectionType 可以由多个 Calculation Binding 生成独立 Support。
- Scope Operation 只存在于 Run Output Scope Manifest；Committer 强制 Property/Connection/Artifact 的实际目标及 Scope 与冻结 Binding 一致。
- Run 在每个 Output Scope 冻结预期 Pointer；`FULL_REPLACE` 使用 Current/Result Scope Set Hash 撤回消失 Scope，`DELTA` 显式声明 Upsert/Retract。
- 动态 Current 与固定 Snapshot/历史 `as_of` 使用不同失效规则；Freshness 属于 Materialization，不属于不可变 Result Item。
- Retrieval/GraphRAG 输入必须固定 Snapshot，且禁止读取自身 Current Output 形成隐式反馈环。
- Formula、Model、AI 和 Hybrid 使用不同的执行与重现策略；AI 重算不保证得到完全相同的结论。
- Derived Fact 晋升为 Base Fact 必须使用 Action。

仍需确认：

- Calculation DSL 的类型、单位、币种、数组、空值、错误和时间窗口语义。
- Excel/LaTeX 编辑形式到安全 AST/DAG 的编译、函数注册表与版本兼容规则。
- 输入 Selector、Project 成员集合、Snapshot、`as_of` 和动态依赖的精确语义。
- Active Producer 唯一约束、Output Binding Revision/Version Resolution Epoch 迁移，以及迁移期间无 Current 结果的查询语义。
- Output Binding 的兼容契约、Publish Sequence 分配、取消/重试和多 Binding 同 Run 的失败语义。
- Derived Connection Support 的允许类型、Result/Claim 引用、物化、去重、Support 聚合和默认查询策略。
- Run、Generation、Result Item、Materialization Freshness、Rebuildability、失效传播、重算失败和 Current Pointer 状态机。
- 公共 Definition Dependency 与 Calculation Input/Output 形成的显式/隐式 DAG、单 Definition 内迭代/收敛模型和级联重算预算。
- AI 模型、Prompt、Tool、Retrieval/Evidence Bundle、置信度、Token 和成本的保留策略。
- 输入权限、结果敏感级别、Service Principal、数据外发和 Declassification Policy。
- 大型 Result 选择 Property、Connection Support、预声明 Dataset Entity、Result Dataset Artifact 或后续 Canonical Entity 晋升的边界。
- 确定性缓存、幂等键、调度、按需执行和高成本 Calculation 的触发策略。

完成标准：给定 Calculation Version、Actor、Context 和一组有版本输入，系统能够说明允许读取什么、产生何种派生事实、写到哪里、如何追溯、何时失效、能否精确重现，以及删除后如何重建。

### 15.15 `BD-13`：View Definition 与 Resolution Contract

已确认：

- View 是独立 Definition Resource，是版本化、声明式的 Presentation Definition；每个需要呈现的 Domain 必须能解析出 View，但不内嵌 UI 规格。
- 一个 View Definition 对应单一 Surface；Published View Version 的 Source Spec 不可原地修改，并永久固定精确 Compiled Artifact Instance、Content-addressed Blob、Compiler、Component Registry 和 Hash。Blob 丢失时只能恢复同一 Blob ID/Hash。
- Tenant View Binding 是结合 Domain、Topic、Project、Tenant Anchor 和 Surface 的类型化呈现配置；Platform Anchor 使用签名 Fallback Release。二者都不是 Evidence Graph 的 Connection。
- View 可以引用 Property、Connection、精确/兼容 Action/Calculation Version、输出 Selector 和允许组件，但不能包含任意前端代码、SQL 或业务计算。
- View Definition 自身需要使用权限；View 永远不授予数据、Action 或 Calculation 权限，后端先裁剪 Spec 和数据，执行入口再独立授权。
- AI 只能生成受限 Ephemeral View Spec 或 Draft Proposal，Resolved View Model 由 Resolver/Hydrator 生成；持久化 Draft、保存、共享和发布 View 必须通过 Action。
- Binding 固定精确 `view_version_id`；Definition 的 Current Published Pointer 只用于设计发现或在已有有效 Binding 候选内辅助显式选择，不能激活 Library。
- 显式 View 选择也必须命中当前 Domain/Tenant/Project/Surface Context 的有效 Binding；无 Binding 的 Published View 只能检查和复用，不能 Resolve/Hydrate。
- 每个受支持 Surface 都必须具有不属于业务 Tenant、经过签名验证的 Platform Kernel Fallback Artifact。
- Binding 只能激活到有效 Published Version；Draft/仅编译成功/当前已 Retired Version 不参与当前解析，历史解析按 Publication/Binding Revision 重放。
- View Resolution 分离 `data_as_of` 与 `view_as_of`，Current Pointer 仅用于当前 View 配置。
- Resolved View Origin 是 `TENANT_VIEW` 与 `PLATFORM_KERNEL` 的联合类型，不强迫平台 Fallback 伪造 Tenant View Version。
- View Definition Card 可用于发现、解释和复用，但“某 Domain 当前如何显示”的权威答案只能来自 View Resolver、Publication 与 Binding，而不是 RAG 摘要。

仍需确认：

- MVP 支持的 `CARD | DETAIL | LIST_ITEM | TABLE | GRAPH_NODE | DASHBOARD` Surface 和组件集合。
- Binding 优先级、Tenant 默认与 Platform Fallback、Project/Topic 继承和显式 View 选择规则。
- 多 Topic Entity 出现后由哪个 TopicTemplate/Binding 决定默认 View。
- View Version 与 TopicTemplate Version 的 Compatibility Contract 和发布校验。
- Action/Calculation 精确版本、兼容范围、Result Selector 和实际解析版本的审计规则。
- View DSL 的纯展示表达式、格式化、显隐、查询预算和嵌套组件边界。
- Resolved View Request/Response、联合 Origin、双 `as_of`、Binding Trace、ETag、数据 Revision 和 Hydration Contract。
- Source Spec、Compiler Version、Component Registry Version、Compiled Artifact、Publication Pin/Event 和发布失败的状态机。
- View 缓存如何纳入 Actor、Policy Revision、Project、Entity、View Version、`data_as_of`、`view_as_of`、Calculation Generation 和数据版本。
- View Preference 与共享 View 的边界，以及 Preference 是否需要跨设备同步。
- Ephemeral View Spec 的 TTL、签名、校验、审计，以及由 Action 保存为 Draft 和发布的流程。
- Action 表单 Schema 与 View Layout、Calculation 刷新入口和高成本结果展示规则。

完成标准：给定 Actor、Tenant、Domain、Project Context、Surface、`data_as_of` 和 `view_as_of`，系统能够确定性解析到有权限且兼容的 `TENANT_VIEW`（精确 Published Version、Publication、固定 Artifact）或 `PLATFORM_KERNEL`（Kernel Bundle、固定 Artifact），并解析精确 Action/Calculation Version，返回经过 Spec/数据裁剪、不可直接修改事实、可审计且不泄露无权信息的 Resolved View Model。

### 15.16 更新规则

后续逐条解决问题时遵循以下流程：

1. 将对应问题状态改为 `讨论中`。
2. 记录候选方案、取舍和反例。
3. 确认后把结论写入前面的正式设计章节，而不是只保留在本工作队列中。
4. 将已关闭的问题状态改为 `已确认`，保留尚未解决的子问题。
5. 实现并验证后再改为 `已实现`。

当前 `BD-00`、`BD-01`、`BD-02`、`BD-04`、`BD-11`、`BD-12` 和 `BD-13` 处于讨论中；其已确认基础原则已经写入正式章节，剩余问题确认后再标记为 `已确认`。
