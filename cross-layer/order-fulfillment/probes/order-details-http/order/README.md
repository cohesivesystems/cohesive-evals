# Ordering children during JSON projection

See the [ordering rerun](../fixed-cost/native/README.md#child-ordering) for the latest PostgreSQL 17.10 comparison. The results below preserve the earlier runs.

The [measured builds](evidence/sdk.json) used `archive-order` at SDK `dd90c209` plus the recorded edits. [Fresh ordering trials](../README.md#published-sdk-inputs) use later SDK revisions.

**[Earlier native PostgreSQL 17.10 results](native.md)** show that compact ordering reduced warm HTTP latency by 4.2% for 512 sequential IDs and 2.5% for 512 random IDs versus the previous Cohesive reader. Conventional C# still led. Cohesive took 9.5% and 10.6% longer respectively, and 32.4% longer at eight children.

**For 512 children, compact ordering cut ordering and JSON time by 40–48% and warm PGlite HTTP latency by 3.8–4.9% versus the previous Cohesive reader.** This change is integrated into the existing opt-in PostgreSQL Web JSON reader. The default DTO path is unchanged.

## End-to-end results on PGlite

Percentages are median paired changes in HTTP latency over 36 rounds. Negative numbers mean lower latency. Each round compares the median latency of each reader's 300-request batch.

| Children | ID pattern | New vs previous Cohesive | Rounds faster than previous | New vs conventional C# | Rounds faster than C# |
|---|---|---:|---:|---:|---:|
| 8 | Sequential | +3.4% | 15/36 | +9.6% | 5/36 |
| 512 | Sequential | −4.9% | 28/36 | +4.5% | 14/36 |
| 512 | Random hex | −3.8% | 23/36 | −1.0% | 19/36 |

**There is no reliable lead over conventional C#.** The one-percent difference with random keys is small relative to run-to-run variation. Even the eight-child case, which retained the original sorting algorithm, moved noticeably. The median paired HTTP change for that control ranged from about −5% to +28% by trial. The results support a local improvement for large collections. The end-to-end magnitude will depend on database and host conditions.

For 512 sequential IDs, the new reader allocated 101.1–101.2 KiB per request versus 126.6–126.7 KiB for conventional C#. Random IDs required 121.4–122.7 KiB versus 157.2–157.5 KiB. Most of that allocation advantage already existed before the ordering change. At eight children, conventional C# allocated less.

## Isolated ordering and JSON writing

Times are in µs per completed response. Each pair shows two independent process measurements. Ordering and serialization are a fraction of the whole HTTP request.

| Children | ID pattern | Previous Cohesive | New Cohesive | Time change |
|---|---|---:|---:|---:|
| 8 | Sequential | 2.20 / 2.19 | 2.30 / 2.25 | +3.7% |
| 512 | Sequential | 52.90 / 52.65 | 27.84 / 26.59 | −48.4% |
| 512 | Random hex | 47.45 / 50.72 | 29.55 / 29.30 | −40.1% |

## How ordering works

The existing JSON reader collects child tuples, sorts them by ordinal string comparison, checks adjacent keys for duplicates, then serializes the distinct tuples. The alternative keeps the tuples in place. It finds the UTF-16 prefix shared by every key, takes up to six subsequent code units, and packs those into the high 48 bits of an unsigned integer. The low 16 bits hold the original tuple position.

The encoding preserves order when the selected code units fit in one byte. At the first differing code unit, the larger value contributes to a more significant byte than anything that follows it. Short keys use zero padding. Padding or truncation can obscure a distinction, so the reader checks the high bits of adjacent sorted entries. When all prefixes differ, the full keys are necessarily distinct. The writer follows the low bits directly and emits each child once.

A collision causes the whole collection to use the existing comparator and duplicate policy. The same fallback applies if a selected code unit exceeds 255 or the collection has fewer than 32 or more than 65,536 entries. Conflicting duplicates still raise an error. The scratch buffer uses eight bytes per child before pool rounding, or 4 KiB for 512 children. The reader clears the used range before returning it to the pool. It still retains all child tuples until it knows their order.

Both 512-child fixtures had 512 distinct compact prefixes. Sequential IDs shared eight leading characters. Random hexadecimal IDs shared none. The control with eight children exercises the original comparison sort. Tests also cover identical and conflicting duplicates, non-Latin text, truncated prefixes, embedded zeroes and the lower size threshold.

## PGlite measurement

Each of three trials started fresh .NET 10 Kestrel services with Npgsql auto-prepare and separate PGlite 0.6.3 instances running PostgreSQL 19 WebAssembly. All used the same 35,805 shuffled reservations and plain order ID indexes. The two Cohesive services used the same inferred-presence SQL, parameter bindings and DLLs except for the PostgreSQL adapter. All readers returned the same PostgreSQL DataRow byte counts for each case.

Each host warmed for 3,000 requests. Twelve rounds per trial rotated and reversed the three readers, with 300 serial requests per batch for each size. The 97,200 timed responses were checked against shared HTTP status and byte references backed by independent expected objects. Checks outside timing covered transaction reads, row and byte budgets, generic fallback, 1,025 children and public response size boundaries.

The [isolated measurement](Finish/Program.cs) loads the service's projection and timed adapter DLL, populates the accumulator before starting the clock, and measures only `TryFinish`. This includes ordering, duplicate handling, parent construction and Web JSON writing. It excludes SQL, transport, row decoding and the initial accumulation. Each result is checked byte for byte against independently sorted System.Text.Json output outside the timed interval. Four fresh processes run in baseline, candidate, candidate, baseline order. For each case and process, 24 warmup batches precede 12 timed batches of 300 operations. We report the median batch mean per process, then compare the two process medians per implementation.

In the [raw HTTP evidence](evidence/summary.json), `decode` denotes the original comparison sort and `direct` denotes compact ordering. The [isolated results](evidence/finish-summary.json) use the same labels. The [ordering commit](https://github.com/cohesivesystems/cohesive/commit/dea9eaa72a61d69509cfd70c5756a4bf8bb1b0a8) contains the candidate and its regression tests.

## Reproduce

The original timed run used a disposable SDK patch. Fresh comparisons export the [tuple baseline](https://github.com/cohesivesystems/cohesive/commit/ac68738e382bec15c1dbdc54b8ed12b1c35f4b43) and [compact ordering](https://github.com/cohesivesystems/cohesive/commit/631a137a29934a606004a97283fd5f83ba140026) revisions with the same strict guard API into independent build directories.

Run from the evaluation checkout with Python 3.13. For fresh measurements, supply .NET 10, Node and [the published SDK history](../README.md#published-sdk-inputs) at `COHESIVE_SDK`.

```sh
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
export PYTHONPATH="$PWD"
python3.13 -B "$probe/order/compare_finish.py" "$probe/order/evidence" --verify

work=$(mktemp -d)/trial
python3.13 -B "$probe/prepare.py" "$work" --order --sdk "$COHESIVE_SDK"
cd "$work"
npm install --ignore-scripts --no-audit --no-fund --save-exact @electric-sql/pglite@0.6.3 @electric-sql/pglite-socket@0.3.3
python3.13 -B guard.py --engine pglite
python3.13 -B limits.py conditions boundaries --engine pglite
dotnet test prototype/src/Cohesive.Tests/Cohesive.Tests.csproj -c Release -p:NuGetAudit=false --filter 'FullyQualifiedName~Postgres|FullyQualifiedName~SqlConstruction'
python3.13 -B compare_hot.py results
python3.13 -B compare_finish.py results
python3.13 -B compare_finish.py results --verify
```
