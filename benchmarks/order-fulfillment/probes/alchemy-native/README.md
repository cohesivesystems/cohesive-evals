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

## Compact commands and six shipment implementations

[Evaluation #270](https://github.com/cohesivesystems/cohesive-evals/issues/270) adds a
[compact Cohesive implementation](cohesive-compact/Program.cs) alongside the retained
[original](cohesive/Program.cs). The six candidate implementations are conventional
TypeScript, Effect, Alchemy with SQL snapshots, native Alchemy, conventional C# and
compact Cohesive. This is a hand-written HTTP qualification of shipment changes.
The four-task fulfillment authoring study has separate starters and measures model usage.

Use the SDK checkouts at dc49608f and [5e0d8be7](https://github.com/cohesivesystems/cohesive/pull/855)
to build separate feeds. In each checkout run `COHESIVE_NUGET_LOCAL_FEED=/absolute/feed/path bash eng/pack-local.sh 0.1.0-eval.REVISION`
with the respective eight-character revision in place of REVISION. Then run here

```sh
COHESIVE_FEED=/absolute/original/feed COMPACT_FEED=/absolute/compact/feed \
  UPSTREAM=1 ADAPTERS='conventional-typescript effect raw native conventional cohesive cohesive-compact' sh run.sh
```

The conventional TypeScript and Effect variants import their own order logic and share
the same Fastify routes, SQL transaction and dispatch implementation as raw Alchemy.
[Conventional C#](conventional/Program.cs) uses Npgsql row locks, a shipment ledger, and
a per-subscriber acknowledgement table. Each run uses a fresh database per adapter.
The same [HTTP checks](check.mjs) and [receiver](receiver.mjs) apply to all seven.
The shared checks now retry a historical command and reject a conflicting quantity
after the unit field is introduced, in addition to replaying before the schema change.

### Compact implementation

The command compiles to a canonical transition plus typed event documents. Convention
names cover the first revision. The second pins the event ID and opts into reading the
exact original receipt. The operation key comes from the body. Authorization and HTTP
responses remain explicit. The fixed scope check is for this loopback fixture only.
Production hosts need a policy that authorizes the caller for each subject and replay.

A direct commit stores the order, operation receipt and publication together.
Subscriber positions are durable per subscriber and order. Workers replay from the
start on restart and skip acknowledged commits. Run one process per subscription.
The SDK bounds parallelism within a page. Slow calls can delay later pages, and
the history endpoint still scans the log. Receivers deduplicate delivery attempts.
The sample does not address distributed worker ownership, pruning or high throughput.

Two earlier versions failed qualification. In 5e87be7f an identical concurrent command
could miss the receipt, observe post-commit state and return KeyReused. The SDK added
an exact request lookup on direct commit conflict. In 21a40c4b the new transition
revision correctly rejected a different definition but the adapter could no longer
replay a previously accepted request. The opt-in prior reference permits a second
authorized read only. Reusing the key with different input still fails.

### Size accounting

The TypeScript SQL variants share 146 physical lines across server.mjs, delivery.mjs,
raw.mjs and dispatch.mjs. Add the inherited order.ts for each. Native includes 113 lines
across server.mjs, delivery.mjs, native.mjs and host.mjs plus its inherited order.ts.
Each C# entry counts Program.cs. Counts include blanks and comments, exclude generated
copies, project files, framework code and the common 185-line HTTP test. Full inherited
models contain additional actions. These counts describe the fixture and cannot predict
token use or comprehension. The earlier raw count above predates the adapter selector.

### Recovery trials

[Individual observations](recovery-270.csv) cover three fresh PostgreSQL 16 databases
per configuration. The compact matrix ran in the order 4, 2, 1, 2, 1, 4, 1, 4, 2.
Set `SUBSCRIBER_PARALLELISM` and `ADAPTERS=cohesive-compact` to reproduce a cell.
The other adapters ran in three different orders. Some series overlapped on the same
host. The first series predates the extra timer for order B, so its cells are empty.
All series include both post-upgrade key checks. Times include local process startup
for restart measurements. The timer for B starts at the first carrier request and ends
when B's second shipment reaches the receiver after its first shipment hit a 503.
This separates progress during an outage from recovery after a kill.

Each row passed 3 of 3 trials with 24 unique receiver effects per trial.
Times are medians in milliseconds. B has two observations for each non-compact
adapter and three per compact setting.

| Adapter | Physical lines | B finishes | Carrier retry | Billing ready |
|---|---:|---:|---:|---:|
| Conventional TypeScript | 157 | 291.5 | 128 | 171 |
| Effect | 194 | 291 | 209 | 254 |
| Alchemy SQL | 230 | 290.5 | 284 | 324 |
| Alchemy native ef8d8df5 | 197 | 259.5 | 10,426 | 613 |
| Conventional C# | 126 | 8,198 | 208 | 319 |
| Cohesive dc49608f | 190 | 255 | 500 | 504 |
| Cohesive 5e0d8be7, parallelism 1 | 109 | 8,509 | 520 | 522 |
| Cohesive 5e0d8be7, parallelism 2 | 109 | 258 | 563 | 572 |
| Cohesive 5e0d8be7, parallelism 4 | 109 | 256 | 540 | 543 |

Keep the compact SDK default of four for the next study. Two workers also let B
finish promptly while A was blocked. One worker serialized retries behind two
four-second timeouts. Conventional C# waits for a full batch on each poll and
showed a similar delay. The original Cohesive adapter has a slightly faster
median restart here. The compact adapter saves 81 application lines and avoids
application-owned delivery checkpoints. Three local trials cannot establish a
general throughput optimum or distinguish small latency differences reliably.

### Transfer to the authoring benchmark

Keep [#270](https://github.com/cohesivesystems/cohesive-evals/issues/270) open.
Coordinate one SDK, guide and tool pin with discovery before running authors.
For native Alchemy, the shipment aggregate starts with a fixed quantity. The
full starter needs to support arbitrary seeded quantities and make catalog,
fulfillment and shipping reads agree after a restart. Qualify those changes
before exposing the standard partial-release, remainder, ranked and dispatch-view
requests. Run identical model and effort settings with three independent sequences
per arm. Report setup failures separately, compare behavioral regressions at each
step and record uncached input, cached input, output, production and test line
changes. Keep an explicit Cohesive control on the same SDK to isolate the effect
of defaults from unrelated SDK changes.

## Subscriber startup and publish modes

The preceding size and recovery figures describe commit 42af0995. The compact
probe now starts subscriber tasks immediately after validating the store. Its
decoder, HTTP client and subscriber settings are independent of command authoring.
Already committed effects can reach receivers before the application accepts new
requests, even if a later command binding fails. Use late startup if publication
must wait for the whole application to be ready. Worker failures still stop the host.
The compact program now includes startup instrumentation and the order switch.

Run one cell from this directory using the compact feed above.

```sh
COMPACT_FEED=/absolute/compact/feed ADAPTERS=cohesive-compact \
  COMPACT_PUBLISH=r2r SUBSCRIBER_START=early sh run.sh
```

Choose `release`, `r2r` or `aot` for a self-contained Release publish on the
host RID. The standard fixture still uses framework-dependent Debug by default.
Set `SUBSCRIBER_START=late` to defer subscriptions until after HTTP startup.
The receiver starts the clock just before spawning the replacement process.
The first carrier request for A after restart ends the recovery interval, even
though the receiver withholds acknowledgement. Billing readiness measures the
second shipment for A. Neither measure includes publishing the executable.
The listening timestamp records Kestrel startup and can follow delivery.

### SDK phase profile

[Three diagnostic traces](profile-270.csv) use an isolated source export of
5e0d8be7, late startup and self-contained Release. Each entry is elapsed wall
time in milliseconds from the receiver's restart timestamp on the same machine.
First occurrences are retained for repeated calls, including the first schema
batch and the current command. The diagnostic build added timestamp writes to
the SDK. Its times are excluded from the packaged comparison. All three trials
passed. Reported intervals are medians of within-trial differences.

| Phase | Median ms | Measurement boundaries |
|---|---:|---|
| Open store | 186 | Before OpenAsync through return |
| Define mappings and attachments | 82 | Opening store through PostgresPersistenceBindings.Define |
| Prepare entity schema | 83 | After Define through PrepareAdmittedSchemaAsync |
| First batch to reader | 56 | First ExecuteReaderAsync, inside entity schema preparation |
| Finish storage | 22 | Receipt and outbox bindings, repository and cursor validation |
| Author current and previous commands | 84 | Store ready to both definitions available, including client setup |
| Lower author callback | 36 | configure(builder), inside authoring |
| Create canonical document | 22 | TransitionDefinitionDocuments.Create, inside authoring |
| Prepare command | 77 | Definitions available through PreparedEntityCommand construction |
| Static compile | 75 | TransitionStaticCompiler.Compile, inside preparation |
| Admission | 46 | CompileAdmission, inside static compilation |

The nested measurements overlap. First-use JIT, driver initialization, network
round trips and managed validation are included in the relevant wall times.
The first schema batch is not a measure of PostgreSQL server CPU. The compiler
first visits a predicate and rejection expression in admission, so a cold cost
here does not predict the cost of adding another predicate.

### Published builds

[All twelve successful trials](publish-270.csv) used .NET SDK 10.0.402 on
osx-arm64 with the packaged SDK 5e0d8be7, four workers per subscriber and
fresh PostgreSQL 16 databases. We published once per mode, interleaved startup
orders and restarted the executable for each deployment. Every completed trial
passed the same HTTP checks with 24 unique effects. The compact app has 133
physical lines including telemetry and both startup orders. These are medians in
milliseconds. The store-to-retry interval is calculated separately for each trial.

| Publish | Subscribers | Store ready | HTTP listening | Carrier retry | Billing ready | Store to retry |
|---|---|---:|---:|---:|---:|---:|
| Release | Late | 391 | 597 | 690 | 694 | 299 |
| Release | Early | 343 | 505 | 436 | 440 | 96 |
| ReadyToRun | Late | 404 | 541 | 624 | 629 | 220 |
| ReadyToRun | Early | 280 | 407 | 354 | 358 | 74 |

Use early ReadyToRun as the next candidate. The three early ReadyToRun retries
ranged from 349 to 445 ms. Startup varied even before subscriber code ran, so
the total difference cannot be attributed entirely to the order change. After
storage was ready, early dispatch consistently avoided waiting for command
authoring, compilation and the HTTP listener. The previous Debug trials used
a different build and session and are not a matched performance control.

Native AOT published but failed before readiness on the first deployment.
AnnotationValue.Value used reflection-based JSON during entity shape discovery.
A diagnostic publish enabled reflection-based JSON and rooted Shipping, Cohesive,
Cohesive.Transitions and Cohesive.Storage. ShapeTypeInspector.CompareProperties
then failed on PropertyInfo.MetadataToken. Neither attempt produced a latency
sample. [SDK #859](https://github.com/cohesivesystems/cohesive/issues/859)
tracks startup compatibility and canonical ordering under AOT.
