# Trust Event Store Port

> 对应未来文件：`backend/src/ports/trust_event_store.rs`

## 职责

持久化 append-only TrustEvent，并通过 expected sequence/previous hash 对链尾并发仲裁；支持审计读取和 projector replay。

## 数据结构与不变量

```rust
pub struct AppendExpectation {
    tenant_id: TenantId,
    stream_id: EventStreamId,
    expected_sequence: EventSequence,
    expected_previous_hash: Option<ContentHash>,
}

pub struct EventReadQuery {
    tenant_id: TenantId,
    stream_id: EventStreamId,
    after_sequence: Option<EventSequence>,
    limit: PageLimit,
}

pub struct TargetEventQuery {
    tenant_id: TenantId,
    target: TargetRef,
    phases: BTreeSet<TrustEventPhase>,
    cursor: Option<Cursor>,
    limit: PageLimit,
}
```

- 只提供 append，不提供 update/delete。
- `(tenant, stream, sequence)`、event ID、event hash 唯一。
- phase-specific append 必须同时匹配 capability 的 tenant/operation/stream、pending event 的 phase/ID/hash、expected sequence 和 previous hash。
- concrete Store 在读取 chain head 或尝试 append 前，必须使用 bootstrap 注入的 `TrustAppendCapabilityVerifier` 验证 capability authenticator、expiry 与实际 tenant/operation/stream；不能只读取 capability 的 private fields 或相信 Rust 类型名。
- `AppendedIntentEvent/AppendedResultEvent` 不能由 trait caller 或 Gateway 构造；concrete Store 只有在 durable write 成功，或按 event ID 精确回读并确认内容完全一致后，才可调用其私有 `TrustAppendReceiptIssuer`。
- 按 stream 读取严格有序，cursor 不跳 tenant。
- Store 不负责构造/修正 event hash；错误 event 应拒绝而非自动重算。

## 接口伪代码

```rust
#[async_trait::async_trait]
pub trait TrustEventStore: Send + Sync {
    async fn chain_head(&self, access: &TrustAppendCapability,
                        key: &TenantStreamKey)
        -> Result<Option<ChainHead>, TrustEventStoreError>;
    async fn append_intent(&self, access: &TrustAppendCapability,
                    event: &PendingIntentEvent,
                    expected: AppendExpectation)
        -> Result<AppendedIntentEvent, TrustEventStoreError>;
    async fn append_result(&self, access: &TrustAppendCapability,
                    event: &PendingResultEvent,
                    expected: AppendExpectation)
        -> Result<AppendedResultEvent, TrustEventStoreError>;
    async fn get_event(&self, access: &AuthorizedRead,
                       key: &TenantKey<TrustEventId>)
        -> Result<Option<TrustEvent>, TrustEventStoreError>;
    async fn get_event_for_recovery(&self, access: &SystemReadCapability,
                       key: &TenantKey<TrustEventId>)
        -> Result<Option<TrustEvent>, TrustEventStoreError>;
    async fn read_stream(&self, access: &AuthorizedQuery<EventReadQuery>)
        -> Result<Page<TrustEvent>, TrustEventStoreError>;
    async fn list_for_target(&self, access: &AuthorizedQuery<TargetEventQuery>)
        -> Result<Page<TrustEvent>, TrustEventStoreError>;
}
```

capability verifier 与 receipt issuer 都不是 trait 方法、关联类型或可返回依赖。library-private bootstrap 将 `TrustAppendAuthority` 一次性 domain-separated split 后，把 capability verifier + receipt issuer move 进 concrete adapter，把 capability issuer + receipt verifier move 进 Gateway。Gateway 只持有 `T: TrustEventStore`，不能取得或 downcast 出 Store-side handle。Adapter 调用 receipt issuer 时传入 pending event 与从数据库 acknowledged insert/精确幂等回读映射出的 `DurableAppendIdentity`；issuer 再次核对 tenant、operation、stream、event ID 和 hash 后返回带 Trust-local authenticator 的 phase-typed receipt。

## 可见性矩阵

| 内容 | 可见性 | 原因 |
|---|---|---|
| trait/query/expectation/error | `pub` | Trust 编排与 adapter |
| append | `pub` SPI，但仅 Trust 流程持有调用依赖 | crate 架构约束 |
| TrustAppendCapabilityVerifier | 不属于 trait；concrete adapter private field | 验证 Gateway 签发的实际 append scope，不向 caller 暴露 |
| TrustAppendReceiptIssuer | 不属于 trait；concrete adapter private field | 只证明 durable adapter append，不向 Gateway/caller 暴露 |
| production authority wiring | private sealed factory；`cfg(test)` 可有独立 helper | 普通 crate 模块不能取得 production 配对 handle |
| raw event collection | adapter private | 禁止绕过 append invariant |
| update/delete | 不存在 | append-only |

## 依赖允许与禁止

允许依赖 Trust domain、permission wrapper、分页。禁止依赖 Mongo transaction/change stream、HTTP、projection；Store 不直接修改 Entity。

## 读写流程与并发

TrustGateway 用同一 stream-bound `TrustAppendCapability` 读取 chain head 和执行 phase-specific append；普通业务 `AuthorizedRead` 不参与内部链尾仲裁。Concrete Store 每次先使用私有 capability verifier 验证实际 scope，在 durable 成功后才使用私有 receipt issuer 返回 receipt；Gateway 只能把按值取得的 `PendingIntentEvent + AppendedIntentEvent` 消费为 `RecordedIntent`，把 `PendingResultEvent + AppendedResultEvent` 消费为 committed receipt 或 verified failed append，自身不能制造 appended receipt。两个并发 writer 只有一个 CAS 成功；失败者必须重新验证业务 expected state，不能只换 sequence 重试。projector 按 sequence 幂等消费，使用 checkpoint 恢复。

## 非目标

- 不更新 current state 或 projection。
- 不做外部锚定/HSM。
- 不把普通 runtime log 混入 trust chain。

## TODO

- chain head 读 + append 是否必须单 port 原子方法；推荐 append expectation 足够。
- operation idempotency key 的唯一索引。
- accepted/committed/failed 多事件模型。
- stream 分片和跨 stream operation。
- retention 永久性、导出和审计访问策略。
