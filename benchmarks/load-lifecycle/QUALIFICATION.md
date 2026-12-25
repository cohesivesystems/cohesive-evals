# Load Lifecycle reference qualification

The question for this run is whether four independently written decision
models satisfy the same dispatch and partial delivery contract. Reference
passes establish feasibility only. Comparing agents or inferring defect
prevention requires a separate study.

## Public checks

The [oracle](oracle.py) reconstructs state from accepted commands and
increments, computes overlap using interval intersection, and retains rejected
decisions separately. It has no SDK or application imports. Five
[hand-calculated tests](test_oracle.py) cover identity, exact exhaustion,
replay, the remaining quantity and exclusion of a third booking.

Each [schedule](histories.py) starts with a reset. Stage 1 has 13 histories
for 10 obligations, including four separate command identity histories.
Stage 2 repeats them and adds nine histories for the new obligations and
12 deterministic generated histories (seeds 0 through 11). Seeds vary
intervals, shipment size, vehicle, receipt partition and restart placement.
Generated histories exercise the same model without adding obligation IDs.

[Qualification](qualify.py) compares the original decision, loads, ordered
per-load business history and materialized search rows. It ignores row order
between loads and preserves duplicates. After a simulated lost reply the
driver waits for commit, discards the reply, kills the application and checks
all observations before the next request on a new process. Thus the check
covers committed decisions recovered without memory. It does not interrupt
a transaction in progress. Each arm and stage runs twice on fresh databases.

The ten [source mutations](controls.py) change only isolated copies of the
conventional C# final. Each must diverge on the intended history at the
specified zero-based operation and field twice, on separate databases.
A build error, a worker exit, a timeout, a malformed observation or an
unrelated discrepancy cannot satisfy a control. This measures sensitivity
of the common evaluator. It says nothing about the likelihood of writing
each defect on a particular stack.

## Application boundaries

| Condition | Decisions and published state |
|---|---|
| [Conventional C#](references/dotnet/Conventional.cs) | Record updates, explicit guards, a decision dictionary and separate current and search dictionaries |
| [Cohesive C#](references/dotnet/Cohesive.cs) | Compiled entity transitions evaluated with OfflineTransition. The receipt history increment comes from a typed DeliveredUnits emission. Application code checks competing reservations, records global decisions and projects search rows. |
| [Conventional TypeScript](references/node/conventional.ts) | Explicit guards and row updates with decision, history and search arrays |
| [Alchemy Domain](references/node/alchemy.ts) | Load.predict invokes the aggregate's decision and evolution. Command IDs flow through event envelopes. State is replayed from the recorded events. Application code handles global conflicts, rejected decisions, competing reservations and the search copy. |

All four own the business rules and their durable state shape. For the small,
serial histories the [C#](references/dotnet/Program.cs) and
[Node](references/node/server.ts) hosts each commit the application's entire
snapshot in a single PostgreSQL upsert before replying. The matching
decision and search changes therefore share one commit. There is no shared
business reducer. The global command registry is explicit in all four
applications. This also means there is no separately committed projection
to interrupt in this configuration.

This is a local domain and recovery check. It does not exercise the native
Cohesive storage host, Effect Cluster, network failover, independently
written projections, concurrent writers or large datasets. Full-state writes
and history scans make it inappropriate for throughput or scale comparisons.
The shared dependency environment contains Alchemy for both Node builds.
Only the Alchemy application imports it. Do not use these build folders as
participant packets.

### Local protocol

Use one JSON object per line on standard input after the worker signals
`ready`. Reset and Qualify are fixture operations. Vehicle IDs V and W share
a class. D begins qualified and U begins unqualified. An assignment requires
a driver and vehicle. Create requires units, start and end. RecordDelivery
requires units. Business commands have op, id and load. Observe returns
loads, search and history arrays. Both languages use the same field names.

```json
{"op":"Reset"}
{"op":"Create","id":"open","load":"A","units":10,"start":100,"end":200}
{"op":"Assign","id":"book","load":"A","vehicle":"V","driver":"D"}
{"op":"Dispatch","id":"go","load":"A"}
{"op":"RecordDelivery","id":"r","load":"A","units":4}
{"op":"Observe"}
```

### Reproduction

Use a clean Cohesive checkout at 0d567200, .NET 10, Node 24, Python 3.13,
the local postgres:17.10-alpine3.24 Docker image and a fresh output directory.
Cache Npgsql 10.0.3, SDK dependencies and the locked
[Node dependencies](../order-fulfillment/conditions/alchemy/package-lock.json)
before the run. The driver stages one source per arm in a temporary build
directory. Stage 1 omits the marked partial delivery sections. Stage 2
includes them. Run from the repository root.

```sh
python3.13 -m unittest tests.test_load_lifecycle tests.test_evolution
cd benchmarks/load-lifecycle
python3.13 -m unittest test_oracle
python3.13 qualify.py /tmp/load-lifecycle-run /path/to/cohesive
```

Use only trusted reference sources here. The host executes applications
directly. Before author calibration, prepare independently reviewed stage 1
packets, isolate the builds, reserve fresh hidden histories and qualify
per-obligation scoring on incomplete submissions. This reference check
stops at the first unexpected mismatch. It does not infer masked checks
or award partial credit to a failing application.
