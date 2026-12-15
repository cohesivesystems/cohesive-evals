# Unboxed integers in compiled array reads

**Retained page allocation fell from 1,735 to 1,533 bytes per SDK call.** Hand-written C# stayed at 1,364 bytes with both readers retaining a connection and command. The allocation ratio fell from 1.27× to 1.12× C#. This saved 11.6% of SDK allocation and closed 54.4% of the excess. About 169 B/page remain. The paired p50 gap barely changed and the p99 gap widened.

The [follow-up command study](../command/README.md) compares these SDK versions in the same process, checks the p99 movement and measures the remaining parameter allocations.

## From the decoder to the DTO

The [previous integer study](../integers/README.md) measured 114 bytes per page to box the integer in each result row. The fixture has one integer per row and returns 4.75 rows on average, so a 24-byte box per row accounts for those 114 bytes. The old reader also allocated a temporary array of object references per call.

[SDK da9f30dc](https://github.com/cohesivesystems/cohesive/commit/da9f30dcf7b521566187de306b9a5389c09d0a6f) writes each decoded value directly into the compiled array's exclusive workspace. In the [scalar reader](https://github.com/cohesivesystems/cohesive/blob/da9f30dcf7b521566187de306b9a5389c09d0a6f/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs), the bounded binary integer decoder returns a typed value. Both buffered and sequential reads preserve signed 32-bit and 64-bit integers. The [compiled constructors](https://github.com/cohesivesystems/cohesive/blob/da9f30dcf7b521566187de306b9a5389c09d0a6f/src/adapters/Cohesive.Adapters.Postgres/PostgresArrayProjection.cs) read them from typed cells. Two shared tags distinguish the integer widths from each other and from null. Zero remains a valid value.

The projection still validates the entire page before constructing any DTO. A rejected page gets an owned snapshot with the original integer types boxed for canonical assembly. Failed and cancelled reads clear partial rows. Each cell uses two storage slots, so a projection fits fewer cells under the existing 1,024-slot retention limit. Larger results still follow the query limits and discard their workspace. This change targets compiled direct arrays. Parameter binding, nested projections and raw row readers retain their existing representations.

### Checking the allocation claim

The [SDK test](https://github.com/cohesivesystems/cohesive/blob/da9f30dcf7b521566187de306b9a5389c09d0a6f/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) warms both constructors and compares thread-local allocation for 64 projections of 16 rows each. Each row has two `int` fields and one `long`. Compiled validation and construction allocated exactly the same number of bytes as direct construction of the array and DTOs. The test also checks late rejection of nulls and wrong widths, zero and signed extrema, and the types of fallback values. This isolates construction after decoding. The native runs below include the database call.

### Why the first trace disagreed

Each [allocation probe](../retained/profile.patch) ran in a separate process, warmed 2,048 pages and checked 16,384 measured pages. The default EventPipe captures disagreed with the uninstrumented trials on total allocation. The [control SDK](before/sdk.json) sampled 15 boxed integers at `ReadBinaryInt32Async` and three object arrays at `ProjectAsync`. The [candidate SDK](after/sdk.json) sampled neither. However, the candidate attributed roughly 631 B/page to `System.Char` in string validation, versus zero for the control. Sampled provider flag allocations also varied. EventPipe records approximately one sample per 100 KiB, so individual site weights are estimates.

To check sensitivity to runtime compilation, we repeated the four traces with `DOTNET_TieredCompilation=0` using the same client and adapter binaries, verified by SHA-256. This setting applied only to the second diagnostic. It is not a deployment recommendation. Values below use the marked process counters, in bytes per page.

| Trace | C# | SDK | Excess |
| --- | ---: | ---: | ---: |
| [Control, default](before/summary.json) | 1,800.5 | 1,881.3 | 80.8 |
| [Candidate, default](after/summary.json) | 1,628.1 | 2,474.9 | 846.8 |
| [Control, tiering off](before/untiered/summary.json) | 1,364.0 | 1,733.9 | 369.9 |
| [Candidate, tiering off](after/untiered/summary.json) | 1,364.1 | 1,532.3 | 168.2 |

With tiering off, neither SDK trace sampled boxed characters. The [control](before/untiered/sdk.json) had 12 integer boxes sampled at the decoder. The [candidate](after/untiered/sdk.json) had none there and no sampled object arrays. Its nine remaining integer samples were in parameter conversion and command creation. The control experiment reproduces the 202 B/page reduction. It cannot establish exactly when methods changed compilation tiers in the first run. We use the repeated uninstrumented trials for the headline.

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| SDK revision | Reader | p50 µs | p99 µs | B/page |
| --- | --- | ---: | ---: | ---: |
| 535505c8 | C# retained | 64.66 | 132.79 | 1,364 |
| 535505c8 | SDK retained | 64.77 | 146.38 | 1,735 |
| da9f30dc | C# retained | 53.73 | 117.73 | 1,364 |
| da9f30dc | SDK retained | 60.82 | 129.31 | 1,533 |

| SDK vs retained C# | Bytes ratio | p50 gap | p99 gap |
| --- | ---: | ---: | ---: |
| [Control 1](before/first/summary.json) | 1.272× | +9.8% | −0.6% |
| [Control 2](before/second/summary.json) | 1.272× | +5.1% | +6.9% |
| [Control 3](before/third/summary.json) | 1.272× | +8.5% | +13.6% |
| **Control combined** | **1.272×** | **+9.0%** | **+7.7%** |
| [Candidate 1](after/first/summary.json) | 1.123× | +13.5% | +0.5% |
| [Candidate 2](after/second/summary.json) | 1.124× | +13.0% | +10.4% |
| [Candidate 3](after/third/summary.json) | 1.124× | +6.6% | +14.6% |
| **Candidate combined** | **1.124×** | **+9.1%** | **+10.4%** |

The SDK saved 202–203 B/page across the trials. This includes removing the temporary object row and changing the per-call decoding path as well as eliminating integer boxing. Only 114 B/page were previously attributed to result integer boxes.

Both readers had lower absolute p50 and p99 in the candidate runs. The relative p99 gap widened, and the candidate beat C# in 9/36 p99 rounds compared with 12/36 for the control. The same control had a [2.8% p99 gap in the prior study](../integers/after/sessions.json). The allocation change repeated consistently. These runs do not establish a latency win.

## Ordinary pooling

The [control](control/summary.json) and [candidate](native/summary.json) checked 165,888 operations across nine cases and passed the existing regression checks. Pooled SDK page allocation fell from 3,224 to 3,021 B/page (1.26× to 1.18× C#). The paired p50 gap narrowed from 7.2% to 6.6% and p99 from 5.0% to 1.6%. Both absolute p99s rose in the candidate run, from 104.7 to 179.8 µs for the SDK and from 97.6 to 163.4 µs for C#. The comparisons measure a single database client. They do not predict HTTP tail latency under load.

## Reproduce

From the eval checkout, replay the marked captures, all six session trials, the combined reports and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/boxing"
python3.13 -B "$probe/order/test_prepared.py" -k boxing
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. Only the retained allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision 535505c83af4662c71b5b14fd773a3a257929955
collect_page_study --study matrix --work "$work/native" --revision da9f30dcf7b521566187de306b9a5389c09d0a6f --baseline "$work/control/results"
for trial in control-first native-first native-second control-second control-third native-third; do
  collect_page_study --study page-session --baseline "$work/${trial%-*}/results" --work "$work/$trial"
done
for rev in control native; do
  collect_page_study --study retained --baseline "$work/$rev/results" --work "$work/$rev-trace"
  python3.13 -B "$probe/profile_allocations.py" "$work/$rev-trace" --study retained-untiered \
    --baseline "$work/$rev/results" --work "$work/$rev-trace/untiered"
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
