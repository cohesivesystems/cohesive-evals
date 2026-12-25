# What the durable shipping and Rust fulfillment tests establish

Both implementations need a stable way to recognize a repeated effect and recover a committed outcome. Their persistence and failure boundaries differ. **The current order rates cannot rank the engines.** The shipping probe crosses three delayed service boundaries and exercises ambiguous outcomes. The Rust fulfillment comparison changes business state through local commands.

## Map the execution contracts

| Question | .NET shipping with PostgreSQL | Rust fulfillment with PostgreSQL | Embedded Rust with SQLite |
| --- | --- | --- | --- |
| What is timed? | A started order through terminal completion, including reconciliation and resumes. Each service request has a 10 ms delay. | HTTP admission and polling for a terminal result. Three observations and three receipted commands on the successful path. | Asynchronous admission and dispatch on a single local host. The sustained study also drains outstanding work and WAL. |
| What proves progress? | A revisioned root and content-addressed pages containing the checkpoint, lease, inbox, activation evidence and receipts. Each read verifies the current pages. | A pinned deployment and invocation journal with ordered observations, a cursor and result. Stable task slots identify command receipts. | Durable invocation and observation records, entity updates and receipts through the local writer. Transactional admission counting tracks capacity. |
| What commits together? | Changed pages and the root update share one transaction. The separate HTTP service owns its effects. Payment can succeed before a local acknowledgement exists. | An entity mutation commits with its receipt. The co-commit experiment also advances the journal in that transaction when the storage authority permits it. | The writer can group independent jobs into one synchronous FULL transaction. The group must finish its commit before success is acknowledged. |
| What happens on retry? | The same request identity reconciles a lost response. Confirmed absence permits a new attempt. The test checks service history, activations, consumed replies and terminal replay. | A saved observation can be replayed. After an ambiguous entity commit, the task's receipt can establish the outcome. An intent alone cannot. | Replay restores pending work from local storage. The recovery study checks outcomes, inventory, reservations, receipts and observations after process termination. |
| What is the ownership boundary? | SDK worker leases and fences, a database clock and root compare-and-swap. The benchmark uses different orders per lane and a replacement worker after exit. | The comparison uses a single active dispatcher per deployment with bounded parallelism for disjoint work. Cursor checks alone do not qualify competing hosts. | Single host and a dedicated writer. Restart tests cover process loss with surviving storage. They do not establish power-loss or replicated failover behavior. |

In the Restate arm, Restate owns orchestration and journaling. The Rust handler shares the PostgreSQL business adapter and domain commands with the Cohesive arm. The successful-path fixture checks application results and receipt counts. It does not inspect Restate's internal journal or simulate the shipping worker's payment crash.

## Which changes transfer?

- **Checkpoint reuse is a local .NET optimization.** A decoded object can accelerate validation only after reading and verifying current storage. Clearing every cached entry must preserve outcomes. A SQLite WAL checkpoint moves log pages into the database and has a different role.
- **Co-commit needs one transaction owner.** For a local receipted entity write, the .NET SDK can already bind a worker fence to the transaction. That does not include an external payment service. Keep durable identity, reconciliation and explicit evidence when crossing authorities.
- **Batching must preserve decisions.** Grouped admission and coalesced reads are candidates for a separate study. Preserve one decision and ordered observation per logical step, stop at conflicts and never acknowledge an uncommitted group. The current benchmark does not exercise grouped admission.
- **Use the same failure cases before comparing rates.** Start with either identical local commands or identical remote services. Match acceptance, completion, concurrency, storage durability and evidence checks. Exercise duplicate admission, lost acknowledgement, confirmed absence, crash after effect, restart and terminal replay. Report unsupported cases separately. Compare competing-worker takeover only where both sides implement it.

## Evidence boundaries

The .NET [shipping fixture](../../matrix/Worker.cs), [HTTP ledger](../../matrix/Program.cs) and [restart checks](../../README.md#correctness-and-restart) define this workload. See the [PostgreSQL store](https://github.com/cohesivesystems/cohesive/blob/9b186974d1bce2d7e5ac1de926fa277649c8b391/src/adapters/Cohesive.Adapters.Postgres/PostgresProcessDurableStore.cs) and [worker fencing](https://github.com/cohesivesystems/cohesive/blob/9b186974d1bce2d7e5ac1de926fa277649c8b391/src/adapters/Cohesive.Adapters.Postgres/README.md#fenced-process-effect-commits) for the implementation boundary.

The Rust review covers the [serial PostgreSQL journal](https://github.com/cohesivesystems/cohesive/blob/fd422d3a41985ad239d6c607b9d897735b6d6a0c/rust/src/host/postgres/recovery.rs) and experimental changes in the separate local `benchmarks/order-fulfillment/runtime-performance/durable-rust` study. The comparison below identifies the reviewed files by SHA-256 prefix. Those local experiments were neither changed nor rerun for this study.

| Rust comparison artifact | Digest prefix |
| --- | --- |
| `README.md` | `189ad5830f3ca57d` |
| `postgres/optimization.patch` | `b2070ef8aea97d32` |
| `reads/README.md` | `cc7c8bc2764ccb64` |
| `admission/group.patch` | `dfd4b68c512f9cec` |
| `sqlite/adaptive/runtime.patch` | `fe575731899c94bb` |
| `sqlite/adaptive/README.md` | `b3f1fb9b70ecfcb3` |
