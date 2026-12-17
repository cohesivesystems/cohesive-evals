# Ranked picking with the generic Lean/Rust host

[Task](../task.md) · [Lean entry](Ranked.lean) · [Picking query and GET view](https://github.com/cohesivesystems/cohesive/blob/025771b88e5db79c1524ebe92953a357dc8ba1e1/lean/Examples/Picking.lean) · [Report](report.json)

This maintainer qualification uses [SDK #1094](https://github.com/cohesivesystems/cohesive/pull/1094).
It leaves the historical authoring results unchanged. The query and HTTP
projection are Lean source. The runtime has no order-specific Rust handler.

The [historical import probe](../../historical/lean-rust/SUBMISSION.md) also runs the ranked schedule and carries that exact database forward.

## Reproduce both probes

Use Python 3.13, Docker, the pinned Lean toolchain, Z3, Rust and the .NET 10
SDK for the Load Search fixture. Start at the repository root. Set
`COHESIVE_REPO` to a local Cohesive clone containing the commit in
[build.py](build.py). Use a fresh output directory. The build helper
exports the committed SDK, checks the lockfile and builds both binaries.
The probes install examples in that disposable copy.

```sh
export PYTHONPATH="$PWD"
pilot=benchmarks/order-fulfillment/tasks/ranked/lean-rust
out=$(mktemp -d)
python3.13 -B "$pilot/build.py" "$COHESIVE_REPO" "$out/sdk"
python3.13 -B "$pilot/probe.py" "$out/sdk" "$out/ranked"
python3.13 -B relations/sequence/lean-rust/probe.py "$out/sdk" "$out/search.json"
python3.13 -B "$pilot/test_evidence.py"
```

## Migration and verification

The [probe](probe.py) owns the offline migration. It restores the
[partial shipment](../../remainder/lean-rust/evidence/database.dump), verifies
its digest, runs the existing cancellation upgrade and cancels via HTTP.
The old host must still return 404 for picking. With the hosts stopped,
the probe provisions [writer.sql](../writer.sql) on separate restores and
switches the exact storage pin under exclusive locks. The two pins come
from empty installations. An unexpected pin or pending invocation blocks
the switch. The probe applies it twice and compares entities, invocations
and receipts after each pass. This procedure is specific to the isolated
benchmark databases.

The [shared grader](../qualify.py) checks full pages on PostgreSQL 17.10.
It passed 15 checks on 120 new orders, including changes committed by a
separate writer, the Unicode cutoff, cold restart and the cancelled ledger.
Seven supplemental checks cover stale tickets and missing stock. Five
independent restores passed 310 cancellation observations. The new host
also reproduced all 3,452 inherited command and state observations across
532 paths.

One PostgreSQL statement reads the ledger and writer tables at the same
snapshot. Eligibility, grouping, ordinal sorting and the 50-row prefix
run in Rust. The acquisition limit is 20,000 rows and the evaluator permits
one million work units per invocation. The two-second visibility checks
establish correctness at this workload. They do not measure throughput.
