# Compiled page row storage

**Retained page allocation fell 18.2%, from 2,354 to 1,925 bytes per SDK call.** Hand-written C# stayed at 1,364 bytes with the same connection and command reuse. The ratio fell from 1.73× to 1.41×, closing 43.3% of the excess. About 561 bytes per page remain. The relative p99 gap widened in both the retained and pooled runs.

The [integer decoding study](../integers/README.md) separates provider tasks from boxing and repeats the matched comparison at SDK `535505c8`.

## Isolating row storage

The [previous allocation study](../retained/README.md) traced roughly 390 B/page to temporary object arrays and row buffers at [d79bf897](https://github.com/cohesivesystems/cohesive/commit/d79bf8972c2c6fb104b10976f74d4e73fabb994b). We checked that estimate with [synchronous allocation counters](sdk.patch) on a disposable copy of that revision.

The [counter run](sites/summary.json) reused the four-way [session driver](../page-session/profile.patch). Each reader returned 608 rows per 128-page block. The [client](profile.patch) collected and reset counters after every block, including warmup. Each pair of thread-local counter reads enclosed a synchronous allocation or append. No pair spanned an await. The [verifier](../../../../../cohesive_evals/order_details/delivery.py) checks page and row totals, block order, absence of SDK charges to C# and the process allocation ceiling.

| SDK operation | Retained B/page | Pooled B/page |
| --- | ---: | ---: |
| Allocate one three-field object array per row | 228 | 228 |
| Create the immutable array builder and its initial storage | 120 | 120 |
| Grow the builder | 0 | 0 |
| Copy to the final immutable row collection | 56 | 56 |
| **Total measured temporary storage** | **404** | **404** |

The largest site was the per-row array at 48 bytes per row × 4.75 rows per page. The builder was large enough for all eight rows, so pre-sizing it would have saved nothing here. The entire group accounted for about 41% of the previous 990 B/page excess. The counters exclude the DTOs returned to the caller, scalar decoding, delegates and command objects. The C# arms registered zero at the instrumented SDK sites. Their own allocations are included in all end-to-end comparisons.

## What changed

[SDK bfffabf0](https://github.com/cohesivesystems/cohesive/commit/bfffabf0754a48ef366922186d81aba7270a052a) feeds direct array queries through the existing bounded provider projection. It uses one decoder array per call and copies values into scratch rows that can be reused across calls. A successful compiled read no longer builds and copies an immutable collection. The whole page still passes validation before the first DTO constructor runs. A rejection snapshots the rows for fallback.

The [projection](https://github.com/cohesivesystems/cohesive/blob/bfffabf0754a48ef366922186d81aba7270a052a/src/adapters/Cohesive.Adapters.Postgres/PostgresArrayProjection.cs) keeps one cleared workspace with at most 1,024 reference slots including list capacity. This is a retention limit. Larger pages still run within their query budgets and discard the workspace. Overlapping reads have independent storage. [Tests](https://github.com/cohesivesystems/cohesive/blob/bfffabf0754a48ef366922186d81aba7270a052a/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) cover reuse, overlapping ownership, oversized pages, cancellation, fallback snapshots, caller-owned results, transactions and row and byte limits.

## Allocation traces

We repeated the [retained reader profile](../retained/profile.patch) on both published SDK revisions. Each reader ran in its own process with 2,048 warmup calls and 16,384 checked pages. The [control trace](before/summary.json) attributed about 390 B/page to SDK object arrays and row buffers combined. The [candidate trace](after/summary.json) attributed about 39 B/page to object arrays and recorded no samples for the immutable row buffers. Its [sampled sites](after/sdk.json) include the decoder array in `ProjectAsync`.

EventPipe samples roughly every 100 KiB. It can misattribute individual allocations, which is why the synchronous counters determine the breakdown and the uninstrumented process counters determine the total savings. The net change also includes the switch from raw command execution to the projection path, with different delegates and decoder scratch storage. It cannot all be credited to the 404 bytes measured at the four sites.

The next candidate to investigate is integer decoding. The candidate trace attributed about 208 B/page to `Task<int>` at the scalar reader and Npgsql's `GetFieldValueAsync`. A separate experiment would be needed to measure how much of that traffic is avoidable.

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| SDK revision | Reader | p50 µs | p99 µs | B/page |
| --- | --- | ---: | ---: | ---: |
| d79bf897 | C# retained | 116.60 | 248.19 | 1,364 |
| d79bf897 | SDK retained | 124.95 | 262.21 | 2,354 |
| bfffabf0 | C# retained | 111.34 | 235.60 | 1,364 |
| bfffabf0 | SDK retained | 118.98 | 252.98 | 1,925 |

| SDK vs retained C# | Bytes ratio | p50 gap | p99 gap |
| --- | ---: | ---: | ---: |
| [Control 1](before/first/summary.json) | 1.724× | +8.4% | +10.1% |
| [Control 2](before/second/summary.json) | 1.727× | +9.2% | −7.1% |
| [Control 3](before/third/summary.json) | 1.726× | +5.7% | +4.2% |
| **Control combined** | **1.726×** | **+6.8%** | **+4.2%** |
| [Candidate 1](after/first/summary.json) | 1.411× | +8.5% | +6.2% |
| [Candidate 2](after/second/summary.json) | 1.412× | +4.9% | −0.2% |
| [Candidate 3](after/third/summary.json) | 1.411× | +6.1% | +12.7% |
| **Candidate combined** | **1.411×** | **+6.1%** | **+8.0%** |

The allocation improvement repeated in all three trials. Both readers had lower absolute p99 in the candidate runs, but the paired p99 gap widened. The SDK won 13/36 p99 rounds versus 15/36 for the control. The [previous run](../retained/after/sessions.json) of the same control measured +9.5%. The allocation savings are clear. The direction of the latency effect remains uncertain.

## Ordinary pooling

The separate [control](control/summary.json) and [candidate](native/summary.json) matrices checked 165,888 calls across nine operations. The candidate passed the existing regression checks. Pooled SDK page allocation fell from 4,024.5 to 3,411.1 B/page (1.58× to 1.34× C#). The paired p50 gap narrowed from +7.0% to +3.5%. **The p99 gap widened from +7.5% to +13.8%.** Absolute C# p50 moved from 95.5 to 135.7 µs between builds. Pooling uses a different command lifetime and the new execution path bypasses the original raw-command wrapper, so the pooled savings differ from the session savings.

## Reproduce

From the eval checkout, replay the storage counters, marked captures, all six session trials, the combined reports and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/buffers"
python3.13 -B "$probe/order/test_prepared.py" -k buffer
python3.13 -B "$probe/profile_allocations.py" "$study/sites" --study buffers --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. The storage counter patch applies to the control revision only. Only the retained allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision d79bf8972c2c6fb104b10976f74d4e73fabb994b
collect_page_study --study matrix --work "$work/native" --revision bfffabf0754a48ef366922186d81aba7270a052a --baseline "$work/control/results"
collect_page_study --study buffers --baseline "$work/control/results" --work "$work/sites"
for trial in control-first native-first native-second control-second control-third native-third; do
  collect_page_study --study page-session --baseline "$work/${trial%-*}/results" --work "$work/$trial"
done
for rev in control native; do
  collect_page_study --study retained --baseline "$work/$rev/results" --work "$work/$rev-trace"
done
python3.13 -B - "$work" <<'PY'
import sys
from pathlib import Path
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.delivery import session_summary
from cohesive_evals.paired import TRIALS

work = Path(sys.argv[1])
for rev in ("control", "native"):
    trials = [read_json(work / f"{rev}-{trial}/results/summary.json") for trial in TRIALS]
    dump(work / f"{rev}-sessions.json", session_summary(trials))
PY
```
