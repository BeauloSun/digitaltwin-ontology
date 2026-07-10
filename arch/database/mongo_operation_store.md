# Mongo Operation Store / Outbox

> 对应未来文件：`backend/src/adapters/mongo_operation_store.rs`
> 状态：架构草案；实现 `OperationStore` 与 `OperationOutbox`。

## 职责

- 在 `trust_operations` 中完成 idempotency reservation、CAS transition、recovery lease。
- 在 `operation_outbox` 中完成内部 lifecycle/committed-mutation envelope 的幂等 enqueue、lease batch 和 consumed/failure 状态。
- 将 Mongo 错误映射为数据库无关 OperationStore error。

## 物理结构

`trust_operations`：

```text
tenant_id
operation_id
idempotency_scope
idempotency_key_hash
command_hash
reservation_fingerprint
state
accepted_at / completed_at?
correlation_id
progress_basis_points? / retryable? / public_error_code?
target_kind / target_id
expected_aggregate_version?
applied_aggregate_version?
intent_event_id?             # reservation 后为空，intent append 成功后 CAS 回填
result_event_id?
replay_response_ciphertext?
replay_response_schema_version?
receipt_fields?
recovery_plan_kind?
recovery_plan_ciphertext?
recovery_plan_hash?
recovery_plan_schema_version?
domain_post_commit_tasks[]    # marker/schema/ciphertext/payload+task fingerprint
pending_post_commit_markers[]
required_projection_barriers[]       # immutable original set
pending_projection_barriers[]
acknowledged_projection_barriers[]
committed_outbox_enqueued
revision
retry_count
lease_owner? / lease_token_hash? / lease_expires_at?
created_at / updated_at
document_schema_version
```

`operation_outbox`：

```text
tenant_id
outbox_event_id
operation_id
partition_id                 # deterministic hash(tenant,outbox_event_id) % configured_count
kind                       # lifecycle(kind) | committed_mutation(kind)
target_kind / target_id
aggregate_version?
source_kind                # trust_event | operation_state
source_event_id? / source_stream_id? / source_sequence? / source_event_hash?
source_operation_revision?
required_projection_barriers[]
internal_payload
payload_schema_version
attempts
lease_owner? / lease_token_hash? / lease_expires_at?
consumed_at?
last_error_code?
created_at / updated_at
document_schema_version
```

## 索引

权威索引在 `mongo_schema_indexes.rs`。必须至少有：

```text
UNIQUE(tenant_id, operation_id)
UNIQUE(tenant_id, idempotency_scope, idempotency_key_hash)
(tenant_id, state, updated_at, operation_id)
(tenant_id, target_kind, target_id, state, updated_at, operation_id)
UNIQUE(tenant_id, outbox_event_id)
(tenant_id, partition_id, consumed_at, lease_expires_at, created_at, outbox_event_id)
```

## 并发与幂等

- reservation 使用 unique index；冲突后读取并比较 command hash。reservation 只接受 `AuthorizedCommandContext`，发生在 intent append 之前。
- unique insert 的 winner 获得带 lease/nonce 的 `OperationReservationProof`；loser 只获得 ExistingInProgress/Completed，不获得 proof。数据库只保存 reservation token hash，明文/签名 proof 仅返回 owner 一次。
- concrete adapter 构造时必须获得独占的 `OperationProofIssuer`、只验证的 `Arc<AuthorizedReadVerifier>`、`Arc<ProjectionCapabilityVerifier>`、`Arc<OperationOutboxCapabilityVerifier>`、`Arc<OperationOutboxWorkerCapabilityVerifier>`、`Arc<SystemCapabilityVerifier>` 和 `Arc<dyn Clock>`；issuer按同一次durable read签发reservation/replay/recovery-resume proof。producer/worker outbox issuer从不注入adapter；read issuer只在PermissionService。所有 capability/lease deadline与`completed_at`都使用adapter clock，任何port caller都不能提交`now`。
- AwaitingAuthorizedRetry + 同 idempotency/command hash 可用 revision CAS reacquire 原 operation ID并签发新 proof；不同 actor/scope/hash 或 live lease 一律不能接管。
- intent append 成功后，以 operation revision CAS 回填 `intent_event_id`；只有 append 返回值可用于该转换。
- transition filter 包含 tenant、operation ID、expected state/revision。
- `commit_result` 原子保存 result event/receipt/encrypted replay response、domain marker set，并把输入 barrier集合同时写为 immutable `required_projection_barriers` 与 `pending_projection_barriers`，把 `acknowledged_projection_barriers` 初始化为空；随后强制加入 `CommittedOutboxEnqueued` marker并进入 PostCommitPending。只有其他 domain marker清空后才允许 enqueue；outbox document 的 barrier set必须与 immutable required set完全一致，durable enqueue后才ack基础marker。任意 durable read/rehydration都验证 `required = pending ∪ acknowledged` 且交集为空。marker清空时 pending barrier非空进入Projecting，否则直接Completed并由 adapter clock写completed_at。
- 每个非保留pending domain marker同时保存一个 `DurablePostCommitTask`；codec重算marker/schema/ciphertext hash/payload fingerprint，map keys必须与pending domain marker exact一致。replay proof覆盖typed task fingerprint map，replay ref只带仍pending tasks，不能仅凭marker enum恢复callback。
- `ack_projection_barrier` 先取 adapter clock 的 `now`，用注入的 `ProjectionCapabilityVerifier` exact-verify capability 的 source operation/tenant/target/stream/sequence与destination tenant/projection ID/kind/subject及expiry，再执行单document CAS/pipeline update。filter 必须同时匹配 tenant、operation ID、barrier存在于 immutable required set、barrier存在于 pending set、state属于 `PostCommitPending | Projecting`；update 原子 `$pull` pending、`$addToSet` acknowledged、revision+1，并按更新后的两个集合重算状态：pending marker非空保持PostCommitPending；marker空但pending barrier非空为Projecting；二者都空才Completed并写 Store-clock completed_at。这样 worker可在 outbox enqueue 后、Gateway ack `CommittedOutboxEnqueued` 前完成 projection而不误报冲突。CAS loser重新读取：只有 barrier属于 original required且已在acknowledged时返回AlreadyAcknowledged；从未声明的 barrier、partition invariant破坏或 Completed仍含pending都返回IntegrityViolation。
- marker ack 与 barrier ack 都必须用 revision CAS；任一方因另一方先更新而成为 loser 时，重新读取并按上述partition/state table重试，不能用旧snapshot整体替换数组。最终一次成功update负责写Completed/completed_at，因此无论交错顺序都收敛到相同状态。
- replay `result_fingerprint` 必须按 core 的 versioned canonical rule 覆盖 tenant/operation/target、result event、receipt、response ciphertext hash 与 schema version；proof 另外签名绑定当前 revision 和当前 pending marker set。读取与签发使用同一 snapshot，Gateway 会独立重算。`OperationReplayRef::checked_from_durable` 从该 snapshot复制 state、winner accepted/completed time、correlation ID与 immutable original required barrier全集；即使Completed时pending已空也能完整恢复原 OperationReceipt。
- `get/get_status` 使用显式 `(tenant_id, operation_id)` key。adapter从实际 key 构造 `TargetRef::Operation`/`ResourceDescriptor`，用注入的 `AuthorizedReadVerifier`、exact `ReadOperationStatus` action和自身 clock核验 tenant/resource/expiry后才 point-read；不能用 capability tenant替代key tenant，不能只验签不比target。`get_status` 只映射state/timestamps/correlation/progress/retryable/public error allowlist；不得把target、recovery envelope、lease、barrier或Trust IDs复制进status snapshot。`accepted_at/correlation_id`在reservation winner insert时写入且不可更新。
- 多记录 operation 在首次 current-state mutation 前以 revision CAS 写入 encrypted `RecoveryPlanEnvelope`；outer record 只保存 kind/schema/ciphertext/由 protector 计算的 plan hash。读取恢复时以完整 `RecoveryPlanBinding` 重新核对 tenant/operation/command/intent/target/kind/schema，由 core protector 解密并验证逐-step descriptor/fingerprint；Mongo adapter 不解析或重写 step payload。
- lease 使用单 document find-and-update；token 只存 hash，返回明文一次。
- recovery candidate scan 不授予所有权；`acquire_recovery_lease` 只允许在无 lease 或旧 lease 已到期时，以 revision 原子 find-and-update，禁止到期前提前 takeover。返回的 lease fingerprint 覆盖 tenant/operation/revision/owner/token hash/deadline；`transition_recovery` 必须同时匹配 token hash/owner/expiry。
- `load_leased_for_recovery` 再次匹配 tenant、operation、revision、lease owner/token hash、未过期时间并返回最新 operation；不接受仅凭 scan 得到的 `PendingOperation`。replay proof 的 descriptor 还绑定当前 operation revision、result fingerprint 和当时仍 pending 的 marker set。
- leased read返回明确 `NeedsCurrentState/ExistingPostCommit/Projecting`，并由Store-side issuer从同一snapshot签发 `OperationRecoveryResumeProof`；descriptor绑定lease/revision/state、result、pending marker+typed task fingerprints和barrier fingerprint。adapter使用自身clock验证lease，caller不传now。
- `assess_target_activity(SystemReadCapability(ObjectMaintenance), targets)` 只接受同 tenant exact `{Upload(upload_id), Resource(reserved_resource_id)}` target set，使用 tenant+target/state 索引和 versioned core non-terminal state set。存在记录返回 `Active`；达到 result cap/截断、state-set version 不明、read concern 无法形成可信 snapshot或完整性异常返回 `ManualReview`。只有完整空结果才能构造 `Quiescent(OperationQuiescenceEvidence)`；adapter 按 core canonical descriptor 重算 fingerprint，覆盖 targets、state-set version、observed/valid time 和 `result_truncated=false`，且不读取 Resource collection。
- 超时结果未知时按稳定 ID 读取确认，不生成新 operation/event。
- enqueue 相同 event ID + 相同 payload hash 为幂等成功，不同 payload 为完整性冲突。
- `enqueue` 用adapter clock和 `OperationOutboxCapabilityVerifier` 从actual event重建tenant/operation/event ID/stable kind/source result/schema/fingerprint并exact-verify non-Clone producer capability；`lease_batch/mark_consumed/mark_failed` 只接受另一套 `OperationOutboxWorkerCapability`，用worker verifier绑定tenant/worker/partition并核对durable lease。两类capability权限不互换，所有 `SystemWriteCapability` 都拒绝。
- `partition_id` 由versioned canonical `(tenant_id, outbox_event_id)` 与启动时固定partition count确定性派生；producer不能指定。worker query/filter必须含capability中的exact partition，变更partition count需要显式migration，不能滚动期间混用算法。
- outbox document 是内部 `OperationOutboxEvent`，不能使用公开 `RuntimeEventType`，也不能原样发布到 SSE。
- committed mutation 必须保存完整 Trust source stream/sequence/hash；lifecycle accepted/failed 使用 Trust source，progress 可使用 operation revision。ProjectionWriteCapability 只能从 committed mutation 的 Trust source 签发。
- 所有影响 required projection 的 upsert 使用 `writeConcern: { w: "majority", j: true }`；最后一次 barrier/marker把 operation置Completed也使用同等或更强 write concern，且只发生在 projection write 已成功返回之后。`get_status` 使用 `readPreference=primary, readConcern=majority`。因此一旦普通状态读取观察到Completed，先发生的 required projection写已 majority committed；配合 Graph normal read 的同一 strong profile形成MVP read-your-write闭环，不依赖进程内cache或客户端sleep。

## 可见性与依赖

- concrete store 与构造器 `pub(crate)`；document/codec/filter private。构造器需要 library-private bootstrap 提供 Store-side `OperationProofIssuer`、read/projection/outbox/system `Arc` verifier、adapter clock与Mongo strong consistency profile，不接受普通 signer、任一outbox/projection issuer或caller clock参数。
- 本文件包含 private `AeadRecoveryCipher`（实现 raw-byte `RecoveryCipher`）；它只处理 versioned AEAD key ID/nonce/AAD/ciphertext，不构造 `RecoveryPlanEnvelope`、`OperationRecoveryPlan` 或 `VerifiedRecoveryPlan`。core `RecoveryPlanProtector` 负责 envelope、limits、outer hash和逐-step fingerprint验证；`seal` 内部计算 hash，不接受 caller-supplied claimed hash。
- adapter module 提供唯一 `pub(crate) fn build_recovery_cipher(resolved_keys: SecretBytes) -> Result<impl RecoveryCipher, RecoveryCipherConfigError>` opaque factory。library-private bootstrap 可以持有返回值并构造 `RecoveryPlanProtector`，但不能命名 concrete cipher、读取 key bytes或取得 encrypt/decrypt 之外的接口；binary/HTTP/worker 不可见该 factory。
- 依赖 core operation ports、MongoContext、schema constants、Mongo driver。
- 不依赖 HTTP、EntityService、Projection implementation 或 S3 client。

## 事务边界

Mongo transaction 可作为部署能力优化，但 core 正确性不能默认依赖。若不用 transaction，TrustGateway 的每一步都必须有稳定 marker，recovery 能区分未执行、已执行和结果未知。

## 非目标

- 不追加 TrustEvent；由 MongoTrustEventStore 负责。
- 不执行 projector 或发布 SSE。
- 不保存客户端 raw token、完整敏感 command 或 exception stack。

## TODO

1. 与 TrustEvent append 使用 transaction 的可选实现。
2. Recovery/outbox lease 的时间和 clock skew。
3. Payload 大小上限与外部 payload reference。
4. Consumed outbox retention 与 dead-letter 运维接口。
