# Common Lean and Rust reference revision

[SDK 17dd0484](https://github.com/cohesivesystems/cohesive/commit/17dd04848f29494ea264629792417e5f7957ff02)
is the merged twelve-input and high-fanout baseline. [common.py](common.py)
selects this commit in each existing archive builder before importing the
verifier. The original task-specific pins and evidence remain reproducible.
[evidence.py](evidence.py) rejects mixed revisions, archive digests, sibling
binary mismatches and a broken ranked-to-history artifact link.

The [reference run](report.json) used three clean builds of the same source
archive. History and the original Load Search share one database binary.
Dispatch compiles the partial-release branch in its own directory. Both
materialized probes share a MongoDB-enabled binary. Individual binary
digests, timing observations and database dumps can vary on repetition.

| Probe | Reference result |
|---|---|
| Partial release and cancellation | 33 checks before and after migration, 310 cancellation observations, 18 eligibility checks and 3,452 inherited lifecycle observations |
| Ranked picking and historical loading | 120-order ranked database carried through 1,024 imports, including a separate rollback and recovery run |
| Dispatch view | Transactional and three-second bounded modes, 24 writer changes per mode |
| Load Search | Six stages through 33 checks, with matching defects detected |
| Materialized Load Search | Six stages through MV-15 and six matching controls |
| Twelve inputs | 11 reference checks, two matching controls and nine supplemental deliveries |

[observations.py](observations.py) adapts a private copy of the previous
child constructor and the trace observers. The latter now check the explicit
read-committed transaction start and unpack tagged, bounded SQL batches
using the existing provider observer. The domain expectations and mutations
are unchanged. This is a maintainer regression run across individual probes.
It does not establish authoring scores or a complete task-graph trajectory.

## Reproduce

Use the [ranked prerequisites](../order-fulfillment/tasks/ranked/lean-rust/SUBMISSION.md)
plus MongoDB 8.0. Run at the evals repository root with COHESIVE_REPO pointing
to a clone containing the pin. Each process binds one probe. Run sequentially
because some fixtures replace Lean examples in the disposable build.

```sh
export PYTHONPATH="$PWD"
out=$(mktemp -d)
p=benchmarks/lean-rust
python3.13 -B "$p/common.py" history "$out/base" --prepare "$COHESIVE_REPO"
python3.13 -B "$p/common.py" remainder "$out/base" "$out/remainder"
python3.13 -B "$p/common.py" history "$out/base" "$out/hist"
python3.13 -B "$p/common.py" search "$out/base" "$out/search.json"
python3.13 -B "$p/common.py" dispatch "$out/dispatch" --prepare "$COHESIVE_REPO"
python3.13 -B "$p/common.py" dispatch "$out/dispatch" "$out/sync"
python3.13 -B "$p/common.py" dispatch "$out/dispatch" "$out/async" --mode Bounded
python3.13 -B "$p/common.py" materialized "$out/mongo" --prepare "$COHESIVE_REPO"
python3.13 -B "$p/common.py" materialized "$out/mongo" "$out/mv"
python3.13 -B "$p/common.py" twelve "$out/mongo" "$out/wide"
python3.13 -B "$p/evidence.py" "$out" "$out/report.json"
```
