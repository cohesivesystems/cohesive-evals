# Warehouse cutover on Lean and Rust

[Task](../task.md) · [Entry](Cutover.lean) · [SDK #1169](https://github.com/cohesivesystems/cohesive/pull/1169) · [Results](report.json)

The [common SDK](../../../../lean-rust/README.md) supplies the predecessor.
[carry.py](carry.py) replays the cancellation and ranked schedules, completes
the historical import and dumps the completed database separately from its
fault-injected sibling. [run.py](run.py) checks the digest and restores it
on a fresh PostgreSQL instance. The original HTTP endpoint passes the page
checks and the previous host model has no publication control.

The application extends the deployment with
[Picking.cutover](https://github.com/cohesivesystems/cohesive/blob/8f398663daf8393a5db6e8b49ee5b1845b16153a/lean/Examples/Cutover.lean).
The generic Rust host runs the same query, order and projection throughout.
The declared assignment location enumerates the page keys, with a default
64-key lifetime limit. A source change refreshes all enrolled keys. The
[adapter notes](https://github.com/cohesivesystems/cohesive/blob/8f398663daf8393a5db6e8b49ee5b1845b16153a/rust/PUBLICATION.md)
cover its assumptions and differences from the C# repair.

## Upgrade and verify

Stop hosts and writers. Preserve the historical database, including the
pending-work ledger. Create a disposable database with the original
[warehouse tables](../../ranked/writer.sql) and seed an empty Cutover
deployment there to obtain the expected pin. Check that the only pin
addition is pagePublication. The shared ranked migration rejects unfinished
invocations and foreign pins, then compares all entities, invocations and
receipts. Apply [cutover.sql](https://github.com/cohesivesystems/cohesive/blob/8f398663daf8393a5db6e8b49ee5b1845b16153a/rust/src/host/postgres/cutover.sql)
against the upgraded database before restarting. The probe repeats both
operations. Keep the new generation and the warehouse-pick-pages alias
exclusive to the deployment.

Use the common prerequisites plus curl and the pinned Elasticsearch 9.0.3
Docker image. From the evals repository root, point COHESIVE_REPO at a
clone containing both commits. All databases and the published index are
disposable. Keep the output outside the source tree.

```sh
export PYTHONPATH="$PWD"
out=$(mktemp -d)
task=benchmarks/order-fulfillment/tasks/search-cutover/lean-rust
python3.13 -B benchmarks/lean-rust/common.py history "$out/base" --prepare "$COHESIVE_REPO"
python3.13 -B "$task/carry.py" "$out/base" "$out/carry"
python3.13 -B "$task/run.py" "$out/sdk" "$out/carry" "$out/result" --prepare "$COHESIVE_REPO"
python3.13 -B "$task/test_evidence.py"
```

The [existing grader](../verify.py) uses standalone host ports and the same
independent expected pages and deadlines. The database and Elasticsearch
use ephemeral loopback ports. This maintainer qualification runs outside
the disconnected participant namespace. It measures functional convergence
and recovery, with no authoring or performance score.

In the first development attempt, zero-row importer polls invalidated the
candidate continuously. Activation missed its 60-second deadline. Capturing
row changes and handling truncation separately fixed this. With the final
archive the grader observed three availability rounds, stock visibility in
181 ms and both sides of a move in 251 ms. After restart, four target reads
were recorded during the source outage, including a freshly written
diagnostic document. The original inventory credit and 1,024-ticket terminal
status survived. A deferred constraint then aborted the PostgreSQL
checkpoint after a replacement had been acknowledged. The page advanced
from version 3 to 4, remained dirty and replayed with identical content at
version 5 after restart.

The archived report pins the verifier from `caa4cd5c6`. The [original source](verifier/verify.py.txt) is retained for digest checks. New runs use the current verifier.
