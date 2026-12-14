# Bounded scalar decoding on typed PostgreSQL pages

**Completing positioned cells inline reduced p50 by 1.4% and p99 by 2.6% against the preceding SDK** in three interleaved trials. The new reader remained 4.2% behind hand-written C# at p50 and 5.4% at p99. The separate retained-session trials measured **1,373 bytes per page on both SDKs**, versus 1,364 for C#. The cumulative UTF-8 byte limit is unchanged.

The [text acquisition follow-up](../text-read/README.md) separates provider setup, extraction and release, then compares two paths on the same retained session.

## Why change the array reader?

The [preceding command study](../command/README.md) found that the largest local p99 difference was in the read loop. For this fixture a row has two text columns and one Int32. The [new diagnostic](sdk.patch) separates advancing the reader, positioning fields with the null check, and getting the values. **Text was the largest part of the measured SDK loop.** Inside text, obtaining the decoded string was more expensive than charging its UTF-8 bytes.

The [old array reader](https://github.com/cohesivesystems/cohesive/blob/9c9cec0481e2dca884774e3bddcbb3ee6331b3dd/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) entered an async method for every cell, even when the bounded reader already had the string. That added a second async state machine around a completed result. The [new reader](https://github.com/cohesivesystems/cohesive/blob/94685fae69e5cbacb9cf94d46ea70996927483bd/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) consumes a successfully completed value once and returns the cell inline. It awaits pending or faulted reads exactly once. Integer values keep their separate typed path, so they remain unboxed. Other positioned scalar types can also benefit when their reads finish immediately.

We kept sequential access for finite byte limits. A positioned field header alone does not guarantee its payload has arrived. Forcing a synchronous getter could block on the socket, and allowing whole-row buffering would weaken early rejection. The same scalar decoder still validates the text and charges its decoded UTF-8 size to the cumulative result budget. No new buffer or extra string copy is required.

The [native test](https://github.com/cohesivesystems/cohesive/blob/94685fae69e5cbacb9cf94d46ea70996927483bd/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) reads an emoji, a multibyte string larger than the provider buffer, an accented character and an empty field. It checks cancellation before decoding, exact fit, a limit below the first scalar, overflow inside the large field and a one-byte shortfall on the final nonempty field. A subsequent successful read uses the same single-slot pool.

## Isolating row costs

The [client](profile.patch) uses the same retained readers as the [session comparison](../page-session/profile.patch) and checks every result. Each revision uses three fresh client and database pairs with identical binaries within that revision. Each trial has six warmup and 36 measured rounds. In each round both readers run four blocks of 128 pages, with order balanced within each timing mode. Cursors 512, 1021, 1024 and 0 yield 8, 3, 0 and 8 rows. The two profiles cover 221,184 checked pages in total.

Even cycles time the loop from the first call to `ReadAsync` through its final false return. They retain counters and mode checks but disable the per-field clock. Odd cycles also time the individual operations. Each mode contributes two blocks per reader per round. We divide their combined duration by 1,216 returned rows, including the cost of empty pages, then take the median across 108 rounds. The result excludes command execution, disposal and SDK validation and construction after the loop. C# builds DTOs inside its loop.

The detailed clocks have a measurable cost. They are for attribution. The outer-only timings are the primary loop comparison. Neither includes an estimate for uninstrumented end-to-end latency, which we measured separately.

| Loop only | SDK ns/row | C# ns/row | Paired SDK/C# |
| --- | ---: | ---: | ---: |
| [9c9cec04](previous/summary.json), trial 1 | 368.56 | 116.18 | 3.330× |
| Trial 2 | 408.42 | 135.86 | 2.993× |
| Trial 3 | 375.75 | 107.15 | 3.602× |
| **Control combined** | **391.39** | **119.52** | **3.353×** |
| [94685fae](optimized/summary.json), trial 1 | 321.53 | 110.70 | 3.080× |
| Trial 2 | 339.45 | 108.22 | 3.205× |
| Trial 3 | 329.79 | 108.19 | 3.053× |
| **Candidate combined** | **334.24** | **108.72** | **3.117×** |

The SDK median fell 14.6%. C# also ran 9.0% faster during the candidate trials. The median paired SDK/C# loop ratio fell 7.0%. This last comparison uses the simultaneous C# control in each round. The separate SDK runs do not establish that the change alone saved all 57 ns/row.

| With detailed clocks, ns/row | Control SDK | Alongside C# | Candidate SDK | Alongside C# |
| --- | ---: | ---: | ---: | ---: |
| Whole loop | 685.86 | 195.69 | 614.84 | 183.85 |
| Advance reader | 39.57 | 37.38 | 37.93 | 37.12 |
| Position and test nulls | 60.97 | — | 61.82 | — |
| Both text fields | 337.57 | 77.55 | 284.81 | 73.18 |
| ↳ Obtain decoded text | 156.92 | — | 141.58 | — |
| ↳ Validate and charge UTF-8 | 52.43 | — | 48.83 | — |
| Integer | 121.07 | 27.71 | 113.89 | 26.51 |

The indented intervals sit inside the SDK text interval. C# calls its getters directly on a buffered row. The SDK text clocks also include the extra nested timing probes. Medians of these intervals do not add up to the median loop. The biggest measured movement was in the text path. The integer path still takes about 114 ns per row in this diagnostic.

## Uninstrumented latency comparison

The [crossover](crossover/summary.json) loads the three unmodified SDK builds in separate assembly contexts in one client, with one shared Npgsql version and a separate retained command and open connection per reader. It verifies [adapter hashes](crossover/first/inputs.json) and rotates all four readers at each cursor, balancing every position. After eight warmup rounds, three fresh processes each measure 36 rounds of 512 calls per reader. All 221,184 timed responses are checked outside the timer. No per-field clocks or EventPipe sessions run here.

Times are medians of the 108 round statistics. Ratios are medians of paired ratios within those rounds. The direct comparison between SDKs uses their own paired ratios, so it can differ from dividing the displayed numbers. Co-locating the readers reduces changes in database load but can distribute process-wide pauses across arms.

| Reader | Median p50 | Paired p50 vs C# | Median p99 | Paired p99 vs C# |
| --- | ---: | ---: | ---: | ---: |
| C# | 65.51 µs | — | 93.19 µs | — |
| da9f30dc, unboxed integers | 69.85 µs | +7.0% | 100.33 µs | +7.2% |
| 9c9cec04, prepared command | 69.06 µs | +5.6% | 99.52 µs | +6.9% |
| 94685fae, inline cells | 68.34 µs | +4.2% | 97.94 µs | +5.4% |

| Candidate vs 9c9cec04 | Trial 1 | Trial 2 | Trial 3 | All paired rounds | Faster rounds |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | −1.04% | −1.26% | −1.56% | −1.36% | 89/108 |
| p99 | −2.86% | −0.63% | −3.34% | −2.57% | 73/108 |

All three trial medians moved in the same direction. The improvement is modest because most page latency is outside the row loop. The corresponding [client patch](../row-cross/profile.patch) changes just the SDK identities in the [retained crossover](../command-cross/profile.patch).

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| Retained trial | SDK B/page | Paired p50 vs C# | Paired p99 vs C# |
| --- | ---: | ---: | ---: |
| [Control 1](before/first/summary.json) | 1,373.33 | +9.4% | +27.0% |
| [Control 2](before/second/summary.json) | 1,372.66 | +11.2% | +6.8% |
| [Control 3](before/third/summary.json) | 1,373.33 | +11.2% | +8.9% |
| **9c9cec04 combined** | **1,373.33** | **+11.1%** | **+7.8%** |
| [Candidate 1](after/first/summary.json) | 1,373.33 | +11.7% | +9.9% |
| [Candidate 2](after/second/summary.json) | 1,373.33 | +11.7% | −0.9% |
| [Candidate 3](after/third/summary.json) | 1,373.33 | +10.9% | +1.4% |
| **94685fae combined** | **1,373.33** | **+11.3%** | **+4.6%** |

C# allocated 1,364.00 B/page for both comparisons. The SDK retained the [previous allocation savings](../command/README.md), with a 0.7% excess in both sets. Here the readers run in blocks, with a different process per SDK. The p50 gap barely changed, and the p99 gap narrowed with substantial variation between trials. The interleaved comparison above holds both SDKs and C# in the same process and is the basis for the direct latency comparison.

## Independent allocation check

Each [EventPipe profile](../retained/profile.patch) warmed 2,048 pages, then measured 16,384 checked pages in a separate process. Default trace totals were sensitive to runtime compilation. The C# control moved by 101 B/page and the sign of the SDK excess changed. We repeated each capture on the same binaries with `DOTNET_TieredCompilation=0` and verified their SHA-256 hashes. This diagnostic setting applies only to the last two rows.

| Marked process counters | SDK B/page | C# B/page |
| --- | ---: | ---: |
| [Control, default](before/summary.json) | 1,886.0 | 1,766.2 |
| [Candidate, default](after/summary.json) | 1,719.2 | 1,866.8 |
| [Control, tiering off](before/untiered/summary.json) | 1,372.3 | 1,364.5 |
| [Candidate, tiering off](after/untiered/summary.json) | 1,372.3 | 1,364.3 |

Both tiering-off captures sampled integer boxes in parameter conversion. Neither sampled integer boxes in row decoding. Site samples are sparse. The primary allocation comparison uses the uninstrumented paired session trials, and the tiering-off process counters corroborate it.

## Ordinary pooled page reads

The [control](control/summary.json) and [candidate](native/summary.json) passed the nine-case regression checks across 165,888 checked operations. Each revision ran in three fresh clients. Pooled reads include renting and resetting connections and creating the provider command.

| SDK | SDK B/page | C# B/page | Paired allocation | Paired p50 vs C# | Paired p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| 9c9cec04 | 2,860.5 | 2,559.4 | 1.118× | +5.3% | +6.9% |
| 94685fae | 2,862.1 | 2,559.4 | 1.119× | +3.8% | +4.5% |

The pooled p50 and p99 gaps narrowed in this run. Different processes and absolute C# latencies limit attribution. These single-caller page results do not measure 32-client HTTP behavior.

## Reproduce

From the eval checkout, replay the row profiles, the interleaved comparison, the marked captures, all six session trials and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/row-loop"
python3.13 -B "$probe/order/test_prepared.py" -k row_loop
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing all three commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. Only the retained allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision 9c9cec0481e2dca884774e3bddcbb3ee6331b3dd
collect_page_study --study matrix --work "$work/native" --revision 94685fae69e5cbacb9cf94d46ea70996927483bd --baseline "$work/control/results"
collect_page_study --study row-loop --baseline "$work/control/results" --work "$work/previous"
collect_page_study --study row-loop --baseline "$work/native/results" --work "$work/optimized"
collect_page_study --study row-cross --baseline "$work/native/results" --work "$work/crossover"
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
