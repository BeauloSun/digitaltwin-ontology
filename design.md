# Manju：AI 原生通用对象图谱系统设计文档

> 文档目的：沉淀当前系统设计共识，方便后续实时查找、确认、更新，并作为 Codex / 工程实现的参考基线。

- 当前版本：v0.4
- 更新时间：2026-07-02
- 状态：设计草案 / 可持续更新
- 推荐阅读顺序：先读 `1. 系统定位`、`2. 核心原则`、`5.7 Context-first Graph 与上下文核心节点设计`、`6. 模块划分`、`10. MVP 范围`、`11. Codex 实现约束`、`15. 版本与商业模式`、`16. 可执行 Action 与插件运行时`、`17. Derivation / Calculation Engine 与派生事实设计`

---

## 目录

1. [系统定位](#1-系统定位)
2. [核心设计原则](#2-核心设计原则)
3. [总体架构](#3-总体架构)
4. [核心概念模型](#4-核心概念模型)
5. [Topic / Subtype / Capability / Taxonomy 设计](#5-topic--subtype--capability--taxonomy-设计)
6. [模块划分](#6-模块划分)
7. [读写路径](#7-读写路径)
8. [数据存储方案](#8-数据存储方案)
9. [AI / MCP 接入设计](#9-ai--mcp-接入设计)
10. [MVP 范围](#10-mvp-范围)
11. [Codex 实现约束](#11-codex-实现约束)
12. [推荐工程目录结构](#12-推荐工程目录结构)
13. [测试场景](#13-测试场景)
14. [非目标](#14-非目标)
15. [版本与商业模式](#15-版本与商业模式)
16. [可执行 Action 与插件运行时](#16-可执行-action-与插件运行时)
17. [Derivation / Calculation Engine 与派生事实设计](#17-derivation--calculation-engine-与派生事实设计)
18. [待确认问题](#18-待确认问题)
19. [术语表](#19-术语表)
20. [变更记录](#20-变更记录)

---

# 1. 系统定位

我们要构建的不是传统 CRM、ERP、OA、任务管理系统，也不是一个简单的多维表格系统，而是一个：

> **AI 原生、可自定义、可执行、可信、可计算、可扩展的通用对象图谱运行平台。**

系统核心目标是用统一的对象、属性、关系、资源、事件、动作、流程、规范、计算和可信事件模型，把个人、团队和企业中的信息与能力连接成一个可被人和 AI 理解、搜索、分析和操作的业务 / 生活 / 设备网络。

因此 Manju 应同时支持两种产品形态：

```text
Personal / Community Edition：本地优先、开发者友好、最大化自由扩展
Enterprise Edition：权限感知、治理受控、可信审计、合规可落地
```

两者应共享同一个对象图谱内核，但采用不同的安全策略、运行时策略和商业模块。

## 1.1 需要解决的问题

### 1.1.1 大企业系统混乱

企业中大量信息分散在不同系统里：

```text
客户在 CRM
合同在 ERP
发票在财务系统
任务在项目管理系统
文件在网盘
代码在 GitHub / GitLab
会议纪要在飞书 / Notion / Confluence
审批在 OA
员工信息在 HR 系统
客服记录在工单系统
```

这些系统各自合理，但整体缺少统一语义层，导致：

```text
信息孤岛
上下文断裂
跨系统查找困难
业务关系不可见
AI 难以理解企业全貌
```

### 1.1.2 企业领域复杂，需要高度通用和可扩展

不同企业、行业、部门的业务对象差异很大。

```text
制造业：物料、BOM、设备、产线、质检、供应商
软件公司：客户、项目、代码仓、issue、版本、客服工单
律所：客户、案件、证据、合同、律师、法院
咨询公司：客户、项目、交付物、顾问、会议纪要
医院：患者、医生、病历、检查、药品、床位
```

系统不能靠预设固定模块解决，而需要更底层的通用原语。

### 1.1.3 AI 接入需要可理解、可遍历、可执行的上下文

传统企业系统对 AI 不友好，因为业务语义分散在数据库表、后端逻辑、前端页面和员工经验里。

本系统希望让 AI 能够：

```text
查找对象
理解对象
沿关系探索上下文
调用业务动作
解释计算结果
做微观对象分析
做宏观经营分析
```

企业版的最终目标是企业提效，而不仅仅是 AI 问答。

### 1.1.4 个人、开发者和设备场景也需要可自定义系统

如果 `Topic`、`Connection`、`Action`、`Workflow` 都可以自定义，那么系统不应只局限于企业管理。个人用户、开发者和极客也可以用同一套对象图谱模型搭建自己的系统，例如：

```text
智能家居控制
NAS 自动化
个人知识管理
个人 CRM
家庭资产管理
本地 AI Agent
开发者工作流
实验室设备管理
机械设备 / IoT 控制
```

这意味着系统可以从“企业对象图谱系统”升级为“通用对象图谱运行平台”。企业版强调信任和治理，个人版强调自由和创造力。

---

# 2. 核心设计原则

## 2.1 业务对象不是硬编码模块，而是 Topic 配置

系统底层不应该写死：

```text
客户模块
员工模块
任务模块
合同模块
项目模块
```

这些都应该是通过 Topic Registry 注册出来的业务对象类型。

例如：

```text
Topic: Customer
Topic: Employee
Topic: Task
Topic: Project
Topic: Contract
```

系统底层只实现通用能力：

```text
Topic
Entity
Property
Connection
Action
Workflow
Governance
Policy
Calculation
TrustEvent
ResourceBinding
```

## 2.2 Topic 是类别，Entity 是具体对象

```text
Topic = 对象类别 / 类型 / 语义协议
Entity = Topic 下的具体对象
```

例如：

```text
Topic: Employee
Entity: Employee:张三
Entity: Employee:李四

Topic: Customer
Entity: Customer:Acme
Entity: Customer:Toyota

Topic: Task
Entity: Task:T-1024
```

Topic 定义“允许什么”，Entity 承载“实际有什么”。

## 2.3 定义和值必须分离

所有东西都要区分定义层和实例层。

```text
PropertyDefinition != PropertyValue
ConnectionType != ConnectionEdge
ActionDefinition != ActionExecution
WorkflowDefinition != WorkflowInstance
ViewDefinition != ViewState
CalculationDefinition != CalculationRun
```

例如：

```text
PropertyDefinition:
  prop.customer.name

PropertyValue:
  Customer:Acme.name = "Acme"
```

```text
ConnectionType:
  Customer --HAS_PROJECT--> Project

ConnectionEdge:
  Customer:Acme --HAS_PROJECT--> Project:ERP重构
```

## 2.4 正式关系必须强类型，自然语言关系只能作为候选

正式图谱中的 connection 必须使用受治理的 `ConnectionType`。

不允许正式关系直接使用自由文本，例如：

```text
Acme 和 ERP 项目有关系
```

这种自然语言关系可以进入候选层：

```text
ConnectionDraft
SuggestedConnection
ProposedConnectionType
```

然后由 AI 或人映射为正式关系：

```text
Customer:Acme --HAS_PROJECT--> Project:ERP重构
```

## 2.5 流程不嵌死在 Task 中，而是独立 Workflow

Task 是工作单元，Workflow 是流程规范。

Task 可以引用 Workflow，但 Workflow 不应该只是 Task 的普通 property。

正确模型：

```text
Task:T-1024 --PART_OF_WORKFLOW--> WorkflowInstance:WF-001
WorkflowInstance:WF-001 --USES_DEFINITION--> WorkflowDefinition:BugFixWorkflow
```

## 2.6 状态变化必须通过 Action，而不是直接改字段

不要让用户直接把：

```text
Task.status = completed
```

而应该执行：

```text
complete_task(task_id)
```

Action 内部负责：

```text
检查权限
检查规范
检查流程状态
检查证据
生成 TrustEvent
更新状态
触发投影更新
```

原则：

```text
status 是结果
action 是路径
workflow 是规则
trust event 是证据
```

## 2.7 所有写操作必须经过 Trust Operation Gateway

任何修改都不能直接写数据库。

所有写操作必须经过统一可信操作入口：

```text
Trust Operation Gateway
```

包括：

```text
创建 Entity
修改 Property
创建 Connection
删除 Connection
绑定 Resource
执行 Action
推进 Workflow
执行 Calculation
AI 建议写入
权限变更
外部系统同步
```

Trust Gateway 负责：

```text
身份记录
权限校验
规范校验
操作签名
before / after hash
append-only event log
hash chain
审计记录
```

## 2.8 Action 改变事实，Derivation / Calculation 推导事实

系统中的值不都来自同一种路径。必须区分：

```text
人工事实 / 操作事实：由 Action 改变
外部事实：由 Connector / Sync Action 写入
派生事实：由 Derivation / Calculation Engine 推导
AI 推断事实：由 AI Inference Calculation 生成，并带证据与置信度
```

因此，原则应从“所有改值都经过 Calculation Engine”修正为：

```text
所有人工事实、流程状态、操作性事实必须经过 Action。
所有派生事实必须经过 Derivation / Calculation Engine。
```

例如：

```text
update_customer_owner
complete_task
update_task_progress
change_project_status
set_invoice_paid
```

这些是 Action，因为它们表达的是用户、AI、系统或外部事件主动改变事实或状态。

而：

```text
客户健康分
项目风险分
员工负载率
合同毛利率
发票逾期天数
项目自动计算进度
```

这些是派生事实，应由 Derivation / Calculation Engine 生成。

关键边界：

```text
Action = Command / Side Effects / State Change
Calculation = Derivation / Lineage / Reproducible Output
```

二者底层可以共享插件运行时、沙箱、版本管理和执行日志，但语义、权限、副作用和审计模型必须不同。

## 2.9 规范不是重或轻二选一，而是分级治理

系统需要支持从轻规范到强合规的渐进式治理。

规范等级：

```text
Level 0: 自由记录
Level 1: 建议规范
Level 2: 软校验
Level 3: 阶段性强制
Level 4: 硬性规范
Level 5: 合规 / 认证规范
```

普通任务可以轻规范，合规任务必须强规范。

## 2.10 Topic 和 Entity 应该支持 O(1) 寻址

系统需要两个核心 Registry：

```text
Topic Registry:
  topic_id -> TopicDescriptor

Entity Registry:
  entity_id -> EntityPointer
```

目标是：

```text
resolveTopic(topic_id) = O(1)
resolveEntity(entity_id) = O(1)
```

但不要承诺所有查询都是 O(1)。

复杂查询例如：

```text
多跳图遍历
全文搜索
向量搜索
聚合计算
AI 上下文总结
```

依赖索引、投影和数据规模。

## 2.11 逻辑上可以分层，寻址上保持扁平

Topic 内部可以有 subtype 树、分类树、部门树，但底层寻址不能依赖树状路径。

正确方式：

```text
entity.employee.zhangsan
```

不推荐：

```text
/employee/fulltime/engineer/backend/zhangsan
```

树用于：

```text
分类
导航
继承
展示
报表
```

ID 用于：

```text
稳定寻址
权限判断
关系连接
AI 调用
系统索引
```

## 2.12 同一内核，两种安全模式

个人免费版和企业收费版不应是两套完全不同的系统，而应是：

```text
Shared Object Kernel
+ EditionProfile
+ RuntimePolicyProfile
+ 不同默认模块与默认安全策略
```

个人版可以偏向自由、开放、本地执行；企业版必须偏向治理、权限、审计、可信和合规。

核心原则：

```text
个人版卖自由
企业版卖信任
```

## 2.13 Action 可以绑定代码，但必须分离语义和实现

Action 不应简单等于“执行某个代码文件”。应拆成：

```text
ActionDefinition：动作的业务语义
ActionHandler：动作的执行实现
```

例如：

```text
action.machine.start
  -> handler.opcua.machine_start_v1
```

这样系统可以保持业务语义稳定，同时允许不同版本、不同运行时、不同安全等级的执行实现。

## 2.14 Personal 允许显式 Unsafe Local Mode，Enterprise 必须受治理

个人版可以允许开发者在本地显式开启 Developer Mode，并执行本地脚本、命令或程序，用于智能家居、NAS、个人自动化等场景。

但企业版默认不应允许任意代码执行，只允许经过审批、签名、沙箱化、权限声明和审计的 `ActionHandler`。

## 2.15 Event 应成为一等公民

之前的 `TrustEvent` 主要用于可信审计。但如果系统要支持设备、自动化和个人场景，还需要普通业务事件 / 运行事件：

```text
Property = 状态
Connection = 关系
Action = 能力
Event = 发生了什么
TrustEvent = 可审计的正式修改证据
```

例如：

```text
device.temperature_changed
machine.alarm_triggered
task.due_soon
file.uploaded
customer.risk_changed
repository.pushed
```

Event 是 Automation / Flow 的触发源。

---

## 2.16 Context-first Graph：先接入上下文核心，再补充强语义边

系统不应要求新增 Entity 时连接所有可能相关节点，否则 connection 会快速膨胀、产生噪声，并降低 AI 检索效率。

正确原则是：

```text
新增 Entity 时，优先连接一个或少数几个 Context Hub
直接 Entity-to-Entity 连接只用于表达高价值、强语义、强因果、强依赖关系
```

也就是说：

```text
Context Edge：负责让 Entity 成为某个局部网络的一部分
Semantic Edge：负责表达明确业务含义
Operational Edge：负责表达流程、动作、事件产物
Inferred Edge：负责系统推断或临时投影，不一定进入正式图谱
```

不推荐让所有节点互相建立大量 `RELATED_TO`；也不推荐只保留一个全局超级父节点。更好的方式是用多个局部 Context Hub，例如：

```text
Project
Customer
Contract
Case
Machine
Incident
Workspace
Home
NAS
```

Context Hub 本质上仍然是 Entity，只是具备 `ContextHubCapability`。它不是传统树状结构里的唯一父节点，而是图谱中的上下文锚点。一个 Entity 可以属于多个 ContextScope。

## 2.17 Derivation 可以借助 AI 创作，但正式计算必须可治理

AI 可以帮助用户生成、解释、测试和优化计算规则，但 AI 不应每次即兴生成正式指标。

推荐流程：

```text
用户描述业务目标
  ↓
AI 读取 Topic / Entity / Property / Connection / 样例数据
  ↓
AI 生成 CalculationDraft
  ↓
系统做类型检查、权限检查、依赖检查、样例试算
  ↓
用户或管理员审批
  ↓
发布为正式 CalculationDefinition
  ↓
Derivation / Calculation Engine 执行并记录血缘
```

LaTeX 可以用于公式展示和沟通，但执行层应使用 DSL / AST / 受限表达式，以便类型检查、权限检查、依赖分析、版本化、测试和历史重算。

```text
displayFormula = LaTeX，用于人和 AI 理解
executableFormula = DSL / AST，用于系统执行
```


# 3. 总体架构

系统可以分成五个大层：

```text
┌──────────────────────────────────────────────┐
│  5. 应用与 AI 层                              │
│  App Builder / View / AI / MCP / Copilot      │
└──────────────────────────────────────────────┘
                       ↓
┌──────────────────────────────────────────────┐
│  4. 语义控制层                                │
│  Registry / Governance / Workflow / Calc      │
└──────────────────────────────────────────────┘
                       ↓
┌──────────────────────────────────────────────┐
│  3. 可信操作层                                │
│  Trust Gateway / Event Log / Audit            │
└──────────────────────────────────────────────┘
                       ↓
┌──────────────────────────────────────────────┐
│  2. 数据与索引层                              │
│  MongoDB / Graph Projection / Search / Vector │
└──────────────────────────────────────────────┘
                       ↓
┌──────────────────────────────────────────────┐
│  1. 外部资源与集成层                          │
│  CRM / ERP / Git / Object Storage / SaaS      │
└──────────────────────────────────────────────┘
```

## 3.1 Control Plane 与 Data Plane

### Control Plane：控制平面

负责系统语义、治理和寻址。

包括：

```text
Topic Registry
Entity Registry
Property Registry
ConnectionType Registry
Action Registry
View Registry
Calculation Registry
Policy Registry
SchemaProfile Registry
Trust Operation Gateway
MCP Registry
```

控制平面回答：

```text
这个对象是什么？
它在哪里？
它能做什么？
它有哪些规则？
谁可以访问？
AI 如何调用？
```

### Data Plane：数据平面

负责具体数据存储、索引和计算结果。

包括：

```text
MongoDB
图数据库投影
搜索引擎投影
向量数据库投影
事件日志
计算结果存储
外部系统连接器
代码仓
对象存储
BI 系统
```

数据平面回答：

```text
具体数据是什么？
关系有哪些？
文件在哪里？
搜索结果是什么？
计算结果是什么？
事件历史是什么？
```

## 3.2 Mermaid 总览图

```mermaid
flowchart TD
  User[User / Admin / AI Agent] --> Gateway[API / MCP Gateway]
  Gateway --> Policy[Policy Engine]
  Gateway --> Search[Search & Context Retrieval]
  Gateway --> Action[Action Engine]

  Action --> Governance[Governance Engine]
  Governance --> Workflow[Workflow Engine]
  Workflow --> Trust[Trust Operation Gateway]
  Trust --> EventLog[Append-only Trust Event Log]

  EventLog --> Projection[Projection / Read Models]
  EventLog --> EntityRuntime[Entity Runtime]
  EventLog --> Graph[Graph / Connection Projection]
  EventLog --> SearchIndex[Search / Vector Projection]

  Registry[Registry Core] --> Gateway
  Registry --> Action
  Registry --> Governance
  Registry --> Workflow
  Registry --> Calc[Calculation Engine]

  Calc --> Trust
  Calc --> Projection

  Resource[Resource Binding] --> External[External Systems / Files / Git / SaaS]
  EntityRuntime --> Mongo[(MongoDB Operational Store)]
  EventLog --> Mongo
  Projection --> Mongo
```

---

# 4. 核心概念模型

## 4.1 TopicDescriptor

Topic 是对象类别定义。

```ts
type ID = string;

interface TopicDescriptor {
  id: ID;                       // topic.customer
  name: string;                 // Customer
  displayName: string;          // 客户
  description?: string;

  schemaVersion: string;

  corePropertyIds: ID[];
  optionalPropertyIds: ID[];

  allowedConnectionTypeIds: ID[];
  allowedActionIds: ID[];
  allowedViewIds: ID[];
  allowedCalculationIds: ID[];

  subtypeIds: ID[];
  capabilityIds: ID[];
  taxonomyIds: ID[];

  defaultGovernanceProfileId?: ID;
  defaultPolicyId?: ID;

  storageMapping?: StorageMapping;
  indexMapping?: IndexMapping;

  aiDescription?: string;
  mcpResourceUri?: string;
}
```

## 4.2 EntityPointer

EntityPointer 用于 O(1) 寻址。

```ts
interface EntityPointer {
  entityId: ID;
  topicId: ID;
  shardId?: string;
  primaryStore?: string;
  graphNodeId?: string;
  searchDocumentId?: string;
  vectorIndexId?: string;
  permissionScopeId?: ID;
  eventStreamId: ID;
  schemaProfileId: ID;
}
```

## 4.3 EntityEnvelope

Entity 是具体对象。

```ts
interface EntityEnvelope {
  id: ID;                       // entity.customer.acme
  topicId: ID;                  // topic.customer

  title: string;
  status: string;

  subtypeIds: ID[];
  capabilityIds: ID[];
  taxonomyIds: ID[];

  // 可选的上下文归属缓存；正式归属仍应由 Context Edge / ContextMembership 表达
  primaryContextScopeId?: ID;
  contextScopeIds?: ID[];

  schemaProfileId: ID;

  ownerId?: ID;
  permissionScopeId?: ID;

  propertyValuePointer?: string;
  connectionIndexPointer?: string;
  resourceBindingPointer?: string;
  eventStreamId: ID;

  currentVersion: number;

  createdAt: string;
  updatedAt: string;
  createdBy: ID;
}
```

## 4.4 PropertyDefinition

```ts
interface PropertyDefinition {
  id: ID;                       // prop.customer.name
  topicId: ID;

  key: string;                  // name
  displayName: string;          // 客户名称
  description?: string;

  dataType:
    | "string"
    | "number"
    | "boolean"
    | "date"
    | "datetime"
    | "money"
    | "enum"
    | "json"
    | "entity_ref"
    | "calculated";

  requiredOnCreate?: boolean;
  requiredForActions?: ID[];
  requiredForStatuses?: string[];

  validationMode: "none" | "warning" | "block";
  validationRule?: string;

  indexed?: boolean;
  searchable?: boolean;
  aiVisible?: boolean;

  governanceLevel?: number;
  policyId?: ID;
}
```

## 4.5 PropertyValue

PropertyValue 需要表达“值是什么”，也需要表达“这个值为什么存在”。

```ts
type FactKind =
  | "manual_fact"          // 人工录入事实
  | "action_fact"          // Action 产生的事实，例如状态推进
  | "external_fact"        // 外部系统同步事实
  | "calculated_fact"      // 确定性计算派生事实
  | "ai_inferred_fact"     // AI 推断派生事实
  | "override_fact"        // 人工覆盖派生值
  | "certified_fact";      // 认证事实

interface PropertyValue {
  entityId: ID;
  propertyId: ID;

  value: unknown;

  source:
    | "manual"
    | "action"
    | "external_sync"
    | "calculation"
    | "ai_inferred"
    | "human_verified"
    | "override"
    | "certified";

  factKind?: FactKind;
  confidence?: number;

  calculationId?: ID;
  formulaVersion?: string;
  trustEventId?: ID;

  createdAt: string;
  updatedAt: string;
  createdBy: ID;
}
```

## 4.6 ConnectionType

正式关系类型。

```ts
interface ConnectionType {
  id: ID;                       // rel.customer.has_project

  name: string;                 // HAS_PROJECT
  displayName: string;          // 客户拥有项目
  description?: string;

  category: "context" | "semantic" | "operational" | "inferred";

  // 允许使用 "*" 表达泛型关系，例如任意 Entity --IN_CONTEXT--> 任意 Context Hub
  sourceTopicId: ID | "*";
  targetTopicId: ID | "*";

  direction: "directed" | "undirected";

  cardinality?:
    | "one_to_one"
    | "one_to_many"
    | "many_to_one"
    | "many_to_many";

  allowedPropertyIds?: ID[];

  synonyms?: string[];
  examples?: string[];

  governanceLevel?: number;
  policyId?: ID;

  status: "draft" | "active" | "deprecated";
}
```

## 4.7 ConnectionEdge

具体关系实例。

```ts
interface ConnectionEdge {
  id: ID;

  sourceEntityId: ID;
  connectionTypeId: ID;
  targetEntityId: ID;

  properties?: Record<string, unknown>;

  state:
    | "draft"
    | "suggested"
    | "verified"
    | "certified"
    | "deprecated";

  source:
    | "manual"
    | "external_sync"
    | "ai_suggested"
    | "system_generated";

  confidence?: number;
  evidenceEntityIds?: ID[];

  validFrom?: string;
  validTo?: string;

  trustEventId?: ID;

  createdAt: string;
  createdBy: ID;
}
```

## 4.8 ConnectionDraft

自然语言候选关系。

```ts
interface ConnectionDraft {
  id: ID;

  sourceEntityId: ID;
  targetEntityId: ID;

  naturalLanguageRelation: string;

  suggestedConnectionTypeId?: ID;
  confidence?: number;

  status:
    | "pending_review"
    | "accepted"
    | "rejected"
    | "needs_new_type";

  createdBy: ID;
  createdAt: string;
}
```

## 4.9 ResourceBinding

外部资源绑定。

```ts
interface ResourceBinding {
  id: ID;

  entityId: ID;

  resourceType:
    | "file"
    | "object_storage"
    | "git_repository"
    | "git_commit"
    | "pull_request"
    | "issue"
    | "dashboard"
    | "external_saas_record"
    | "url"
    | "email"
    | "document";

  uri: string;

  metadata?: Record<string, unknown>;

  policyId?: ID;
  trustEventId?: ID;

  createdAt: string;
  createdBy: ID;
}
```

## 4.10 GovernanceProfile

规范强度配置。

```ts
interface GovernanceProfile {
  id: ID;

  name: string;
  topicId?: ID;
  appliesToSubtypeIds?: ID[];
  appliesToCapabilityIds?: ID[];

  level: 0 | 1 | 2 | 3 | 4 | 5;

  rules: GovernanceRule[];

  allowException: boolean;
  exceptionApprovalPolicyId?: ID;
}
```

```ts
interface GovernanceRule {
  id: ID;

  type:
    | "required_property"
    | "required_connection"
    | "required_workflow"
    | "required_evidence"
    | "required_approval"
    | "allowed_transition"
    | "data_quality";

  targetId: ID;

  when:
    | "on_create"
    | "on_update"
    | "on_action"
    | "on_status_transition"
    | "on_certification";

  actionId?: ID;
  fromStatus?: string;
  toStatus?: string;

  enforcement: "suggest" | "warn" | "block" | "approval_required";
}
```

## 4.11 WorkflowDefinition / WorkflowInstance

```ts
interface WorkflowDefinition {
  id: ID;

  name: string;
  displayName: string;

  applicableTopicIds: ID[];

  version: string;
  status: "draft" | "active" | "deprecated";

  steps: WorkflowStepDefinition[];

  governanceProfileId?: ID;
}
```

```ts
interface WorkflowStepDefinition {
  id: ID;
  name: string;

  allowedActionIds: ID[];

  requiredPropertyIds?: ID[];
  requiredConnectionTypeIds?: ID[];
  requiredEvidenceConnectionTypeIds?: ID[];

  approverPolicyId?: ID;
}
```

```ts
interface WorkflowInstance {
  id: ID;

  workflowDefinitionId: ID;
  targetEntityId: ID;

  currentStepId: ID;
  status: "running" | "completed" | "cancelled" | "failed";

  startedAt: string;
  completedAt?: string;

  trustEventIds: ID[];
}
```

## 4.12 ActionDefinition

```ts
interface ActionDefinition {
  id: ID;                       // action.task.complete

  name: string;                 // complete_task
  displayName: string;

  applicableTopicIds: ID[];

  inputSchema: Record<string, unknown>;
  outputSchema?: Record<string, unknown>;

  requiredPermission?: string;
  governanceProfileId?: ID;

  preconditions?: string[];

  sideEffects?: ActionSideEffect[];

  trustRequired: boolean;
}
```

```ts
interface ActionSideEffect {
  type:
    | "update_property"
    | "create_entity"
    | "create_connection"
    | "advance_workflow"
    | "run_calculation"
    | "emit_event";

  payload: Record<string, unknown>;
}
```

## 4.13 TrustEvent

所有写操作都生成可信事件。

```ts
interface TrustEvent {
  id: ID;

  eventType:
    | "EntityCreated"
    | "PropertyUpdated"
    | "ConnectionCreated"
    | "ConnectionDeleted"
    | "ResourceBound"
    | "ActionExecuted"
    | "WorkflowStepCompleted"
    | "CalculationExecuted"
    | "PolicyExceptionApproved"
    | "AIRecommendationAccepted";

  actorId: ID;
  actorType: "human" | "ai" | "system" | "external_app";

  targetEntityId?: ID;
  operationType: string;

  inputPayloadHash: string;
  beforeStateHash?: string;
  afterStateHash?: string;

  policyDecision?: string;
  governanceDecision?: string;
  workflowContextId?: ID;

  previousEventHash?: string;
  eventHash: string;
  signature?: string;

  hardwareAttestation?: string;

  createdAt: string;
}
```

## 4.14 Derivation / CalculationDefinition / CalculationRun

`Calculation` 在本设计中应更准确地理解为 `Derivation` 的一种实现：它不只包含数学公式，还包含聚合统计、规则判断、图查询派生、AI 推断和模拟计算。

```text
Derivation Engine
  ├─ Formula Calculation
  ├─ Metric Aggregation
  ├─ Rule / Decision Table
  ├─ Graph Query Derivation
  ├─ AI Inference
  └─ Simulation / External Model
```

正式派生定义必须具备：

```text
输入绑定
输出绑定
执行策略
版本
血缘
可解释信息
是否确定性 / 是否可缓存 / 是否可重算
```

```ts
interface CalculationDefinition {
  id: ID;                       // calc.customer.health_score

  name: string;
  displayName: string;
  description?: string;

  kind:
    | "formula"
    | "metric_aggregation"
    | "graph_query"
    | "decision_table"
    | "ai_inference"
    | "simulation"
    | "external_model";

  scopeTopicId: ID;

  inputBindings: CalculationInputBinding[];
  outputBinding: CalculationOutputBinding;

  formula?: {
    displayLatex?: string;       // 用于展示和沟通
    executableDsl?: string;      // 用于执行
    ast?: Record<string, unknown>;
  };

  aiInference?: {
    promptTemplateId: ID;
    modelPolicyId: ID;
    evidenceRequired: boolean;
    confidenceThreshold?: number;
    humanReviewRequired?: boolean;
  };

  executionPolicy: CalculationExecutionPolicy;

  activeVersion: string;

  ownerId?: ID;
  governanceProfileId?: ID;
  policyId?: ID;

  status: "draft" | "active" | "deprecated";
}
```

```ts
interface CalculationExecutionPolicy {
  purity:
    | "pure"                  // 只依赖声明输入，确定性强
    | "read_only_external"    // 可读取受控外部源
    | "non_deterministic_ai"; // 使用 AI / 模型推断

  sideEffectsAllowed: false;
  deterministic: boolean;
  cacheable: boolean;

  recomputePolicy:
    | "on_input_change"
    | "scheduled"
    | "manual";
}
```

```ts
interface CalculationInputBinding {
  id: ID;

  name: string;

  source:
    | "property"
    | "connection"
    | "graph_query"
    | "search_query"
    | "external_resource"
    | "context_scope";

  expression: string;
}
```

```ts
interface CalculationOutputBinding {
  targetTopicId: ID;
  targetPropertyId: ID;

  valueRole?:
    | "calculated_value"
    | "suggested_value"
    | "effective_value"
    | "certified_value";
}
```

```ts
interface CalculationRun {
  id: ID;

  calculationId: ID;
  formulaVersion: string;

  targetEntityId: ID;

  inputEntityIds: ID[];
  inputSnapshotHash: string;
  dependencyGraphHash?: string;

  outputValue: unknown;
  outputHash: string;

  explanation?: string;
  evidenceEntityIds?: ID[];
  confidence?: number;

  engineVersion: string;

  trustEventId: ID;

  startedAt: string;
  completedAt: string;
}
```

### 4.14.1 CalculationDraft

AI 可以帮助生成计算草案，但不能直接发布正式计算。

```ts
interface CalculationDraft {
  id: ID;

  name: string;
  targetTopicId: ID;
  targetPropertyId: ID;

  businessGoal: string;

  suggestedInputBindings: CalculationInputBinding[];

  displayFormula?: string;       // LaTeX
  executableFormula?: string | Record<string, unknown>; // DSL / AST

  generatedBy?: "human" | "ai";
  aiPromptVersion?: string;
  aiModelVersion?: string;

  sampleEntityIds?: ID[];
  sampleResults?: Array<{
    entityId: ID;
    outputValue: unknown;
    explanation: string;
  }>;

  validationResult?: FormulaValidationResult;

  status:
    | "draft"
    | "testing"
    | "approved"
    | "rejected"
    | "published";
}
```

```ts
interface FormulaValidationResult {
  valid: boolean;
  messages: string[];
  missingInputIds?: ID[];
  typeErrors?: string[];
  permissionWarnings?: string[];
}
```

### 4.14.2 CalculationHandler

Action 可以绑定 ActionHandler；Calculation 也可以绑定 CalculationHandler。二者可以共享底层 Plugin Runtime，但语义必须不同。

```ts
interface CalculationHandler {
  id: ID;
  name: string;
  version: string;

  runtime:
    | "formula_dsl"
    | "wasm"
    | "container"
    | "python_sandbox"
    | "ai_model"
    | "external_model";

  artifactUri?: string;
  artifactHash?: string;
  signature?: string;

  declaredInputs: CalculationInputBinding[];
  declaredOutput: CalculationOutputBinding;

  executionPolicy: CalculationExecutionPolicy;

  timeoutMs: number;
  memoryLimitMb?: number;

  status: "draft" | "active" | "deprecated" | "blocked";
}
```

CalculationHandler 默认要求：

```text
只读声明输入
默认无外部副作用
输出必须写入声明的 outputBinding
执行必须产生 CalculationRun
正式结果必须可追溯输入快照与版本
```

### 4.14.3 DerivedValueOverride

派生值不应被普通 `update_property` 直接覆盖。如需人工修正，应创建显式覆盖记录。

```ts
interface DerivedValueOverride {
  id: ID;

  targetEntityId: ID;
  targetPropertyId: ID;
  calculationId: ID;

  originalCalculatedValue?: unknown;
  overrideValue: unknown;
  reason: string;

  validFrom: string;
  validTo?: string;

  approvedBy?: ID;
  trustEventId: ID;

  status: "active" | "expired" | "revoked";
}
```

推荐对某些关键指标使用三值模型：

```text
progress_calculated：系统计算值
progress_reported：人工报告值
progress_effective：当前业务采用值
```

## 4.15 ContextScope

`ContextScope` 表示由某个 Context Hub 提供的局部网络范围。

Context Hub 本质上仍然是 Entity，例如：

```text
Project:ERP重构
Customer:Acme
Machine:CNC-01
Home:家
NAS:MainNAS
```

但它具备 `ContextHubCapability`，可以作为上下文核心来收纳相关 Entity。

```ts
interface ContextScope {
  id: ID;                         // context.project.erp_rebuild

  hubEntityId: ID;                // entity.project.erp_rebuild
  name: string;
  description?: string;

  allowedMemberTopicIds?: ID[];   // 允许加入该上下文的 Topic，可为空表示不限制
  defaultConnectionTypeId: ID;    // rel.entity.in_context

  expansionPolicyId?: ID;         // AI / 图遍历默认展开策略
  governanceProfileId?: ID;
  permissionScopeId?: ID;

  maxDefaultDepth?: number;
  maxDefaultMembers?: number;

  createdAt: string;
  createdBy: ID;
}
```

## 4.16 ContextMembership

`ContextMembership` 用于表达某个 Entity 属于某个 ContextScope。它可以物理上存为 `ConnectionEdge`，也可以作为 `connections` 的轻量投影或索引。

```ts
interface ContextMembership {
  id: ID;

  entityId: ID;
  contextScopeId: ID;
  hubEntityId: ID;

  connectionTypeId: ID;            // rel.entity.in_context / rel.entity.part_of / rel.entity.belongs_to

  membershipType:
    | "primary"
    | "secondary"
    | "reference"
    | "temporary";

  state: "active" | "inactive" | "deprecated";

  validFrom?: string;
  validTo?: string;

  trustEventId?: ID;

  createdAt: string;
  createdBy: ID;
}
```

## 4.17 EdgeCategory

ConnectionType 应按语义用途分层，而不是把所有关系都设计成同一种 `RELATED_TO`。

```ts
type EdgeCategory =
  | "context"      // 接入局部网络，例如 IN_CONTEXT / PART_OF / BELONGS_TO
  | "semantic"     // 强语义关系，例如 BLOCKED_BY / EVIDENCE_FOR / RESPONSIBLE_FOR
  | "operational"  // 流程、动作、事件关系，例如 PART_OF_WORKFLOW / TRIGGERED_BY
  | "inferred";    // 系统推断或临时投影，例如 SAME_CONTEXT / POTENTIALLY_RELATED
```

推荐策略：

```text
Context Edge 数量可以较多，用于组织上下文
Semantic Edge 应少而精，用于表达真正重要的业务含义
Operational Edge 服务流程、动作、事件链路
Inferred Edge 默认不作为正式事实，除非被确认或治理升级
```

# 5. Topic / Subtype / Capability / Taxonomy 设计

## 5.1 Topic

回答：

```text
这是什么对象？
```

例如：

```text
Employee
Customer
Task
Project
Contract
Invoice
Document
Repository
Risk
```

## 5.2 Subtype

回答：

```text
这是哪一种同类对象？
```

Subtype 适合稳定、排他性较强、影响生命周期的分类。

例如 Employee 的 subtype：

```text
FullTimeEmployee
Contractor
Intern
```

Task 的 subtype：

```text
DevelopmentTask
ApprovalTask
SupportTask
ComplianceTask
DeploymentTask
```

Subtype 可以继承 Topic 的基础定义，并增加：

```text
额外属性
额外连接
额外动作
额外视图
生命周期规则
权限覆盖规则
```

## 5.3 Capability

回答：

```text
这个对象具备什么能力？
```

Capability 不是严格树状，而是可组合的。

例如 Employee 可以有：

```text
EngineerCapability
SalesCapability
ManagerCapability
ApproverCapability
BudgetOwnerCapability
GitUserCapability
```

一个员工可以同时是：

```text
Employee
+ FullTimeEmployee
+ EngineerCapability
+ ManagerCapability
+ ApproverCapability
```

Capability 可以带来：

```text
额外属性
额外连接
额外动作
额外视图
额外计算
额外权限规则
```

## 5.4 Taxonomy

回答：

```text
这个对象属于哪个分类？
```

Taxonomy 主要服务于：

```text
导航
分组
报表
组织结构
搜索过滤
权限范围
```

例如：

```text
Department:
  R&D
    Backend
    Frontend
    Infrastructure
  Sales
    Enterprise Sales
    SMB Sales
```

Taxonomy 可以是树，但它不应该成为底层寻址方式。

## 5.5 Entity Extension

对于特殊对象，可以允许实体级扩展字段，但必须被治理。

```text
custom.vendor_security_level
custom.customer_internal_rating
```

这些扩展必须有：

```text
namespace
data_type
description
source
owner
permission
governance_status
```

不能变成无约束的自由字段。

## 5.6 判断规则

```text
如果它回答“这是什么对象？” -> Topic
如果它回答“这是哪一种同类对象？” -> Subtype
如果它回答“这个对象具备什么能力？” -> Capability
如果它回答“这个对象属于哪个分类？” -> Taxonomy / Tag
如果它有独立生命周期和关系网络 -> 新 Topic
```

---

## 5.7 Context-first Graph 与上下文核心节点设计

### 5.7.1 问题背景

如果一个网络中所有 Entity 都完全平级，并且新增 Entity 时需要连接所有相关节点，那么连接会迅速膨胀。

例如一个项目里有：

```text
1 个客户
1 个项目
20 个员工
200 个任务
50 个文档
30 个会议
80 个代码提交
40 个风险
100 个工单
```

如果每新增一个任务、文档或风险，都要考虑是否连接到所有其他相关节点，系统会出现：

```text
新增成本高
连接数量爆炸
大量 RELATED_TO 变成噪声
AI 上下文展开不可控
权限和治理复杂度上升
图遍历性能下降
```

因此，图谱设计不应该要求所有相关 Entity 彼此直连。

### 5.7.2 设计结论

采用 Context-first Graph：

```text
Entity 先接入一个或少数几个 Context Hub
直接 Entity-to-Entity 连接只用于表达高价值、强语义、强因果、强依赖关系
```

也就是说，新增 Entity 时优先回答：

```text
它属于哪个上下文？
```

而不是一开始就回答：

```text
它和网络中所有哪些节点有关？
```

### 5.7.3 Context Hub 不是传统父节点

不建议使用“父节点”作为核心术语，因为它容易让系统重新退回树状结构。

推荐术语：

```text
Context Hub
Context Anchor
Context Scope
上下文核心节点
上下文锚点
上下文范围
```

Context Hub 本质上仍然是 Entity，只是具备 `ContextHubCapability`。

例如：

```text
Project:ERP重构
Customer:Acme
Machine:CNC-01
Home:家
NAS:MainNAS
```

一个 Entity 可以属于多个 ContextScope，因此这不是严格树状父子关系。

例如：

```text
Document:D-001 --IN_CONTEXT--> Project:ERP重构
Document:D-001 --IN_CONTEXT--> Customer:Acme
Document:D-001 --IN_CONTEXT--> Contract:2026服务合同
```

### 5.7.4 四类边

图谱中的边应至少分为四类。

#### Context Edge

用于让 Entity 接入某个局部网络。

```text
IN_CONTEXT
PART_OF
BELONGS_TO
ATTACHED_TO
IN_SCOPE
```

示例：

```text
Task:T-1024 --IN_CONTEXT--> Project:ERP重构
Document:D-001 --IN_CONTEXT--> Project:ERP重构
Risk:R-001 --IN_CONTEXT--> Project:ERP重构
Meeting:M-001 --IN_CONTEXT--> Project:ERP重构
```

#### Semantic Edge

用于表达明确、高价值的业务语义。

```text
BLOCKED_BY
EVIDENCE_FOR
RESPONSIBLE_FOR
HAS_CONTRACT
DEPENDS_ON
USES_REPOSITORY
GENERATED_FROM
```

示例：

```text
Task:T-1024 --BLOCKED_BY--> Task:T-1008
Document:D-001 --EVIDENCE_FOR--> Risk:R-001
Employee:张三 --RESPONSIBLE_FOR--> Task:T-1024
Project:ERP重构 --USES_REPOSITORY--> Repository:erp-core
```

#### Operational Edge

用于表达动作、流程、事件链路。

```text
PART_OF_WORKFLOW
TRIGGERED_BY
EXECUTED_BY
PRODUCED_OUTPUT
REQUIRES_APPROVAL
```

#### Inferred Edge

由系统推断或投影生成，不一定进入正式事实图谱。

```text
SAME_CONTEXT
POTENTIALLY_RELATED
SIMILAR_TO
MENTIONED_TOGETHER
```

例如两个 Entity 都属于同一个 Project，系统可以推断它们 `SAME_CONTEXT`，但不应自动创建大量正式 `RELATED_TO` 边。

### 5.7.5 新增 Entity 的推荐流程

```text
1. 选择或推断 Context Hub
2. 创建 Context Edge，让 Entity 进入局部网络
3. 根据 Topic / Governance 推荐必需强关系
4. AI / 规则生成 ConnectionDraft
5. 高价值关系经确认后转为正式 Semantic Edge
```

示例：

```text
创建 Task:T-1024
  -> Task:T-1024 --IN_CONTEXT--> Project:ERP重构
  -> Task:T-1024 --ASSIGNED_TO--> Employee:张三
  -> AI 建议 Task:T-1024 --BLOCKED_BY--> Task:T-1008
  -> 人工确认后生成正式 BLOCKED_BY
```

### 5.7.6 Context Hub 的优势

```text
降低新增 Entity 的连接成本
避免图谱边爆炸
让 AI 上下文展开更可控
让权限继承更自然
让 View / Projection 更容易构建
让用户产品体验更接近真实工作场景
```

例如打开 `Project:ERP重构` 页面时，可以自然展示：

```text
项目成员
任务
风险
会议
文档
代码仓
AI 总结
建议动作
```

### 5.7.7 需要避免的错误

```text
不要把所有 Entity 都连接到一个全局 Company 根节点
不要只保留 Context Edge 而取消强语义边
不要用 RELATED_TO 解决所有关系
不要把 Context Hub 设计成严格树状父节点
不要为“同属一个上下文”自动创建大量正式边
```

### 5.7.8 最终原则

```text
Context Hub 负责收纳
Semantic Edge 负责解释
Operational Edge 负责推进
Inferred Edge 负责辅助发现
```

一句话：

> Entity 不需要一开始连接所有相关节点；它只需要接入一个或多个 Context Hub，就成为局部网络的一部分。Entity 之间的直接连接只用于表达明确、高价值、可治理的语义关系。

# 6. 模块划分

系统底层按能力模块拆，业务按 Topic 配置出来。

> Customer / Employee / Task / Project / Contract 不应该是系统底层硬编码模块，而应该是 Topic Registry 中注册出来的业务对象类型。

## 6.1 Registry Core：统一注册与 O(1) 寻址模块

负责管理：

```text
Topic Registry
Entity Registry
Property Registry
ConnectionType Registry
Action Registry
View Registry
Calculation Registry
Policy Registry
Workflow Registry
SchemaProfile Registry
```

核心目标：

```text
topic_id -> TopicDescriptor
entity_id -> EntityPointer
property_id -> PropertyDefinition
connection_type_id -> ConnectionType
action_id -> ActionDefinition
calculation_id -> CalculationDefinition
policy_id -> PolicyDefinition
workflow_id -> WorkflowDefinition
schema_profile_id -> EffectiveSchema
```

核心接口：

```ts
resolveTopic(topicId): TopicDescriptor
resolveEntity(entityId): EntityPointer
resolveProperty(propertyId): PropertyDefinition
resolveConnectionType(connectionTypeId): ConnectionType
resolveAction(actionId): ActionDefinition
resolveCalculation(calculationId): CalculationDefinition
resolveGovernanceProfile(profileId): GovernanceProfile
```

## 6.2 Topic / Schema Management：Topic 与 Schema 管理模块

负责定义业务对象类型。

管理：

```text
Topic
Core Properties
Optional Properties
Subtype
Capability
Taxonomy
Entity Extension Rules
Schema Version
Schema Migration
```

## 6.3 Entity Runtime：实体运行时模块

负责具体 Entity 的生命周期。

管理：

```text
EntityEnvelope
EntityPointer
EntityState
EntityVersion
EntityLifecycle
EntitySnapshot
```

处理：

```text
创建 Entity
读取 Entity
修改 Entity
冻结 Entity
归档 Entity
恢复 Entity
版本管理
实体状态管理
```

注意：不能绕过 Trust Gateway 直接修改正式数据。

## 6.4 Property & Value Module：属性和值模块

负责属性定义和值的管理。

区分：

```text
PropertyDefinition
PropertyValue
```

支持不同来源：

```text
manual
external_sync
calculation
ai_inferred
human_verified
certified
```

## 6.5 Graph / Connection Module：关系图谱模块

负责：

```text
ConnectionType
ConnectionEdge
Graph Traversal
Adjacency Index
Relation Strength
Relation Confidence
Relation Lifecycle
```

支持两层关系：

```text
探索层：自然语言 / AI 候选关系 / 弱关系
正式层：强类型 ConnectionType / 已确认关系 / 可信留痕
```

核心接口：

```ts
createConnectionDraft(...)
approveConnectionDraft(...)
createVerifiedConnection(...)
getDirectConnections(entityId, filters)
getEntityGraphContext(entityId, depth, filters)
```


### 6.5.1 Context-first Graph 支持

Graph / Connection Module 还需要支持 Context-first Graph：

```text
ContextScope
ContextMembership
Context Edge
Semantic Edge
Operational Edge
Inferred Edge
Context-aware graph traversal
Context-aware AI retrieval
```

它应支持：

```ts
createContextScope(hubEntityId, input): ContextScope
addEntityToContext(entityId, contextScopeId, options): ContextMembership
getContextMembers(contextScopeId, filters)
getEntityContexts(entityId)
getContextGraph(hubEntityId, options)
```

新增 Entity 时，系统应优先要求其接入一个或多个 ContextScope，而不是要求用户手动连接所有相关节点。

## 6.6 Resource Binding Module：统一资源绑定模块

负责把外部资源接入对象图谱。

支持绑定：

```text
对象存储文件
PDF
图片
合同原文
代码仓
Git commit
Pull Request
Issue
BI Dashboard
网页
邮件
会议纪要
外部 SaaS 记录
```

核心接口：

```ts
bindResource(entityId, resource)
listResources(entityId)
resolveResource(resourceId)
```

## 6.7 Governance Engine：规范治理模块

解决“重规范 vs 轻规范”的核心模块。

负责：

```text
GovernanceProfile
ValidationRule
DataQualityRule
RequiredRule
StageRule
ExceptionRule
ComplianceProfile
PolicyException
```

支持：

```text
创建时是否必填
完成时是否必填
审批时是否必填
进入报表前是否必填
进入认证事实前是否必填
违反规则是 warning 还是 block
是否允许申请例外
```

核心接口：

```ts
validateAction(entityId, actionId, input): GovernanceDecision
validatePropertyUpdate(entityId, propertyId, value): GovernanceDecision
requestPolicyException(...)
```

返回结果：

```ts
interface GovernanceDecision {
  result: "allow" | "warn" | "block" | "approval_required";
  messages: string[];
  missingPropertyIds?: ID[];
  missingConnectionTypeIds?: ID[];
  requiredWorkflowStepIds?: ID[];
}
```

## 6.8 Policy / Permission Engine：权限与策略模块

负责访问控制。

覆盖：

```text
Topic 权限
Entity 权限
Property 权限
Connection 权限
Resource 权限
Action 权限
View 权限
Calculation 权限
Workflow 权限
AI Summary 权限
Graph Traversal 权限
```

核心接口：

```ts
canReadEntity(actor, entityId): boolean
canReadProperty(actor, entityId, propertyId): boolean
canCreateConnection(actor, sourceId, connectionTypeId, targetId): boolean
canRunAction(actor, entityId, actionId): boolean
filterGraphContextByPermission(actor, graphContext): GraphContext
```

## 6.9 Workflow Engine：流程模块

流程不应该嵌死在 Task 里，而应该是独立模块。

负责：

```text
WorkflowDefinition
WorkflowInstance
StepDefinition
StepInstance
StateMachine
TransitionRule
ApprovalFlow
EscalationRule
SLA Rule
```

核心接口：

```ts
startWorkflow(workflowDefinitionId, targetEntityId)
advanceWorkflow(workflowInstanceId, actionId, input)
getWorkflowState(workflowInstanceId)
```

## 6.10 Action Engine：动作执行模块

Action 是对象可以执行的业务动作。

例如：

```text
complete_task
assign_task
create_followup_task
approve_contract
link_document
generate_risk_report
update_customer_owner
request_policy_exception
```

每个 Action 应该包含：

```text
ActionDefinition
Input Schema
Output Schema
Precondition
Permission Requirement
Governance Rule
Workflow Rule
Trust Requirement
Side Effects
Rollback Strategy
```

核心执行顺序：

```text
1. 读取 ActionDefinition
2. 检查 Policy
3. 检查 Governance
4. 检查 Workflow
5. 提交 Trust Operation
6. 由 Trust Gateway 写入事件
7. 触发投影更新
```

核心接口：

```ts
runAction(actor, entityId, actionId, input): ActionResult
```

## 6.11 Trust Operation Gateway：可信操作模块

所有写操作的统一入口。

任何修改都不能绕过它：

```text
创建对象
修改属性
创建连接
删除连接
绑定资源
执行动作
推进流程
修改公式
执行计算
AI 写入建议
权限变更
外部系统同步
```

核心接口：

```ts
submitOperation(operation): TrustEvent
```

```ts
interface TrustOperation {
  actorId: ID;
  actorType: "human" | "ai" | "system" | "external_app";

  operationType: string;
  targetEntityId?: ID;

  payload: Record<string, unknown>;

  policyDecision?: string;
  governanceDecision?: string;
  workflowContextId?: ID;
}
```

## 6.12 Event Sourcing / Audit Log：事件溯源与审计模块

负责：

```text
Append-only Event Log
Hash Chain
Merkle Root
Event Replay
Time Travel Query
Audit View
Version History
Snapshot
External Anchoring
```

所有状态变化都应该形成事件：

```text
EntityCreated
PropertyUpdated
ConnectionCreated
ConnectionDeleted
ActionExecuted
WorkflowStepCompleted
CalculationExecuted
PolicyExceptionApproved
AIRecommendationAccepted
```

## 6.13 Derivation / Calculation Engine：统一派生事实模块

负责所有派生事实，而不是所有改值操作。

核心职责：

```text
从已有事实推导新事实
管理指标 / 公式 / 聚合 / 规则 / AI 推断
记录输入血缘和输出版本
支持重算、解释、影响分析和版本比较
```

不负责：

```text
人工更新字段
推进流程状态
控制设备
发送通知
调用有副作用的外部 API
```

这些应由 Action Engine 负责。

模块管理：

```text
CalculationDefinition
CalculationDraft
CalculationHandler
FormulaVersion
InputBinding
OutputBinding
DependencyGraph
CalculationRun
CalculationResult
DerivedValueOverride
Lineage
ExplainCalculation
Formula Studio / Derivation Studio
```

支持六类派生：

```text
公式计算
聚合指标
业务规则 / 决策表
图查询派生
AI / ML 推断
模拟 / 外部模型
```

核心接口：

```ts
runCalculation(calculationId, targetEntityId): CalculationRun
explainCalculation(calculationId, targetEntityId): CalculationExplanation
createCalculationDraft(goal, sampleEntities): CalculationDraft
validateCalculationDraft(draftId): FormulaValidationResult
publishCalculationDraft(draftId): CalculationDefinition
createDerivedValueOverride(...): DerivedValueOverride
```

关键原则：

```text
Action 改变输入事实
Calculation 响应事实变化并更新派生事实
CalculationHandler 默认无副作用
AI 可以生成 CalculationDraft，但不能直接发布正式 CalculationDefinition
LaTeX 用于展示，DSL / AST 用于执行
```

## 6.14 Projection / Read Model：投影与读模型模块

不能每次都从原始事件和完整图谱实时查询。

需要维护投影：

```text
CustomerContextProjection
ProjectRiskProjection
EmployeeWorkloadProjection
TaskBoardProjection
ContractFinancialProjection
AIContextProjection
SearchDocumentProjection
DashboardProjection
```

负责：

```text
事件消费
增量更新
缓存
读模型生成
失效管理
投影重建
```

## 6.15 Search / Retrieval / Context：搜索与上下文检索模块

负责：

```text
Keyword Search
Semantic Search
Vector Search
Graph Expansion
Hybrid Retrieval
Reranking
Permission Filtering
Context Assembly
Evidence Extraction
```

核心接口：

```ts
searchEntities(query, filters)
getEntityContext(entityId, options)
getEvidence(entityId, question)
```

## 6.16 AI / MCP Gateway：AI 与 MCP 接入模块

负责把系统能力安全暴露给 AI。

提供：

```text
MCP Resources
MCP Tools
MCP Prompts
Agent Permissions
Tool Execution Policy
AI Write Governance
Context Budget Control
```

MCP Resources 示例：

```text
enterprise://topic/customer
enterprise://entity/customer/acme
```

MCP Tools 示例：

```text
search_entities
get_entity
get_entity_context
create_connection_draft
approve_connection
run_action
explain_calculation
suggest_connections
request_policy_exception
```

重要原则：

```text
AI 不能直接操作数据库
AI 只能通过受治理的 Tool / Action / Resource 访问系统
写操作必须经过 Trust Gateway
AI 结论必须带证据链
AI 权限继承当前用户或指定 agent policy
```

## 6.17 Integration / Connector Module：外部系统集成模块

负责连接外部系统。

包括：

```text
CRM
ERP
HR
OA
财务系统
项目管理系统
工单系统
GitHub / GitLab
对象存储
文档系统
邮件系统
BI 系统
数据库
SaaS API
```

核心对象：

```text
ExternalSystem
Connector
ExternalObjectMapping
SyncJob
SyncEvent
ResourceBinding
```

## 6.18 App / View Builder：应用与视图构建模块

负责给人使用。

基于 Topic / Entity / ViewDefinition 生成：

```text
对象详情页
列表页
看板
关系图
时间线
仪表盘
工作台
审批页
任务页
AI 分析页
```

## 6.19 Admin / Governance Console：系统管理与治理后台

管理：

```text
Topic
PropertyDefinition
ConnectionType
ActionDefinition
WorkflowDefinition
GovernanceProfile
Policy
Calculation
Connector
SchemaProfile
AI Tool Permission
Trust Audit
Data Quality
```

## 6.20 Observability / Operations：运维与可观测模块

负责：

```text
日志
指标
链路追踪
审计监控
事件积压监控
投影延迟
索引延迟
连接器状态
AI 调用记录
权限拒绝记录
异常规则触发
计算失败记录
```

## 6.21 Plugin / Extension Runtime：插件与扩展运行时

负责执行由 `ActionHandler` 绑定的用户扩展能力。

职责：

```text
插件注册
插件 manifest 校验
代码包版本管理
运行时选择
沙箱执行
权限声明校验
资源限制
执行日志
错误隔离
版本回滚
```

个人版可以提供更自由的 Local Action Runtime；企业版必须使用 Governed Action Runtime。

## 6.22 Local Action Runner：个人版本地动作运行器

面向 Personal / Community Edition。

允许在显式 Developer Mode 下执行：

```text
shell script
python script
node script
local executable
HTTP call
MQTT command
NAS API
Home Assistant API
本地 AI / 本地数据库 / 本地文件系统
```

最低安全要求：

```text
默认关闭，需要显式开启 Developer Mode
记录执行日志
支持超时限制
支持工作目录限制
支持环境变量白名单
高风险动作支持二次确认
默认禁止远程匿名触发
默认禁止 AI 自动执行高风险动作
```

## 6.23 Governed Action Runtime：企业版受控动作运行时

面向 Enterprise Edition。

企业版默认禁止：

```text
任意 shell
任意本地文件访问
任意公网请求
任意 secret 读取
任意设备控制
任意数据库直连
```

企业版只允许执行：

```text
approved HTTP connector
approved Wasm handler
approved container handler
approved device adapter
approved workflow action
approved enterprise connector
```

并要求：

```text
权限声明
审批发布
版本冻结
签名验证
运行沙箱
审计留痕
资源限制
回滚策略
```

## 6.24 Event Engine：业务事件与运行事件模块

负责普通业务事件、设备事件和自动化触发事件。

核心对象：

```text
EventDefinition
RuntimeEvent
DeviceEvent
EventSubscription
EventTrigger
```

示例：

```text
file.uploaded
device.temperature_changed
machine.alarm_triggered
customer.risk_changed
repository.pushed
```

`TrustEvent` 用于审计正式修改；`RuntimeEvent` 用于描述系统中发生了什么，并可触发 Automation。

## 6.25 Automation / Flow Engine：自动化编排模块

面向个人版和企业版，但默认安全策略不同。

支持：

```text
When Event
If Condition
Then Action
```

例如：

```text
When Machine.temperature > 80
If Machine.status = running
Then run Action: pause_machine
Then run Action: send_alert
```

或者：

```text
When Customer.renewal_risk becomes high
Then create Task
Then notify owner
Then generate customer brief
```

## 6.26 Safety / Risk Engine：安全等级与物理世界动作风控模块

当 Action 可以控制设备、NAS、门锁、机械臂、PLC、机器人或其他物理世界对象时，必须引入 SafetyProfile。

负责：

```text
动作风险等级
设备状态预检查
人工确认
双人审批
本地现场确认
动作频率限制
仿真 / dry-run
紧急停止
回滚动作
执行后确认
```

## 6.27 Secret / Credential Manager：密钥与凭证管理模块

ActionHandler 不应直接拿明文密钥。

负责：

```text
secretRef
temporary credential
scoped token
credential rotation
audit log
per-handler secret grant
```

---

## 6.28 Context Scope Module：上下文范围模块

负责管理 Context Hub 和 ContextScope。

职责：

```text
创建 ContextScope
管理 Context Hub Capability
管理成员 Entity
维护 primary / secondary / reference / temporary membership
定义上下文默认展开策略
定义上下文权限继承规则
生成 Context Projection
支持 AI 上下文聚合
```

核心接口：

```ts
createContextScope(hubEntityId, input): ContextScope
getContextScope(contextScopeId): ContextScope
addEntityToContext(entityId, contextScopeId, membershipType): ContextMembership
removeEntityFromContext(entityId, contextScopeId): void
listContextMembers(contextScopeId, filters): EntityEnvelope[]
listEntityContexts(entityId): ContextScope[]
getContextProjection(contextScopeId): ContextProjection
```

设计原则：

```text
Context Hub 是 Entity，不是新的顶层对象类型
ContextScope 是局部网络范围
ContextMembership 可以物理存储为 ConnectionEdge
一个 Entity 可以属于多个 ContextScope
权限可以默认继承 ContextScope，但敏感 Entity / Property / Resource 可以覆盖
```

# 7. 读写路径

## 7.1 读路径

```text
User / AI
  ↓
API / MCP Gateway
  ↓
Policy Engine
  ↓
Registry Core
  ↓
Projection / Graph / Search
  ↓
Permission Filtering
  ↓
Context Assembly
  ↓
Response
```

示例：

```text
get_entity_context(entity.customer.acme)
```

执行：

```text
1. resolveEntity
2. resolveTopic
3. 检查权限
4. 读取 Entity envelope
5. 读取 property values
6. 展开 connection
7. 读取 projections
8. 过滤无权限内容
9. 返回上下文
```

## 7.2 写路径

```text
User / AI / External System
  ↓
Action Engine
  ↓
Governance Engine
  ↓
Policy Engine
  ↓
Workflow Engine
  ↓
Trust Operation Gateway
  ↓
Event Log
  ↓
Projection Update
```

示例：

```text
complete_task(task.T-1024)
```

执行：

```text
1. 读取 action.task.complete
2. 检查当前用户是否可执行
3. 检查任务是否满足完成规范
4. 检查 workflow 当前步骤是否允许 complete
5. 生成 TrustEvent
6. 更新 Task.status
7. 更新 TaskBoardProjection
```

## 7.3 派生 / 计算路径

```text
ActionExecuted / Event / Schedule / Manual Trigger
  ↓
Derivation / Calculation Engine
  ↓
Input Binding Resolver
  ↓
Policy Filter
  ↓
Formula / Rule / Graph / AI Inference Handler
  ↓
CalculationRun
  ↓
TrustEvent
  ↓
Write Derived PropertyValue
  ↓
Projection Update
```

例如：

```text
complete_task
  ↓
Task.status 更新
  ↓
Project.progress_calculated 重新计算
  ↓
Project.risk_score 重新计算
```

这里的边界是：

```text
Action 改变 Task.status
Calculation 推导 Project.progress_calculated / Project.risk_score
```

## 7.4 AI 分析路径

```text
User Question
  ↓
AI / MCP Gateway
  ↓
Entity Resolution
  ↓
Context Retrieval
  ↓
Graph Expansion
  ↓
Calculation Explanation
  ↓
Evidence Extraction
  ↓
AI Summary
  ↓
Optional Action through Trust Gateway
```

---

## 7.5 Context-first 上下文读取路径

当读取某个 Context Hub 的上下文时，应优先使用 ContextScope，而不是从图中盲目多跳遍历。

```text
User / AI
  ↓
resolveEntity(hubEntityId)
  ↓
resolveContextScope(hubEntityId)
  ↓
读取 ContextMembership / Context Edge
  ↓
读取成员 Entity
  ↓
优先展开强 Semantic Edge
  ↓
权限过滤
  ↓
Context Projection / AI Context Assembly
```

例如：

```text
get_context(entity.project.erp_rebuild)
```

应返回：

```text
Project 基础信息
IN_CONTEXT 成员：Task / Document / Risk / Meeting / Repository / Employee
强语义边：BLOCKED_BY / EVIDENCE_FOR / RESPONSIBLE_FOR / HAS_RISK
计算结果：risk_score / blocked_task_count
证据链与 AI 摘要
```

这样可以避免在平级图中无限扩散。

# 8. 数据存储方案

## 8.1 当前建议

第一版可以使用：

```text
MongoDB 作为主 operational store
对象存储用于文件和大对象
后续按需增加专用图数据库、搜索引擎、向量数据库、外部审计存储
```

MongoDB 适合第一版，因为本系统中的 Entity 天然是半结构化对象。不同 Topic 下的 Entity 不同，同一 Topic 下不同 Entity 也可能因为 subtype、capability、governance profile 不同而有差异。

但需要明确：

> MongoDB 的灵活 schema 不能替代系统自己的 Governance Engine。

## 8.2 推荐 Collection

### Registry / Metadata

```text
topics
property_definitions
connection_types
action_definitions
view_definitions
governance_profiles
workflow_definitions
calculation_definitions
policies
schema_profiles
```

### Runtime

```text
entities
property_values
connections
connection_drafts
context_scopes
context_memberships
resource_bindings
workflow_instances
trust_events
calculation_runs
```

### Read Models

```text
entity_context_projections
search_documents
ai_context_projections
dashboard_projections
```

## 8.3 MongoDB ID 建议

直接使用稳定业务 ID 作为 `_id`。

```text
topics._id = topic.customer
entities._id = entity.customer.acme
connection_types._id = rel.customer.has_project
```

## 8.4 不建议每个 Topic 一个 Collection

第一版不建议：

```text
customers collection
employees collection
tasks collection
```

更推荐：

```text
entities collection
  _id
  topicId
  schemaProfileId
```

原因：

```text
避免 collection 爆炸
降低跨 Topic 查询复杂度
权限和治理逻辑更集中
Topic 仍然保持 metadata-driven
```

## 8.5 建议索引

```text
entities:
  _id
  topicId
  topicId + status
  schemaProfileId
  permissionScopeId

connections:
  sourceEntityId
  targetEntityId
  connectionTypeId
  sourceEntityId + connectionTypeId
  targetEntityId + connectionTypeId
  sourceEntityId + connectionTypeId + state

context_scopes:
  hubEntityId
  permissionScopeId

context_memberships:
  contextScopeId + entityId
  entityId + contextScopeId
  hubEntityId + membershipType

trust_events:
  targetEntityId + createdAt
  eventStreamId + sequence
  eventHash
  previousEventHash

property_values:
  entityId + propertyId
  propertyId + value
```

## 8.6 Document 设计注意事项

不要把一个 Entity 的所有连接、所有历史事件、所有大附件都嵌进同一个 document。

推荐：

```text
Entity 基础 envelope 和常用 snapshot 可放 entities
大量连接放 connections
历史事件放 trust_events
大文件放对象存储
资源 URI 放 resource_bindings
```

## 8.7 事件溯源关系

```text
trust_events 是事实日志
entities 是当前状态投影
connections 是关系投影
search_documents 是搜索投影
ai_context_projections 是 AI 读取投影
```

核心关系：

```text
TrustEvent -> Projection
```

---

# 9. AI / MCP 接入设计

## 9.1 设计原则

AI 不应该直接操作数据库。

AI 应通过受治理的 Resources / Tools / Prompts 使用系统。

```text
AI 只能访问权限过滤后的上下文
AI 写入默认进入 draft / suggested 状态
AI 结论必须带证据链
AI 动作必须经过 Action Engine 和 Trust Gateway
```

## 9.2 MCP Resources

```text
enterprise://topic/customer
enterprise://entity/customer/acme
enterprise://entity/project/erp_rebuild
enterprise://calculation/customer/health_score
```

## 9.3 MCP Tools

```text
search_entities(query)
get_entity(entity_id)
get_entity_context(entity_id, depth, relation_types, time_range)
get_connections(entity_id, filters)
get_context_scope(entity_id)
get_context_members(context_scope_id, filters)
add_entity_to_context(entity_id, context_scope_id)
suggest_connections(entity_id)
create_connection_draft(...)
approve_connection_draft(...)
run_action(entity_id, action_id, input)
explain_calculation(calculation_id, entity_id)
request_policy_exception(...)
generate_customer_risk_report(customer_id)
```

## 9.4 MCP Prompts

```text
customer_risk_analysis
project_weekly_report
contract_review
employee_workload_analysis
incident_postmortem
renewal_brief
supplier_risk_review
```

## 9.5 AI 上下文检索

AI 检索不应该只做关键词搜索，也不应该只做向量搜索。

应采用混合检索：

```text
keyword search
+ vector search
+ graph expansion
+ permission filtering
+ reranking
+ evidence extraction
+ summarization
```

---

# 10. MVP 范围

第一版不要实现完整大系统，只做一个可运行的对象图谱内核。

## 10.1 MVP 必须支持的 Topic

用配置方式 seed 这些 Topic，不要硬编码业务模块。

```text
Customer
Employee
Project
Task
Document
Risk
```

## 10.2 MVP 必须支持的 ConnectionType

```text
Entity --IN_CONTEXT--> Project / Customer / Case / Machine
Customer --HAS_PROJECT--> Project
Project --HAS_TASK--> Task
Task --ASSIGNED_TO--> Employee
Task --BLOCKED_BY--> Task
Task --HAS_DOCUMENT--> Document
Document --EVIDENCE_FOR--> Risk
Project --HAS_RISK--> Risk
Employee --WORKS_ON--> Project
```

## 10.3 MVP 必须支持的 Action

```text
create_entity
update_property
create_connection_draft
approve_connection_draft
bind_resource
start_task
complete_task
reopen_task
run_calculation
get_entity_context
```

## 10.4 MVP 必须支持的 Governance

先实现：

```text
required_on_create
required_for_action
soft warning
hard block
governance level
policy exception draft
```

例如：

```text
complete_task 必须要求：
  - result_summary
  - assignee
```

但普通任务创建时只要求：

```text
title
```

## 10.5 MVP 必须支持的 Trust

先实现软件级可信，不必第一版就做硬件可信。

需要：

```text
append-only event log
hash chain
before_state_hash
after_state_hash
actor_id
actor_type
operation_type
timestamp
event_hash
```

后续再增强：

```text
HSM / KMS
TPM attestation
外部锚定
Merkle root
```

## 10.6 MVP 必须支持的 Derivation / Calculation

先实现简单、确定性的派生计算：

```text
Task.delay_days
Project.open_task_count
Project.blocked_task_count
Customer.project_count
```

要求：

```text
计算定义独立
公式版本化
输入绑定明确
计算结果写回 PropertyValue
source = calculation
factKind = calculated_fact
记录 CalculationRun
记录 TrustEvent
explainCalculation 可以说明输入和公式
```

MVP 不需要完整 Formula Studio，但应预留：

```text
CalculationDraft
LaTeX 展示字段
DSL / AST 执行字段
AI 生成公式草案入口
DerivedValueOverride 模型
```

MVP 中普通 `update_property` 不应直接覆盖 `calculated_fact`。如需要修改结果，应使用：

```text
createDerivedValueOverride
```

或拆分成：

```text
calculated_value
reported_value
effective_value
```

## 10.7 MVP 必须支持的 AI / MCP 风格接口

可以先不实现完整 MCP 协议，但 API 设计要 MCP 友好。

核心接口：

```text
search_entities(query)
get_entity(entity_id)
get_entity_context(entity_id, depth)
suggest_connections(entity_id)
create_connection_draft(...)
approve_connection_draft(...)
run_action(entity_id, action_id, input)
explain_calculation(calculation_id, entity_id)
```

## 10.8 Personal / Community 扩展 MVP

在对象图谱内核跑通之后，个人版可以优先加入一个轻量扩展闭环：

```text
ActionHandler
Local Action Runner
RuntimePolicyProfile
Event Engine-lite
Automation-lite
```

第一批个人版场景可以选择：

```text
NAS 文件自动整理
本地脚本执行
智能家居 HTTP / MQTT 调用
GitHub / 本地仓库自动化
个人 CRM / 个人任务系统
```

个人版允许更自由的本地代码执行，但必须是显式 Developer Mode，并至少保留执行日志、超时限制和危险动作确认。

---

## 10.9 MVP 必须支持的 Context-first Graph

第一版应把 `Project` 作为最小 Context Hub 验证场景。

MVP 最小能力：

```text
Project 具备 ContextHubCapability
创建 Project 时自动创建 ContextScope
Task / Document / Risk 可以通过 IN_CONTEXT 加入 Project Context
get_entity_context(Project, depth=2) 优先读取 ContextScope 成员
直接 Semantic Edge 仍然可选创建
```

最小验证关系：

```text
Task:T-1024 --IN_CONTEXT--> Project:ERP重构
Document:D-001 --IN_CONTEXT--> Project:ERP重构
Risk:R-001 --IN_CONTEXT--> Project:ERP重构
Document:D-001 --EVIDENCE_FOR--> Risk:R-001
```

要求：

```text
不要因为 Task 和 Document 同属 Project 就自动创建 Task --RELATED_TO--> Document
只在存在明确语义时创建强关系
```

# 11. Codex 实现约束

## 11.1 不要把业务对象写成硬编码模块

不要写：

```text
CustomerService
EmployeeService
TaskService
```

第一版可以有 seed data，但业务对象必须通过 Topic 注册。

允许写：

```text
EntityRuntime
TopicRegistry
PropertyService
ConnectionService
ActionEngine
```

## 11.2 不允许绕过 Trust Gateway 写正式数据

所有正式写操作必须通过：

```text
trustGateway.submitOperation(...)
```

测试中也要验证直接 mutation 不被允许。

## 11.3 Connection 正式层必须强类型

正式关系必须有：

```text
connectionTypeId
sourceEntityId
targetEntityId
```

自然语言关系只能进入：

```text
ConnectionDraft
```

## 11.4 计算结果必须标记来源、血缘和 factKind

计算生成的 PropertyValue 必须包含：

```text
source = "calculation"
factKind = "calculated_fact" 或 "ai_inferred_fact"
calculationId
formulaVersion / modelVersion / promptVersion
inputSnapshotHash
trustEventId
```

不要只写一个裸值。

## 11.5 AI 建议不能直接变成正式事实

AI 只能创建：

```text
ConnectionDraft
AI Suggested Property
AI Draft
```

转正式事实必须经过：

```text
approval / trust event
```

## 11.6 Workflow 是独立对象

不要把流程步骤写成 Task 的普通字段。

Task 可以引用：

```text
workflowInstanceId
```

或建立 connection：

```text
Task --PART_OF_WORKFLOW--> WorkflowInstance
```

## 11.7 Governance 决策要可解释

每次 action 被允许或阻止，都要返回原因。

例如：

```json
{
  "result": "block",
  "messages": [
    "Task.result_summary is required before complete_task"
  ],
  "missingPropertyIds": ["prop.task.result_summary"]
}
```

## 11.8 不要把 Topic 编译成语言 class

不管用 TypeScript 还是 C++，都不能把 Topic 直接写死成业务类。

错误倾向：

```ts
class Customer { ... }
class Task { ... }
```

正确方向：

```ts
interface EntityEnvelope { ... }
interface TopicDescriptor { ... }
```

业务对象通过 metadata + seed 配置表达。

## 11.9 数据库写入边界

允许底层 Repository 写数据库，但正式业务 mutation 必须来自 TrustEvent。

推荐实现方式：

```text
Action Engine 生成 TrustOperation
Trust Gateway 生成 TrustEvent
Event Processor / Projection Updater 更新 entities / connections / projections
```

MVP 可以同步更新投影，但语义上仍要保留事件先行。

## 11.10 Action 不应直接等于代码文件

不要把核心模型设计成：

```text
Action = run('/path/to/file')
```

应设计为：

```text
ActionDefinition -> ActionHandler -> Runtime
```

个人版的 Local Action Runner 可以允许本地脚本，但这应是某种 `ActionHandler` runtime，而不是破坏核心 Action 模型。

## 11.11 个人版允许 Unsafe Local Mode，但必须显式开启

Personal / Community Edition 可以允许：

```text
shell script
python script
node script
local executable
```

但必须：

```text
默认关闭
需要 Developer Mode
记录执行日志
支持超时
高风险动作二次确认
默认禁止远程匿名触发
默认禁止 AI 自动执行高风险动作
```

## 11.12 企业版禁止任意代码执行

Enterprise Edition 默认禁止任意本地代码执行。

企业版只允许：

```text
已审批 ActionHandler
已签名插件
受控 HTTP Connector
受控 Wasm / Container Runtime
受控 Device Adapter
```

企业版所有执行必须经过：

```text
Policy Engine
Governance Engine
Safety / Risk Engine
Trust Operation Gateway
```

## 11.13 插件必须有 Manifest

所有插件或 ActionHandler 包都必须声明：

```text
id
version
runtime
entrypoint
inputSchema
outputSchema
requiredCapabilities
networkPolicy
secretRefs
timeout
safetyLevel
artifactHash
signature 可选 / 企业版必选
```

---

## 11.14 新增 Entity 优先接入 ContextScope

新增 Entity 时，系统不应要求用户连接所有相关节点。

推荐流程：

```text
createEntity
  -> 选择 / 推断 ContextScope
  -> create Context Edge / ContextMembership
  -> 可选创建强 Semantic Edge
  -> AI 可生成 ConnectionDraft
```

Codex 实现时应避免自动创建大量 `RELATED_TO` 边。

## 11.15 Context Hub 必须仍然是 Entity

不要为 Context Hub 设计一套完全独立于 Entity 的对象系统。

正确方式：

```text
Context Hub = Entity + ContextHubCapability
ContextScope = hubEntityId 关联出的局部网络范围
ContextMembership = Entity 与 ContextScope 的成员关系
```

这样可以保持 Topic / Entity / Connection / Policy / View / Action 模型统一。

## 11.16 不要把 Calculation 实现成普通 Action

Calculation 可以共享 Plugin Runtime，但不能被实现成普通 Action。

要求：

```text
ActionHandler 可以有副作用。
CalculationHandler 默认无副作用。
Action 改变事实。
Calculation 从事实推导事实。
```

## 11.17 CalculationHandler 必须声明输入、输出和执行策略

每个 CalculationHandler 必须声明：

```text
inputBindings
outputBinding
executionPolicy
是否确定性
是否可缓存
是否可重算
是否使用 AI / 外部模型
```

并且默认：

```text
sideEffectsAllowed = false
```

## 11.18 AI 生成公式只能进入 CalculationDraft

AI 可以根据 Topic / Entity / Property / Connection 和样例数据生成公式草案，但不能直接发布正式指标。

正确路径：

```text
AI 生成 CalculationDraft
  -> validateCalculationDraft
  -> sample run
  -> human approval
  -> publish CalculationDefinition
```

## 11.19 LaTeX 只用于展示，执行使用 DSL / AST

不要直接把 LaTeX 当作执行语言。

推荐：

```text
displayFormula = LaTeX
executableFormula = DSL / AST
```

## 11.20 派生值不能被普通 update_property 直接覆盖

如果某个 PropertyValue 的 `factKind = calculated_fact`，普通 `update_property` 不应直接覆盖它。

应使用：

```text
DerivedValueOverride
reported_value / effective_value
或修改输入事实后重算
```


# 12. 推荐工程目录结构

```text
src/
  core/
    ids.ts
    types.ts
    errors.ts

  registry/
    topicRegistry.ts
    entityRegistry.ts
    propertyRegistry.ts
    connectionTypeRegistry.ts
    actionRegistry.ts
    workflowRegistry.ts
    calculationRegistry.ts
    governanceRegistry.ts

  entity/
    entityRuntime.ts
    entityRepository.ts

  property/
    propertyService.ts
    propertyRepository.ts

  graph/
    connectionService.ts
    graphTraversal.ts
    connectionRepository.ts
    connectionDraftService.ts

  context/
    contextScopeService.ts
    contextMembershipService.ts
    contextProjection.ts

  resource/
    resourceBindingService.ts
    resourceRepository.ts

  governance/
    governanceEngine.ts
    governanceRules.ts
    policyExceptionService.ts

  policy/
    policyEngine.ts
    permissionFilter.ts

  workflow/
    workflowEngine.ts
    workflowRepository.ts

  action/
    actionEngine.ts
    actionDefinitions.ts

  trust/
    trustGateway.ts
    trustEventLog.ts
    hashChain.ts

  derivation/
    derivationEngine.ts
    calculationEngine.ts
    formulaEngine.ts
    formulaStudio.ts
    calculationDraftService.ts
    calculationRepository.ts
    calculationExplain.ts
    derivedValueOverrideService.ts

  projection/
    projectionEngine.ts
    entityProjection.ts
    graphProjection.ts
    contextProjection.ts

  search/
    searchService.ts
    contextRetrieval.ts

  ai/
    mcpGateway.ts
    aiTools.ts

  edition/
    editionProfile.ts
    runtimePolicyProfile.ts

  plugin/
    actionHandlerRegistry.ts
    pluginManifest.ts
    pluginRuntime.ts
    localActionRunner.ts
    governedActionRuntime.ts

  event/
    eventEngine.ts
    eventDefinitions.ts
    runtimeEventLog.ts

  automation/
    automationEngine.ts
    automationRules.ts

  safety/
    safetyEngine.ts
    safetyProfile.ts

  secrets/
    secretManager.ts

  seeds/
    topics.ts
    properties.ts
    connectionTypes.ts
    actions.ts
    governanceProfiles.ts
    workflows.ts
    calculations.ts

  tests/
    registry.test.ts
    entity.test.ts
    graph.test.ts
    action.test.ts
    trust.test.ts
    calculation.test.ts
    context.test.ts
```

---

# 13. 测试场景

## 13.1 场景 1：创建 Topic 和 Entity

```text
注册 Topic: Customer
注册 Topic: Project
创建 Customer:Acme
创建 Project:ERP重构
```

验证：

```text
resolveTopic(topic.customer)
resolveEntity(entity.customer.acme)
```

## 13.2 场景 2：创建强类型关系

```text
注册 ConnectionType:
Customer --HAS_PROJECT--> Project

创建关系:
Customer:Acme --HAS_PROJECT--> Project:ERP重构
```

验证：

```text
getEntityContext(Customer:Acme)
```

能返回相关 Project。

## 13.3 场景 3：自然语言关系进入候选层

```text
用户输入：
"Acme 是 ERP 重构项目的客户"
```

生成：

```text
ConnectionDraft
suggestedConnectionTypeId = rel.customer.has_project
```

审批后生成正式 ConnectionEdge。

## 13.4 场景 4：完成任务需要规范校验

```text
Task:T-1024
title = "修复登录 bug"
status = "in_progress"
```

执行：

```text
complete_task
```

如果缺少：

```text
result_summary
```

则 Governance Engine 返回 block。

补充 result_summary 后，再次执行 complete_task，应成功，并生成 TrustEvent。

## 13.5 场景 5：计算项目阻塞任务数量

```text
Project:ERP重构 --HAS_TASK--> Task:T1
Project:ERP重构 --HAS_TASK--> Task:T2
Task:T2.status = blocked
```

执行：

```text
calc.project.blocked_task_count
```

得到：

```text
Project.blocked_task_count = 1
```

并记录：

```text
CalculationRun
TrustEvent
PropertyValue.source = calculation
```

## 13.6 场景 6：AI 获取客户上下文

```text
get_entity_context(Customer:Acme, depth=2)
```

应该返回：

```text
Customer 基础信息
相关 Project
相关 Task
相关 Risk
相关 Document
计算值
证据链
```

同时必须经过权限过滤。

## 13.7 场景 7：AI 建议不能直接转正式事实

AI 发现：

```text
Document:D1 可能是 Risk:R1 的证据
```

系统只允许生成：

```text
ConnectionDraft
```

人工或规则审批后才能生成：

```text
Document:D1 --EVIDENCE_FOR--> Risk:R1
```

---

## 13.8 场景 8：Context Hub 降低连接复杂度

创建：

```text
Project:ERP重构
Task:T-1024
Document:D-001
Risk:R-001
```

建立 Context Edge：

```text
Task:T-1024 --IN_CONTEXT--> Project:ERP重构
Document:D-001 --IN_CONTEXT--> Project:ERP重构
Risk:R-001 --IN_CONTEXT--> Project:ERP重构
```

建立强语义边：

```text
Document:D-001 --EVIDENCE_FOR--> Risk:R-001
```

验证：

```text
get_entity_context(Project:ERP重构)
```

应返回 Task、Document、Risk 作为同一上下文成员。

同时验证：

```text
系统不会自动创建 Task:T-1024 --RELATED_TO--> Document:D-001
```

除非用户、规则或 AI 通过 ConnectionDraft 明确提出并被确认。

## 13.9 场景 9：Action 改变事实，Calculation 推导事实

创建：

```text
Project:ERP重构
Task:T1 status = open
Task:T2 status = blocked
```

执行：

```text
complete_task(Task:T1)
```

验证：

```text
Task:T1.status 由 Action 更新，factKind = action_fact
Project.open_task_count / blocked_task_count 由 Calculation 更新，factKind = calculated_fact
ActionExecuted 与 CalculationExecuted 分别有 TrustEvent
```

## 13.10 场景 10：AI 生成公式只能进入 CalculationDraft

用户输入：

```text
帮我为 Project 设计一个风险分，考虑阻塞任务数量、延期天数和高优先级风险。
```

系统应生成：

```text
CalculationDraft
displayFormula = LaTeX
executableFormula = DSL / AST
suggestedInputBindings
sampleResults
```

验证：

```text
草案不会直接写入 CalculationDefinition
必须经过 validate + sample run + approval 后才能 publish
```

## 13.11 场景 11：派生值人工覆盖

系统计算：

```text
Project.progress_calculated = 62%
```

项目经理认为实际进度是：

```text
70%
```

系统不应直接覆盖 `progress_calculated`，而应创建：

```text
DerivedValueOverride
或 Project.progress_reported = 70%
并由规则得到 Project.progress_effective = 70%
```


# 14. 非目标

第一版不要做这些：

```text
完整 ERP / CRM 功能
复杂 UI Builder
完整 BPMN 引擎
完整 MCP 协议实现
硬件可信集成
复杂向量搜索
大型权限系统
跨系统实时同步
复杂公式语言
完整 Formula Studio
让 AI 每次即兴生成正式指标
```

第一版重点是把核心内核跑通：

```text
Topic Registry
Entity Registry
Property
Connection
Action
Governance
TrustEvent
Calculation
Context Retrieval
```

---


# 15. 版本与商业模式

## 15.1 产品定位升级

Manju 不应只定位为企业管理系统，而应定位为：

> **AI 原生通用对象图谱运行平台。**

企业管理是其中一个高价值场景；个人自动化、智能家居、NAS、开发者工作流、本地 AI Agent、设备控制、实验室自动化也可以成为平台场景。

## 15.2 Personal / Community Edition

定位：

> 本地优先、开发者友好、可编程、可高度自定义的个人对象图谱平台。

适合：

```text
智能家居
NAS 自动化
个人知识管理
个人 CRM
家庭资产管理
本地 AI Agent
小型设备控制
开发者工作流
```

核心特点：

```text
本地部署
免费使用
高度开放
允许自定义 Topic
允许自定义 Connection
允许自定义 Action
允许执行本地脚本 / 代码
允许连接智能家居 / NAS / 本地服务
基础事件日志
基础自动化
基础 MCP / AI 接入
```

个人版可以允许更高风险能力，但必须是显式 Developer Mode，而不是默认开启。

## 15.3 Enterprise Edition

定位：

> 企业级、可治理、可审计、权限感知、可控扩展的对象图谱操作平台。

适合：

```text
企业管理
跨系统数据整合
客户 / 项目 / 合同 / 任务管理
AI 企业助手
企业流程治理
数据审计
合规行业
工业 / 设备 / 供应链管理
```

核心特点：

```text
强权限
强审计
可信操作网关
Governance Profile
Workflow
审批
SSO / SCIM
多租户
数据隔离
企业连接器
受控 ActionHandler
插件审核
计算血缘
合规报告
支持服务
```

## 15.4 共享内核，不维护两套系统

不建议维护两套代码：

```text
personal-codebase/
enterprise-codebase/
```

推荐：

```text
Shared Object Kernel
+ EditionProfile
+ RuntimePolicyProfile
+ Enterprise-only modules
```

共享：

```text
Topic / Entity / Property / Connection
ActionDefinition
Event
Basic Automation
Basic MCP
Plugin SDK
```

个人版增强：

```text
Local Action Runner
Developer Mode
本地设备 / NAS / 智能家居示例
```

企业版增强：

```text
Trust Operation Gateway Enterprise
Advanced Governance
Advanced Policy Engine
Advanced Workflow
SSO / SCIM
Enterprise Audit
Compliance Pack
Controlled Plugin Runtime
Managed Cloud / Private Deployment
```

## 15.5 EditionProfile

```ts
interface EditionProfile {
  id: ID;
  edition: "personal" | "enterprise";

  enabledModules: string[];
  defaultRuntimePolicyProfileId: ID;
  defaultGovernanceProfileId?: ID;

  allowSingleUserMode: boolean;
  allowMultiTenant: boolean;
  allowEnterpriseSSO: boolean;
  allowComplianceAudit: boolean;
}
```

## 15.6 Trust-lite vs Trust Enterprise

个人版可以不包含企业级可信模块，但建议保留 Trust-lite。

### Trust-lite

```text
本地事件日志
ActionExecuted / PropertyUpdated / ConnectionCreated
hash 可选
签名可选
不做硬件可信
不承诺合规审计
```

用途：

```text
调试自动化
查看脚本执行历史
恢复误操作
知道 AI 做了什么
排查 NAS / 智能家居问题
```

### Trust Enterprise

```text
强制可信写入口
hash chain
signature
KMS / HSM
外部锚定
审批证据
合规审计
不可静默篡改日志
```

## 15.7 开源策略

建议认真考虑将个人版核心开源，以获取反馈、插件生态、开发者口碑和真实用例。

推荐 open-core 路线：

```text
Open Source:
  Object Kernel
  Topic / Entity / Connection
  Local Action Runner
  Basic Automation
  Basic MCP
  Plugin SDK
  Personal UI
  Examples

Commercial / Enterprise:
  Enterprise Trust Gateway
  Advanced Governance
  Advanced Policy Engine
  SSO / SCIM
  Multi-tenant Admin
  Compliance Audit
  Enterprise Connector Pack
  Managed Cloud
  Support
```

许可证需要单独确认。若选择真正开源，应明确使用 MIT / Apache-2.0 / AGPL 等许可证之一；如果选择 source-available，则不要宣传为 open source。

## 15.8 版本能力矩阵

| 能力 | Personal / Community | Enterprise |
|---|---|---|
| Topic / Entity / Connection | 支持 | 支持 |
| 自定义 Action | 支持 | 支持 |
| 任意本地代码执行 | Developer Mode 支持 | 默认禁止 |
| Local Action Runner | 支持 | 仅管理员受控启用 |
| Plugin SDK | 支持 | 支持，但需签名 / 审批 |
| TrustEvent | Trust-lite | Trust Enterprise |
| 硬件可信 / KMS / HSM | 不包含 | 支持 |
| Governance Profile | 基础 | 高级 |
| Workflow | 基础 | 高级审批流 |
| 权限系统 | 单用户 / 简单多用户 | RBAC / ABAC / ReBAC |
| AI / MCP | 本地优先 | 权限感知、审计、企业策略 |
| 外部连接器 | 社区插件 | 企业认证连接器 |
| 设备控制 | 开放，本地责任 | 受控，需 SafetyProfile |
| 审计报告 | 基础日志 | 合规审计 |
| 部署 | 本地 / NAS / Docker | 私有化 / 云 / 混合 |
| 商业支持 | 社区 | SLA / Support |

---

# 16. 可执行 Action 与插件运行时

## 16.1 核心原则

Action 可以执行代码、调用设备、访问外部 API，但不能让核心模型退化成“直接执行任意代码文件”。

正确模型：

```text
ActionDefinition：动作语义
ActionHandler：执行实现
Plugin / Extension Runtime：执行环境
RuntimePolicyProfile：运行时安全策略
TrustEvent / RuntimeEvent：执行记录
```

## 16.2 ActionHandler

```ts
interface ActionHandler {
  id: ID;                         // handler.machine.start_v1
  name: string;
  version: string;

  runtime:
    | "local_script"
    | "wasm"
    | "container"
    | "node"
    | "python"
    | "cpp_native"
    | "http_connector"
    | "device_adapter"
    | "workflow";

  artifactUri?: string;
  artifactHash?: string;
  signature?: string;

  entrypoint: string;

  declaredCapabilities: CapabilityGrant[];

  timeoutMs: number;
  memoryLimitMb?: number;
  cpuLimit?: number;

  networkPolicy?: NetworkPolicy;
  secretRefs?: ID[];

  supportsDryRun: boolean;
  safetyProfileId?: ID;

  status: "draft" | "active" | "deprecated" | "blocked";
}
```

## 16.3 CapabilityGrant

```ts
interface CapabilityGrant {
  type:
    | "read_topic"
    | "write_topic"
    | "read_entity"
    | "write_entity"
    | "create_connection"
    | "call_external_api"
    | "access_secret"
    | "access_device"
    | "publish_event"
    | "run_calculation"
    | "read_file_system"
    | "write_file_system"
    | "execute_local_process";

  scope: string;
  constraints?: Record<string, unknown>;
}
```

不要给 ActionHandler 默认数据库权限、文件权限、网络权限、设备权限。每种能力都应显式声明。

## 16.4 RuntimePolicyProfile

```ts
interface RuntimePolicyProfile {
  id: ID;
  edition: "personal" | "enterprise";

  allowLocalScript: boolean;
  allowShellCommand: boolean;
  allowUnsignedPlugin: boolean;
  allowArbitraryNetwork: boolean;
  allowDirectFileSystem: boolean;
  allowDeviceControl: boolean;

  requireActionApproval: boolean;
  requirePluginSignature: boolean;
  requireTrustEvent: boolean;
  requireSandbox: boolean;
  requireHumanConfirmationForRiskyAction: boolean;

  maxSafetyLevelWithoutApproval: number;
}
```

个人开发者模式示例：

```json
{
  "id": "profile.personal.developer",
  "edition": "personal",
  "allowLocalScript": true,
  "allowShellCommand": true,
  "allowUnsignedPlugin": true,
  "allowArbitraryNetwork": true,
  "allowDirectFileSystem": true,
  "allowDeviceControl": true,
  "requireActionApproval": false,
  "requirePluginSignature": false,
  "requireTrustEvent": false,
  "requireSandbox": false,
  "requireHumanConfirmationForRiskyAction": true,
  "maxSafetyLevelWithoutApproval": 2
}
```

企业标准模式示例：

```json
{
  "id": "profile.enterprise.standard",
  "edition": "enterprise",
  "allowLocalScript": false,
  "allowShellCommand": false,
  "allowUnsignedPlugin": false,
  "allowArbitraryNetwork": false,
  "allowDirectFileSystem": false,
  "allowDeviceControl": false,
  "requireActionApproval": true,
  "requirePluginSignature": true,
  "requireTrustEvent": true,
  "requireSandbox": true,
  "requireHumanConfirmationForRiskyAction": true,
  "maxSafetyLevelWithoutApproval": 0
}
```

## 16.5 PluginManifest

```ts
interface PluginManifest {
  id: ID;
  name: string;
  version: string;
  description?: string;

  handlers: ActionHandler[];

  requiredCapabilities: CapabilityGrant[];
  requestedSecrets?: ID[];

  author?: string;
  license?: string;

  artifactHash: string;
  signature?: string;

  minPlatformVersion?: string;
}
```

## 16.6 SafetyProfile

```ts
interface SafetyProfile {
  id: ID;
  level: 0 | 1 | 2 | 3 | 4 | 5;

  requiresHumanConfirmation: boolean;
  requiresTwoPersonApproval: boolean;
  requiresLocalPresence?: boolean;

  supportsEmergencyStop: boolean;
  allowedOperatingStates?: string[];
  maxExecutionFrequency?: string;

  dryRunRequired?: boolean;
  simulationRequired?: boolean;

  rollbackActionId?: ID;
}
```

普通动作可能是 Level 1：

```text
create_task
send_notification
generate_report
```

物理世界动作可能是 Level 5：

```text
start_machine
move_robot_arm
open_pressure_valve
unlock_door
```

## 16.7 EventDefinition / RuntimeEvent

```ts
interface EventDefinition {
  id: ID;                         // event.device.temperature_changed
  name: string;
  displayName: string;
  applicableTopicIds?: ID[];
  payloadSchema: Record<string, unknown>;
  source: "system" | "device" | "user" | "ai" | "external";
}
```

```ts
interface RuntimeEvent {
  id: ID;
  eventDefinitionId: ID;
  sourceEntityId?: ID;
  actorId?: ID;
  payload: Record<string, unknown>;
  createdAt: string;
  trustEventId?: ID;
}
```

`RuntimeEvent` 可触发 Automation；`TrustEvent` 记录正式修改证据。

## 16.8 AutomationRule

```ts
interface AutomationRule {
  id: ID;
  name: string;

  trigger: {
    eventDefinitionId: ID;
    filter?: Record<string, unknown>;
  };

  conditions?: Array<{
    expression: string;
  }>;

  actions: Array<{
    actionId: ID;
    targetEntityExpression: string;
    inputExpression?: Record<string, unknown>;
  }>;

  enabled: boolean;
  runtimePolicyProfileId?: ID;
}
```

## 16.9 执行路径

```text
User / AI / Event Trigger
  ↓
Action Engine
  ↓
Policy Engine
  ↓
Governance Engine
  ↓
Safety / Risk Engine
  ↓
Trust Operation Gateway 或 Trust-lite
  ↓
Plugin / Extension Runtime
  ↓
ActionHandler Sandbox / Local Runner
  ↓
External API / Device / Local Script / System
  ↓
Result / RuntimeEvent / TrustEvent
  ↓
Projection Update
```

## 16.10 机械设备示例

```text
Topic: Machine
Entity: machine.cnc_01
```

Properties:

```text
power_state
temperature
mode
alarm_state
```

Actions:

```text
action.machine.start
action.machine.stop
action.machine.reset_alarm
action.machine.read_status
```

ActionHandler:

```text
handler.opcua.machine_start_v1
runtime = device_adapter
protocol = OPC UA
gateway = edge-gateway-01
safetyProfile = safety.machine.level5
requiresHumanConfirmation = true
supportsDryRun = true
```

执行后写入：

```text
TrustEvent: ActionExecuted
RuntimeEvent: machine.started
PropertyUpdated: power_state = running
```

---

# 17. Derivation / Calculation Engine 与派生事实设计

## 17.1 为什么需要重新定义 Calculation Engine

随着 Action 可以绑定代码、调用外部 API、控制设备或执行本地脚本，`Calculation Engine` 不能再被简单理解为“另一种可视化 Action”。

新的边界是：

```text
Action = 改变事实 / 改变状态 / 产生副作用
Derivation / Calculation = 基于已有事实推导新事实
```

因此，Action 与 Calculation 可以共享底层执行机制，但不能共享语义边界。

```text
共享：Plugin Runtime、Sandbox、Versioning、Execution Log
区分：权限、副作用、输入输出、血缘、可复算性、审计模型
```

## 17.2 Action 与 Calculation 的对比

| 维度 | Action | Derivation / Calculation |
|---|---|---|
| 语义 | 命令 / 操作 | 推导 / 计算 |
| 是否改变世界 | 是 | 原则上否，只写派生结果 |
| 是否有副作用 | 可以有 | 不应有外部副作用 |
| 是否可以控制设备 | 可以 | 不应该 |
| 是否可以发通知 / 调 API | 可以 | 原则上不应该 |
| 是否可复算 | 不一定 | 必须尽可能可复算 |
| 是否依赖用户意图 | 通常是 | 通常不是 |
| 是否记录输入血缘 | 建议 | 必须 |
| 是否可缓存 | 通常不适合 | 适合 |
| 是否可批量重算 | 通常不是 | 必须支持 |
| 是否可版本化 | 应该 | 必须 |

一句话：

```text
Action 是 command。
Calculation 是 derivation。
```

## 17.3 FactKind：值的来源与性质

PropertyValue 应明确表达其事实类型：

```text
manual_fact：人工输入事实
action_fact：Action 产生的事实
external_fact：外部系统同步事实
calculated_fact：确定性计算派生事实
ai_inferred_fact：AI 推断事实
override_fact：人工覆盖派生值
certified_fact：认证事实
```

这可以避免系统把人工事实、操作状态、计算结果和 AI 推断混在一起。

## 17.4 Derivation Engine 的范围

Derivation Engine 不只是数学计算器，而是统一派生事实引擎。

它支持：

```text
公式计算
聚合统计
图查询派生
业务规则 / 决策表
AI / ML 推断
模拟计算
外部模型推理
```

但它必须保持：

```text
输入声明明确
输出绑定明确
版本可追溯
输入快照可追溯
结果可解释
可重算或明确声明不可完全重算
默认无外部副作用
```

## 17.5 LaTeX、DSL 与 AST 的分工

LaTeX 适合展示公式，但不适合作为执行语言。

推荐结构：

```text
displayFormula: LaTeX，用于人和 AI 理解
executableFormula: DSL / AST，用于系统执行
```

示例：

```json
{
  "displayFormula": "\text{risk} = 0.4d + 0.3t + 0.3i",
  "executableFormula": {
    "type": "weighted_sum",
    "terms": [
      { "input": "delay_score", "weight": 0.4 },
      { "input": "ticket_score", "weight": 0.3 },
      { "input": "invoice_score", "weight": 0.3 }
    ]
  }
}
```

这样系统才能做：

```text
类型检查
权限检查
依赖分析
公式版本化
影响范围分析
自动测试
历史重算
AI 解释
```

## 17.6 AI 生成公式的正确位置：CalculationDraft

AI 可以成为公式创作助手，但不能直接成为正式指标发布器。

AI 可以：

```text
根据业务目标生成公式草案
根据 Topic / Property / Connection 推荐输入绑定
根据样例 Entity 试算
解释公式含义
生成测试案例
比较两个公式版本
建议权重
发现缺失数据
```

正式流程：

```text
Natural Language Goal
  ↓
AI Formula Proposal
  ↓
CalculationDraft
  ↓
Validation / Sample Run / Permission Check
  ↓
Human Approval
  ↓
CalculationDefinition
  ↓
CalculationRun
```

## 17.7 AI Inference Calculation

有些派生值无法用简单公式表达，例如：

```text
客户流失风险
会议负面情绪
合同风险等级
项目延期原因
员工协作瓶颈
需求复杂度评分
```

这些可以作为 `ai_inference` 类型的 Calculation。

但必须记录：

```text
model version
prompt version
input snapshot
evidence
confidence
human review required
```

AI 推断结果默认不应等同于认证事实。

## 17.8 派生值的人工修正

派生值不应被直接覆盖。推荐三种方式。

### 方式一：calculated / reported / effective 三值模型

```text
progress_calculated：系统计算值
progress_reported：人工报告值
progress_effective：业务当前采用值
```

其中 `progress_effective` 可以由规则决定：

```text
如果有有效 reported 值，则采用 reported
否则采用 calculated
```

### 方式二：DerivedValueOverride

对派生值创建显式覆盖记录：

```text
overrideValue
reason
validFrom / validTo
approvedBy
trustEventId
status
```

### 方式三：修改输入事实后重算

如果计算结果不对，最理想方式是修正输入事实，例如：

```text
更新任务状态
补充发票付款日期
修正项目延期天数
```

然后触发重算。

## 17.9 Ad-hoc Analysis 与 Official Calculation

AI 临时分析不一定都要变成正式 Calculation。

需要区分：

```text
Ad-hoc Analysis：一次性分析，不写入正式指标
Suggested Calculation：AI 建议形成可复用公式
Official Calculation：经过验证、审批、版本化后的正式计算
```

这允许系统保持灵活分析能力，同时保护正式指标的可信度。

## 17.10 Metric / Calculation Registry

企业里很多混乱来自同一个指标在不同地方算法不同。

因此 Derivation Engine 也应承担指标语义注册中心职责。

每个正式指标应记录：

```text
业务定义
公式版本
输入来源
适用范围
负责人
更新频率
使用场景
是否官方指标
是否允许 override
```

AI 应能回答：

```text
“项目风险分”到底是什么意思？
“客户健康分”由哪些输入决定？
“员工负载率”是否是官方指标？
```

## 17.11 与 Action 的联动

Action 可以触发 Calculation，但不等于 Calculation。

示例：

```text
complete_task
  ↓
Task.status = completed
  ↓
Project.progress 重新计算
  ↓
Project.risk_score 重新计算
```

链路：

```text
ActionExecuted
  ↓
PropertyUpdated / ConnectionCreated
  ↓
Calculation Trigger
  ↓
CalculationRun
  ↓
DerivedValueUpdated
```

---

# 18. 待确认问题

以下问题尚未最终定案，后续可以继续讨论并更新本文档。

## 18.1 技术栈

当前建议：

```text
MongoDB 作为第一版主数据库
TypeScript 实现语义控制平面和 AI/MCP 层
C++ 后续用于可信、计算、图遍历等高性能内核
```

待确认：

```text
是否第一版全部 TypeScript？
是否某些核心模块直接用 C++？
是否需要 gRPC 在 TS 与 C++ 服务间通信？
```

## 18.2 Trust Gateway 强度

MVP 做软件级可信：

```text
append-only event log
hash chain
before / after hash
actor / operation / timestamp
```

待确认后续增强：

```text
KMS / HSM
TPM attestation
Merkle root
外部锚定
```

## 18.3 图数据库投影

MVP 可先用 MongoDB connections + adjacency indexes。

后续待确认是否引入：

```text
Neo4j
TypeDB
JanusGraph
其他 Graph Projection
```

## 18.4 搜索与向量

MVP 可先用 MongoDB text / Atlas Search / 简单 embedding projection。

后续待确认是否引入：

```text
OpenSearch
Elasticsearch
专用向量数据库
```

## 18.5 公式语言与 Derivation Studio

MVP 可先做简单 expression。

后续待确认是否支持：

```text
DSL
AST-based formula
CEL-like expression
DMN decision table
Python sandbox
C++ calculation plugins
AI inference calculation
LaTeX 展示公式
Formula Studio / Derivation Studio
AI 生成 CalculationDraft
```

需要继续确认：

```text
LaTeX 到 DSL / AST 是否由 AI 辅助转换？
正式公式是否必须以 AST 存储？
AI 生成公式是否需要测试覆盖率门槛？
哪些指标允许 AI inference？
哪些指标必须 deterministic？
```

## 18.6 Workflow 标准

MVP 可做简化 WorkflowDefinition。

后续待确认是否兼容：

```text
BPMN
DMN
自定义轻量 Workflow DSL
```

## 18.7 开源策略

待确认：

```text
Personal / Community Edition 是否真正开源？
采用 MIT、Apache-2.0、AGPL 还是 source-available？
企业模块如何闭源或商业授权？
插件市场是否允许闭源插件？
是否需要贡献者协议 CLA？
```

## 18.8 个人版本地代码执行边界

待确认：

```text
是否默认关闭 Developer Mode？
是否允许 AI 触发本地脚本？
远程访问个人版时是否禁用 Local Action Runner？
是否提供脚本权限声明标准？
是否提供内置沙箱或仅做风险提示？
```

## 18.9 企业版插件运行时

待确认：

```text
企业版优先支持 Wasm、Container 还是 HTTP Connector？
插件签名机制如何设计？
ActionHandler 审批发布流程如何设计？
是否需要插件 marketplace 审核机制？
```

## 18.10 设备控制与 SafetyProfile

待确认：

```text
是否将 Device / Thing 作为内置 Topic 模板？
是否支持 OPC UA / MQTT / Modbus / HTTP Gateway？
是否需要 Edge Agent？
哪些动作必须强制本地确认或双人审批？
```

---

## 18.11 Context Hub 与 ContextScope 细节

待确认：

```text
哪些 Topic 默认具备 ContextHubCapability？
MVP 中是否只让 Project 作为 Context Hub？
ContextMembership 物理上是否完全使用 ConnectionEdge 存储？
是否需要单独 context_memberships projection？
ContextScope 的权限继承规则如何设计？
是否允许一个 Entity 没有任何 ContextScope？
是否需要限制单个 ContextScope 的成员数量以避免超级节点？
Context-aware AI retrieval 的默认 depth / member limit 是多少？
```


## 18.12 Derivation / Calculation Engine

待确认：

```text
Derivation Engine 是否作为独立模块命名，还是继续沿用 Calculation Engine？
MVP 是否实现 DerivedValueOverride？
是否先支持 displayLatex + executableDsl 两字段？
是否需要 MetricRegistry 独立 collection？
AI inference 的审批门槛如何定义？
```
# 19. 术语表

## Topic

对象类别 / 类型 / 语义协议，例如 Customer、Employee、Task。

## Entity

Topic 下的具体对象，例如 Customer:Acme、Employee:张三。

## PropertyDefinition

属性定义，例如 prop.customer.name。

## PropertyValue

某个 Entity 的具体属性值，例如 Customer:Acme.name = Acme。

## ConnectionType

正式关系类型，例如 Customer --HAS_PROJECT--> Project。

## ConnectionEdge

具体关系实例，例如 Customer:Acme --HAS_PROJECT--> Project:ERP重构。

## ConnectionDraft

自然语言或 AI 生成的候选关系，尚未成为正式事实。

## Action

对象可执行的业务动作，例如 complete_task、approve_contract。

## Workflow

流程定义或流程实例。Task 可以引用 Workflow，但 Workflow 不嵌死在 Task 里。

## GovernanceProfile

规范强度配置，决定哪些字段、关系、证据、流程在什么阶段必须满足。

## Policy

权限与策略规则，控制谁可以读、写、执行、遍历和总结。

## TrustEvent

所有正式写操作生成的可信事件，用于审计、追溯、重放和防篡改。

## Calculation

派生事实的统一计算定义，例如客户健康分、项目风险分。

## Projection

从事件流生成的读模型，用于高性能查询和 AI 上下文获取。

## ResourceBinding

把文件、对象存储、代码仓、外部 SaaS 对象绑定到 Entity。

## MCP Gateway

向 AI 暴露 Resources、Tools、Prompts 的安全接入层。

## EditionProfile

定义当前运行版本是 Personal / Community 还是 Enterprise，以及默认启用哪些模块与安全策略。

## RuntimePolicyProfile

定义 ActionHandler 执行代码、访问网络、访问文件系统、访问设备、读取 secret、是否需要审批和沙箱的运行时策略。

## ActionHandler

Action 的执行实现。ActionDefinition 表示动作语义，ActionHandler 表示如何执行该动作。

## Local Action Runner

个人版中的本地动作运行器，可在显式 Developer Mode 下执行本地脚本、命令或程序。

## Governed Action Runtime

企业版中的受控动作运行时，只允许执行经过审批、签名、沙箱化和权限声明的 ActionHandler。

## PluginManifest

插件包声明文件，描述插件包含哪些 ActionHandler、需要哪些权限、运行时是什么、代码包 hash 和签名是什么。

## RuntimeEvent

普通业务事件或运行事件，例如文件上传、设备温度变化、客户风险变化，可触发 Automation。

## SafetyProfile

高风险动作的安全配置，尤其适用于设备控制、机械动作、门锁、阀门、机器人等物理世界动作。

## AutomationRule

事件驱动自动化规则，典型形式是 `When Event / If Condition / Then Action`。

---

## Context Hub

上下文核心节点。本质上仍然是 Entity，但具备 `ContextHubCapability`，可以作为某个局部网络的锚点，例如 Project、Customer、Machine、Home、NAS。

## ContextScope

由 Context Hub 提供的局部网络范围，定义哪些 Entity 属于该上下文，以及默认展开、权限继承和 AI 检索规则。

## ContextMembership

Entity 与 ContextScope 的成员关系。可以表达 primary、secondary、reference、temporary 等归属类型。

## Context Edge

用于让 Entity 接入局部网络的关系，例如 IN_CONTEXT、PART_OF、BELONGS_TO。

## Semantic Edge

表达明确业务语义的关系，例如 BLOCKED_BY、EVIDENCE_FOR、RESPONSIBLE_FOR。

## Operational Edge

服务流程、动作、事件链路的关系，例如 PART_OF_WORKFLOW、TRIGGERED_BY、PRODUCED_OUTPUT。

## Inferred Edge

系统推断或投影生成的关系，例如 SAME_CONTEXT、POTENTIALLY_RELATED。默认不应作为正式事实，除非经过确认或治理升级。

## Derivation Engine

统一派生事实引擎。负责公式计算、聚合统计、图查询派生、规则判断、AI 推断等，不负责人工操作和外部副作用。

## CalculationHandler

派生计算的执行实现。可以共享 Plugin Runtime，但默认只读输入、无外部副作用，并必须记录 CalculationRun。

## CalculationDraft

AI 或人生成的计算草案，尚未成为正式 CalculationDefinition。

## FactKind

PropertyValue 的事实类型，用于区分 manual_fact、action_fact、external_fact、calculated_fact、ai_inferred_fact、override_fact、certified_fact。

## DerivedValueOverride

对派生值的显式人工覆盖记录，必须包含原因、有效期、审批和 TrustEvent。

## Ad-hoc Analysis

AI 或用户发起的一次性分析，不写入正式指标，不等同于正式 Calculation。

## Official Calculation

经过验证、审批、版本化并进入 Metric / Calculation Registry 的正式派生指标。

# 20. 变更记录

## v0.4 - 2026-07-02

重新定义 Action 与 Derivation / Calculation 的边界：

```text
Action = 改变事实 / 产生副作用 / 推进状态
Derivation / Calculation = 基于已有事实推导新事实
```

新增设计内容：

```text
FactKind
Derivation Engine
CalculationExecutionPolicy
CalculationDraft
CalculationHandler
DerivedValueOverride
Formula Studio / Derivation Studio
LaTeX 展示公式 + DSL / AST 执行公式
AI 生成公式草案流程
Ad-hoc Analysis vs Official Calculation
Metric / Calculation Registry
calculated / reported / effective 三值模型
```

核心结论：

```text
人工事实、流程状态、操作性事实必须通过 Action 更新。
派生事实必须通过 Derivation / Calculation Engine 生成。
ActionHandler 和 CalculationHandler 可以共享 Plugin Runtime，但不能混淆语义。
AI 可以帮助生成和测试 CalculationDraft，但不能直接发布正式 CalculationDefinition。
派生值不应被普通 update_property 直接覆盖，应通过 DerivedValueOverride 或 reported/effective 模型处理。
```

## v0.3 - 2026-07-02

新增 Context-first Graph 设计：

```text
Context Hub / Context Anchor / 上下文核心节点
ContextScope
ContextMembership
Context Edge / Semantic Edge / Operational Edge / Inferred Edge
ContextHubCapability
Context-aware graph traversal
Context-aware AI retrieval
```

核心结论：

```text
新增 Entity 时，不要求连接所有相关节点。
Entity 只需要先接入一个或少数几个 Context Hub，就成为局部网络的一部分。
直接 Entity-to-Entity 连接只用于表达明确、高价值、可治理的强语义关系。
不要自动创建大量 RELATED_TO 边。
Context Hub 本质上仍然是 Entity，不是传统树状父节点。
```

对 MVP 的影响：

```text
Project 应作为第一批 Context Hub 验证对象。
Task / Document / Risk 可以通过 IN_CONTEXT 加入 Project Context。
get_entity_context(Project) 应优先读取 ContextScope 成员，再展开强语义边。
```

## v0.2 - 2026-07-02

扩展系统定位与商业模式：

```text
从 AI 原生企业对象图谱系统
升级为 AI 原生通用对象图谱运行平台
```

新增设计内容：

```text
Personal / Community Edition
Enterprise Edition
Shared Object Kernel + EditionProfile
RuntimePolicyProfile
Local Action Runner
Governed Action Runtime
ActionDefinition / ActionHandler 分离
Plugin / Extension Runtime
PluginManifest
Event Engine
Automation / Flow Engine
SafetyProfile
Secret / Credential Manager
Trust-lite vs Trust Enterprise
开源 / open-core 策略
版本能力矩阵
```

核心结论：

```text
个人版卖自由，企业版卖信任。
个人版可在 Developer Mode 下允许本地任意代码执行。
企业版默认禁止任意代码执行，只允许受治理 ActionHandler。
两者共享对象图谱内核，不维护两套系统。
```

## v0.1 - 2026-06-29

初版设计文档，整理目前讨论共识：

```text
系统定位
核心原则
Topic / Entity 模型
定义和值分离
强类型 Connection + 候选关系
Workflow 独立建模
Action 驱动状态变化
Trust Gateway
Calculation Engine
Governance 分级
MongoDB 第一版存储建议
模块划分
MVP 范围
Codex 实现约束
测试场景
```

