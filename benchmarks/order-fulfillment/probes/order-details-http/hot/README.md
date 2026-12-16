# Fusing the prepared Order Details reader

The [measured builds](evidence/sdk.json) used `archive-hot` at SDK `dd90c209` plus the recorded edits. [Fresh decoder trials](../README.md#published-sdk-inputs) use a later SDK revision.

**Keep the existing reader.** Combining the per-child checks and reads produced no reliable HTTP improvement. Application CPU per request increased in all three trials at both sizes. The [prototype and its test](fusion.patch) stay in this probe. The SDK has no new option or default change.

## Results

Each percentage is the median of 36 ratios between batch medians in the same round. Positive values mean higher latency. Pairing matters because the conventional 512-child median ranged from 447 to 674 µs across the trials.

| Children | Existing Cohesive vs conventional | Prototype vs existing | Rounds the prototype beat existing |
|---|---:|---:|---:|
| 8 | +6.7% | +1.6% | 13 of 36 |
| 512 | +4.7% | +1.1% | 15 of 36 |

Application CPU in µs per request, given in trial order, excludes the database. Managed allocations are in KiB per request.

| Children | Reader | Application CPU | Managed allocations |
|---|---|---:|---:|
| 8 | Conventional C# | 315 / 376 / 432 | 6.46–6.51 |
| 8 | Existing Cohesive | 339 / 391 / 440 | 9.83–9.92 |
| 8 | Fused prototype | 352 / 411 / 471 | 9.85–9.96 |
| 512 | Conventional C# | 804 / 831 / 922 | 126.64–126.67 |
| 512 | Existing Cohesive | 784 / 891 / 1,022 | 101.27–101.31 |
| 512 | Fused prototype | 804 / 933 / 1,045 | 101.36–101.41 |

The existing reader used about 20% less managed memory for 512 children than conventional C#. Its allocation cost was higher for eight children. Differences near 1% in HTTP latency are too small to interpret confidently here. The CPU measurements and lack of allocation savings give no reason to switch.

## Experiment

The [existing inferred-presence reader](../provider/README.md) checks all child columns for null before loading a tuple. The prototype generated a single delegate to check each ordinal and read it immediately, constructing the tuple in member order. It skipped byte recounting for unlimited budgets and returned a completed ValueTask on the synchronous buffered path. Missing fields and blank keys still went through the checked reader. The changes were tested together, so this comparison cannot assign the outcome to any one of them.

The probe used .NET 10 Kestrel, Npgsql auto-prepare and separate PGlite 0.6.3 instances running PostgreSQL 19 WebAssembly on loopback. Native PostgreSQL remains unverified. All three services used matching plain order ID indexes on 35,805 shuffled reservations. Both Cohesive services ran the [same endpoint](reader.patch) and identical DLLs except for the PostgreSQL adapter. Initial SQL and Bind frames matched. After warmup every traced lookup executed once with no parse. All readers returned 576 PostgreSQL DataRow bytes for eight children and 35,840 for 512.

Each trial started fresh hosts with 3,000 warmup calls each. Twelve rounds rotated and reversed the reader order with 300 serial HTTP requests per batch and two sizes. All 64,800 timed responses matched shared status and byte references checked against independent expectations. Separate guards tested fallback, transaction reads, a 1,025-child case, row and byte budgets, and the public response size boundary.

See the [summary](evidence/summary.json) and [first](evidence/first/prepared.json), [second](evidence/second/prepared.json) and [third](evidence/third/prepared.json) samples. The labels are `decode` for existing and `direct` for the prototype. The [timed SDK manifest](evidence/sdk.json) records the prototype sources at build time. Fresh preparation applies the same code to a disposable SDK copy and records the patch hash alongside the unmodified SDK inputs.

## Reproduce

Run from the evaluation checkout with Python 3.13. Fresh timing also requires .NET 10, Node and the [published SDK history](../README.md#published-sdk-inputs) at `COHESIVE_SDK`.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD"
python3.13 -B "$probe/hot/compare_hot.py" "$probe/hot/evidence" --verify

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --hot --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine pglite
python3.13 -B limits.py conditions boundaries --engine pglite
python3.13 -B compare_hot.py results
python3.13 -B compare_hot.py results --verify
```
