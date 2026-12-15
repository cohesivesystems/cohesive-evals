# Alchemy shipment recovery and history

[Issue #267](https://github.com/cohesivesystems/cohesive-evals/issues/267) tracks the native aggregate feasibility check. Run `sh run.sh` here with Node 24+, npm and Docker. The script builds a temporary copy of the [existing order model](../../conditions/alchemy/src/order.ts) with three initial units and the [native durability lock](../../durability/typescript/native/alchemy/package.json). It starts one disposable PostgreSQL 16 container with separate databases, then removes the container and build directory.

## What ran

Both implementations passed the same [HTTP assertions](check.mjs) on Node 26.3.1 with Alchemy 2.0.0-beta.88 and Effect 4.2.1. The fixture starts each order packed. The pack endpoint is setup only. The server accepts only trusted probe inputs by design.

* [Raw](raw.mjs) extends the row-lock and snapshot approach with a successful shipment ledger. The lock serializes commands for one order. The ledger enforces unique keys per order, records quantity and orders entries by sequence. A single transaction writes the ledger entry and snapshot. The unmodified starter has no such ledger.
* [Native](native.mjs) sends commands to Shipment using commandId and reads state from the aggregate. On restart the model gains a lazy History view keyed by Shipment. It reconstructs old shipments on first read. The [local host](host.mjs) supplies Alchemy's runner bootstrap on Effect Cluster SingleRunner. It relies on the pinned version's runtime flag and host registration contract. Requalify that integration when upgrading.

The server drops a committed response and the harness kills and restarts the application with the same database. Three concurrent retries of a separate one-unit command must all return the same receipt. Two distinct two-unit commands competing for three units must yield one success. Two fully shipped orders end in identical shipping states but must report different quantity sequences. One history spans the upgrade and the other predates it entirely.

This checks successful receipt replay within minutes, one process at a time and a post-commit disconnect. It does not measure model cost, multi-runner failover, retention expiry, rejected receipt replay or compatibility with the full fulfillment application. The native runner currently owns shipment state alone. Integrating inventory, submissions and SQL readers without two authorities for order state remains open.

## Proposed author sequence

Give each author only the current request. Freeze source and database after each step. Keep the requests independent of storage choices and grade only observable outcomes.

1. **Retry a shipment.** A handheld scanner sometimes loses its response. Give each shipment an order-scoped key. Return its original successful receipt on retry, even after the order closes. Reject a changed quantity under that key. Preserve the remaining quantity under competing scans.
2. **Explain a delivery.** Customer support wants an ordered packing slip for every order, including shipments before this release. Show the accepted quantities in commit order. Retries and rejected attempts must never appear. Include orders with identical final totals and different shipment sequences. The first task gives both implementations a reason to retain the successful facts.
3. **Notify a carrier.** Add a carrier feed covering existing and new shipments. Interrupt the service after the carrier accepts a shipment but before the response arrives. Require eventual delivery with stable shipment identifiers, one business effect at an idempotent carrier, and per-order ordering. Check an unrelated order can advance while one carrier call stalls. The [receiver fixture](receiver.mjs) now exercises this step.

Include a simple current-state read as a control. Report setup and feature deltas separately. Raw SQL may serve history directly from the same ledger, while the native condition may save application code on retries. Check both hypotheses before drawing conclusions about token usage.

## Outbox qualification

[Issue #268](https://github.com/cohesivesystems/cohesive-evals/issues/268) extends the same command, database and restart sequence. Run `sh run.sh` here. Allow about two minutes. The [six author requests](outbox-tasks.md) describe a future incremental study. This hand-written feasibility check combines them into three deployments after the shipment and history phases.

1. Add the carrier to six existing shipments across four orders. Return one 503 for order B. For A, apply its first shipment but withhold acknowledgement. Require B to finish in order while A stalls. Kill the producer with A pending.
2. Restart with billing and a revised shipment schema. Check billing can deliver both A shipments before unblocking the carrier. Demand a new attempt for the same carrier identity. Release the stall and require A's next delivery. Ship a new order, repeat the command, then try an invalid quantity.
3. Add analytics after the schema change. Require historical deliveries, then ship the last unit live. Check eight unique deliveries per subscriber in per-order sequence, including the actual winner of the race. Analytics gets null units for old events and "each" for new ones. Legacy recipients must never receive a unit field.

The receiver survives application kills. It records business effects by subscriber, order and shipment key. Duplicate HTTP attempts are allowed. The test checks order and payload stability at that receiver. It does not guarantee exactly one HTTP request or prove that an implementation never resends already acknowledged history. Each deployment makes an initial shipping read so the native model can start its backfill.

### Implementation size

Net physical lines relative to f4eaecf1, including comments and blank lines. Counts exclude shared fixtures, tests and build scripts. The [HTTP sender](delivery.mjs) adds 10 common lines to each. The build creates a second copy of the original order model with an optional unit field and a value for new events, using two substitutions for the native adapter.

| Adapter | Before | After | Adapter-only delta |
|---|---:|---:|---:|
| Raw SQL including [dispatcher](dispatch.mjs) | 50 | 116 | +66 |
| Native including unchanged 29-line [runner](host.mjs) | 71 | 84 | +13 |

The SQL implementation reuses the ledger. Two polling loops per subscriber claim different order cursors using SKIP LOCKED. Each holds a connection and transaction across an HTTP call bounded to four seconds. Losing the process releases the lock. This is inexpensive to implement at this scale but consumes connections under load. Each new subscription seeds cursors from existing orders. The native adapter registers a projection per subscriber and relies on the runtime for durable progress and backfill. It retries short failures in the handler. These are local single-process checks with one stalled key. No distributed worker, throughput, long outage or token consumption claims follow from them.

### Recovery evidence

The first native check missed a 25-second cutoff even though billing progressed. With a 95-second observation window, both adapters completed. In that run the combined carrier retry and billing checkpoint took 367 ms on SQL and 60,471 ms on native. The pinned Domain package sets a 60-second projection drain lease in src/DurableObjects.ts. The probe database showed a pending carrier wake at that boundary. The application was killed during the handler, so the lease outlived it.

The final check records the two times separately, measured from just before spawning the replacement process until the receiver observes the request. They include process startup and are single observations. The carrier time measures the first retry attempt, before its acknowledgement.

| Final run | Carrier retry | Billing second shipment for A | Unique effects | HTTP checks |
|---|---:|---:|---:|---|
| Raw SQL | 292 ms | 335 ms | 24 | Pass |
| Native | 60,423 ms | 753 ms | 24 | Pass |

Both passed under the extended observation window. A 25-second recovery objective would still fail on native in this scenario.

## Upstream Alchemy and Cohesive

[Issue #269](https://github.com/cohesivesystems/cohesive-evals/issues/269) reruns the above checks. From this directory, set COHESIVE_FEED to the absolute path of the coordinated eval-inspection-dc49608f SDK feed. This variant needs .NET 10 and GitHub CLI access to the public archive, or an absolute ALCHEMY_ARCHIVE path to an already downloaded copy.

```sh
UPSTREAM=1 ADAPTERS="raw native cohesive" sh run.sh
```

The default command remains the two published Alchemy adapters. [upstream.sh](upstream.sh) verifies the source archive SHA-256 and transpiles alchemy, @alchemy.run/domain and @alchemy.run/effect-cluster from [ef8d8df5](https://github.com/alchemy-run/alchemy/commit/ef8d8df51cf39002108fabf671d4a4a289a86e17) with the existing locked third-party dependencies. It uses the packages' publishConfig exports. This is a runtime probe, without a full upstream type check. The upstream local runner also needs the shared SQL client at join. The initial workspace export and missing SQL client setup failures were fixed before grading. Both TypeScript adapters in this run use that source revision.

| Same harness run | First carrier retry | Billing reaches second A shipment | Unique receiver effects |
|---|---:|---:|---:|
| Raw SQL | 300 ms | 348 ms | 24/24 |
| Native Alchemy, upstream | 10,416 ms | 610 ms | 24/24 |
| Cohesive dc49608f | 595 ms | 600 ms | 24/24 |

All passed the HTTP assertions. The earlier individual upstream and Cohesive checks also passed, with carrier retries at 10,541 and 725 ms respectively. The upstream PostgreSQL host provides instance-scoped leases. We no longer observe the published package's minute-long wait. These timings include startup. They do not isolate the cause of the remaining ten seconds or establish latency distributions.

[Cohesive](cohesive/Program.cs) uses an authored transition, the PostgreSQL entity repository and UpsertWithOutbox. The event payload is a versioned JSON string. The application scans retained commits for receipt replay and history. It chains deliveries per subscriber and order and persists acknowledgements in PostgreSQL. Restart scans from zero. This deliberately small implementation assumes one dispatcher process and retained history. Its full scans and unbounded per-key tasks need work before testing scale. The SDK does not supply this dispatch loop.

Physical source lines in the hand-written fixture, including blank lines and comments, excluding build scripts, generated copies, dependencies and evaluator code.

| Adapter | Files counted | Lines |
|---|---|---:|
| Raw SQL | order.ts, server.mjs, delivery.mjs, raw.mjs, dispatch.mjs | 229 |
| Native Alchemy | order.ts, server.mjs, delivery.mjs, native.mjs, host.mjs | 197 |
| Cohesive | Program.cs | 190 |

The 84-line inherited TypeScript model includes lifecycle behavior outside the probe and a raw helper unused by native. The C# program implements only the tested subset. These totals describe the files and cannot rank authoring efficiency. No model tokens were measured.

See [warehouse assignment](evolution.md) for a proposed schema evolution sequence with a simple additive control and a mixed-writer migration.
