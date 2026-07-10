# MongoTrustEventStore 设计

> 对应未来文件：`backend/src/adapters/mongo_trust_event_store.rs`
>
> 状态：架构草案，待 review。本文按“TrustEvent 是正式 mutation 的 operation ledger”设计；MVP 当前聚合状态仍是业务读取事实源，不采用完整 Event Sourcing。

## 1. 职责

`MongoTrustEventStore` 是 append-only 可信事件持久化 adapter，负责：

- 按 tenant 和 event stream 顺序追加 TrustEvent。
- 使用 expected sequence 与 previous hash 做并发仲裁和 hash-chain 连续性检查。
- 按 stream 顺序读取事件，用于 projector replay。
- 按 target entity 和时间分页查询审计历史。
- 保存事件内容哈希、状态前后哈希、actor、policy/governance decision 等证据。
- 保证同一事件重复提交不会产生重复记录。
- 与独立 `MongoOperationStore` 协作；本 adapter 不实现可变 operation/outbox document。

该 adapter 不直接修改 Entity、Connection 或 Projection；当前状态由 TrustGateway 编排对应 Store CAS 写入。Trust ledger 用于审计、幂等判断和崩溃恢复，但 MVP 不承诺仅靠它重建全部领域状态。

## 2. 物理结构

Collection：`trust_events`。

建议 document：

```text
_id
tenant_id
event_id
event_stream_id
sequence
operation_id
phase                       # intent | result
outcome?                    # committed | failed；仅 result
operation_type
actor_id
actor_type
target_kind?
target_id?
command_hash
authorization_fingerprint
before_state_hash?
after_state_hash?
policy_decision?
governance_decision?
workflow_context_id?
previous_event_hash?
event_hash
signature?
attestation_ref?
payload_or_payload_ref?       # 原始 payload 是否保存待安全 review
created_at
document_schema_version
```

事件内容一旦成功追加，不允许 update 或 delete。密钥、访问 token 和敏感原文不得写入事件 payload。

Operation projection 使用独立 collection `trust_operations`；字段、recovery plan、reservation/lease 与索引的唯一权威设计是 `mongo_operation_store.md` 和 `mongo_schema_indexes.md`，本文件不复制第二份 schema。

## 3. 索引摘要

```text
UNIQUE(tenant_id, event_id)
UNIQUE(tenant_id, event_stream_id, sequence)
UNIQUE(tenant_id, event_hash)
(tenant_id, target_kind, target_id, created_at, event_id)
(tenant_id, operation_id, phase, event_id)
(tenant_id, operation_type, created_at)
(tenant_id, previous_event_hash)

trust_operations:
  UNIQUE(tenant_id, operation_id)
  UNIQUE(tenant_id, idempotency_scope, idempotency_key_hash)
  (tenant_id, state, updated_at, operation_id)
  (tenant_id, target_kind, target_id, state, updated_at, operation_id)
  (tenant_id, lease_expires_at, operation_id)
```

所有 tenant 事件查询必须带 `tenant_id`。不为 TrustEvent 配置 TTL。

## 4. 接口映射

```rust
pub(crate) struct MongoTrustEventStore {
    context: Arc<MongoContext>,
    capability_verifier: TrustAppendCapabilityVerifier,
    receipt_issuer: TrustAppendReceiptIssuer,
}
```

两个 handle 由 library-private bootstrap 从一次性 `TrustAppendAuthority` 做 domain-separated split 后按 move 语义注入；Gateway 只取得反方向的 capability issuer + receipt verifier。`MongoTrustEventStore` 不实现 handle getter，不允许从 store clone/downcast handle，Gateway 也只接收 `TrustEventStore` port。测试使用独立 authority。

预期操作：

```text
chain_head(TrustAppendCapability, tenant_stream_key)
append_intent(TrustAppendCapability, PendingIntentEvent, expectation)
append_result(TrustAppendCapability, PendingResultEvent, expectation)
get_event(AuthorizedRead, tenant_event_key)
get_event_for_recovery(SystemReadCapability(RuntimeRecovery), tenant_event_key)
read_stream(AuthorizedQuery<EventReadQuery>)
list_for_target(AuthorizedQuery<TargetEventQuery>)
verify_stream_segment(tenant_id, stream_id, range)

```

两个 phase-specific append 的输入 event 已经由 Trust Gateway 完成 canonical serialization 和 event hash 计算。adapter 首先调用 private `capability_verifier`：chain-head 路径验证实际 tenant/stream，append 路径再验证 pending event 的 operation；之后继续核对 phase/ID/hash、expected sequence 和 previous hash，不能自行改变事件内容。只有 Mongo acknowledged insert 成功，或唯一键/超时后的精确回读确认 tenant、operation、phase、stream、event ID、hash 与完整 canonical content 均一致后，adapter 才把数据库结果映射为 `DurableAppendIdentity` 并调用 private `receipt_issuer` 返回对应 typed receipt。Driver response、待写 document 或未确认 timeout 结果不能直接生成 receipt。chain head 不使用普通业务读 proof。

## 5. 事务与投影边界

基线只要求 Mongo 单文档原子更新和唯一索引，不要求跨 collection transaction：

```text
Trust Gateway reserve operation
  -> append intent TrustEvent
  -> CAS 更新 Entity/Graph/Registry 当前状态
  -> append committed/failed TrustEvent
  -> transition operation + outbox
  -> projector 更新可重建 Display/Search projection
```

intent 已写但当前状态未写、当前状态已写但 result 未写都由 operation recovery worker依据 operation marker 和 aggregate version修复。projection 失败只重试 projection，不能删除 TrustEvent 或回退已经提交的当前状态。

`UNIQUE(tenant_id, stream_id, sequence)` 负责并发竞争；同一 expected sequence 下只有一个不同事件能成功。

## 6. 可见性

- `MongoTrustEventStore`：`pub(crate)`。
- `TrustAppendCapabilityVerifier` / `TrustAppendReceiptIssuer`：仅为 `MongoTrustEventStore` private fields；constructor/wiring 不返回它们，adapter 也不提供 accessor。
- EventDocument 与 canonical BSON 映射：私有。
- core 只使用 TrustEvent/sequence/hash 的数据库无关类型。
- API 只能通过审计 service 获取经过权限过滤和脱敏的事件视图。

## 7. 依赖

- core TrustEventStore port、TrustEvent snapshot、stream cursor 类型。
- core `TrustAppendCapabilityVerifier`、`TrustAppendReceiptIssuer` / `DurableAppendIdentity`；两个 authority handle 只由 sealed composition wiring 注入。
- TenantId、TrustEventId、EventStreamId、hash/value object。
- `MongoContext`、schema/index constants。
- MongoDB driver、serde、canonical encoding/hash verification helper。

不依赖 EntityStore、GraphStore 或 ProjectionStore 的具体 adapter。

## 8. 错误、并发与幂等

- 同一 event ID/hash 和相同内容重复 append 经精确回读确认后，由 issuer 返回相同语义的 typed receipt，视为幂等成功。
- 同一 event ID 但不同内容返回 IntegrityConflict。
- sequence 唯一冲突返回 ConcurrentAppend。
- previous hash 不匹配返回 HashChainConflict。
- driver 超时后结果未知时，调用方使用 event ID 查询确认，不生成新 ID 盲重试。
- 未获得 acknowledged write 或精确幂等回读证据时禁止调用 receipt issuer；这是 adapter 的完整性错误，不得返回“可能已追加”的 receipt。
- 读取发现 sequence gap 或 hash 不连续时返回 IntegrityViolation 并触发告警。
- 任何错误响应都不得包含敏感 payload。

## 9. 非目标

- 不负责批准 TrustOperation。
- 不直接更新 current state 或 projection。
- 不提供事件修改、物理删除或普通 TTL 清理。
- 不把普通 RuntimeEvent 与 TrustEvent 混成同一语义；是否共用物理 collection 需另行设计。
- 不在 adapter 内实现 KMS/HSM/TPM。

## 10. TODO / 待 review

- 是否未来升级为完整 Event Sourcing；MVP 明确不以此为前提。
- 定义 canonical event serialization，确保跨版本、跨语言 hash 稳定。
- 定义 event stream 的边界：每 Entity、每 aggregate，还是 operation stream。
- 决定 payload 保存全文、加密内容还是只保存 hash + 外部证据引用。
- 定义签名/KMS 扩展点和密钥轮换后的验证方式。
- 设计 projector checkpoint、失败队列和 replay 运维接口。
- 与 `MongoOperationStore` 的 transaction/两阶段提交和 recovery marker 协议。
- 明确物理 migration 是否写 TrustEvent；建议进入独立 operational audit，不污染领域事件流。
