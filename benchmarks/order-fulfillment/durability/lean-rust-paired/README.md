# Paired durability replay for Lean/Rust and conventional .NET

[Issue #347](https://github.com/cohesivesystems/cohesive-evals/issues/347) ·
[Experiment](../../../../experiments/fulfillment-durability-lean-v1.json) ·
[Runner](../../tasks/driver/paired_durability.py) ·
[Offline report](../../tasks/driver/paired_report.py)

Both implementations passed the common runtime gates in a fresh execution.
Each row below links to the observed cases. Each arm used its own PostgreSQL
17 databases. The Lean deployment also used the Cosmos DB Linux emulator.
The conventional service used Microsoft Durable Task with its local scheduler.

| Gate | Conventional .NET | Lean/Rust DurableMixed |
| --- | --- | --- |
| Recovery and admission capacity | [11/11](conventional/grade.json) | [11/11](lean-rust/grade.json) |
| Native command history and committed effects | [2/2](conventional/native.json) | [2/2](lean-rust/native.json) |
| Six simultaneous orders, ample then scarce stock | [6 then 2 fulfilled](conventional/concurrency.json) | [6 then 2 fulfilled](lean-rust/concurrency.json) |

The retained recovery observations matched after excluding generated receipt
IDs, result URLs and the .NET arm label. The native probes matched after
excluding engine-specific activity lists. In the scarce-stock case orders
C and D won on .NET and A and B won on Lean/Rust. Both left one unit available.

These are fixed implementations. The conventional control is the
[archived GPT submission](../concurrency-02/conventional/gpt) with its
original graded database dump. The Lean application is the maintainer-built
[DurableMixed](https://github.com/cohesivesystems/cohesive/blob/19a92b20dbfd63fbf91b9f2e7085fb84f45ce830/lean/Examples/DurableMixed.lean)
from [#344](https://github.com/cohesivesystems/cohesive-evals/pull/344).
The two implementations have different origins and infrastructure. No new
model turns ran. These results establish behavior for the pair. They leave
the historical authoring matrix, cost, latency, participant tests and
caller-specific grades untouched.

## What is matched

- Both use the [same HTTP schedule](../typescript/recovery.py). The control,
  eight crash points and one terminal failure cover admission, dispatch,
  reserve, submit, recording a reservation, compensating release and result
  publication. An acknowledged request must complete through the original
  URL before replay. Only a disconnected admission permits resubmission.
  Capacity includes five concurrent duplicates, 1,000 distinct identities,
  overflow, replay and conflict across a restart.
- [Concurrency](../../tasks/driver/concurrency_audit.py) releases six orders
  for two units each together, kills the host after acknowledgments, then
  polls without resubmitting. A second restart challenges every retained
  identity and reservation. Twelve starting units yield six winners and zero
  remaining. Five yield two winners and one remaining. Either service may
  choose any valid serial order.
- [Native history](../../tasks/driver/native_history.py) requires multiple
  distinct completed commands on each path. The .NET reader inspects Durable
  Task activities and the SQL trigger records transaction boundaries. The
  [Lean adapter](../../tasks/driver/lean_durability.py) counts each compiled
  step only after matching the journal observation to its PostgreSQL command
  intent and the owner's receipt, including operation, key, payload and
  decision. Predicates and reads earn no activity credit. A rejected submit
  is a completed command. Activity counts across engines have different units.
- In both native probes the independent observer requires a debit from five
  to two. Compensation must restore five in a separate commit. The gateway
  rereads the Cosmos item after each successful conditional replacement and
  verifies the ETag chain. For the two remote crash cases it holds the
  successful reply until the production process dies. Local Lean barriers use
  the pinned evaluator build. The conventional application includes its
  submitted hooks. Each restart uses clean runtime settings.

The comparison covers one active dispatcher per installation, a fixed scope,
retained receipts, available stores and current reads. It assumes no shared
snapshot. Physical reads occur at parked or settled boundaries. Live Azure,
overlapping workers and independent storage loss remain untested.

## Reproduce

From the evals root, use Python 3.13 with assertions enabled. The paired run
requires Docker, the [conventional offline package cache](../matched-01),
the pinned .NET SDK, PostgreSQL and Durable Task images, and the Cosmos image
`mcr.microsoft.com/cosmosdb/linux/azure-cosmos-emulator:vnext-EN20260810`.
For a rebuild use Git, Lake with the pinned Lean toolchain, Rust, Cargo and Z3.
The two checkouts must contain the commits specified by the experiment.
The frozen builder uses the repository layout at #344. Only run locally
built trusted SDK fixtures. The host and gateway execute on the workstation.
The .NET submission runs inside the existing disconnected grader.

```sh
set -e
export PYTHONPATH="$PWD" CARGO_PROFILE_DEV_DEBUG=0 CARGO_INCREMENTAL=0
driver=benchmarks/order-fulfillment/tasks/driver
out=benchmarks/order-fulfillment/artifacts/paired-replay
mkdir -p "$out/builder"
pin=43347ba5260079277b1e1dd6bc9815087aa65a87
git archive "$pin" cross-layer/order-fulfillment/durability/lean-mixed \
  cross-layer/order-fulfillment/durability/lean-rust > "$out/fixture.tar"
tar -xf "$out/fixture.tar" -C "$out/builder"
python3.13 -B "$out/builder/cross-layer/order-fulfillment/durability/lean-mixed/recovery_build.py" \
  /path/to/cohesive "$out/build"
python3.13 -B "$driver/paired_durability.py" pair "$out/run" --build "$out/build"
python3.13 -B "$driver/paired_report.py" "$out/run"
```

Use fresh output paths. The runner also accepts `conventional` or
`lean-rust` with that arm's output directory. Only Lean requires `--build`.
The [control](conventional/run.json) and [Lean](lean-rust/run.json)
manifests bind the three reports to their source inputs and shared oracle.
An interrupted setup without a complete manifest cannot earn a pass.
To check the committed evidence without Docker, run the following.

```sh
PYTHONPATH=. python3.13 -B benchmarks/order-fulfillment/tasks/driver/paired_report.py --archived \
  benchmarks/order-fulfillment/durability/lean-rust-paired
```

The archived check uses the measured history, database and durability verifier sources
from `e654e9e91` in [verifier](verifier/). It reconstructs the original recovery
marker on a temporary copy with a [reverse patch](verifier/recovery.patch) and
checks the source hashes before and after applying it. New runs use the live
verifier with a unique marker for each recovery attempt. Both result manifests
remain unchanged.
