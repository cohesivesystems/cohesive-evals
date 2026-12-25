# Acquiring short PostgreSQL text fields

**Short UTF-8 text took 8.2% less time per field** when the same session alternated between the two paths with identical timers. The row loop improved 6.4%. Allocation stayed at **1,373 B/page**, 0.7% above hand-written C#, with cumulative UTF-8 limits preserved.

**Whole-page latency was mixed.** Interleaving unmodified SDKs favored the change by 0.7% at p50 and 1.3% at p99. Both separate-process comparisons showed wider gaps to C#. The evidence supports a local text improvement, with no consistent end-to-end improvement across workloads.

## Finding the cost

The [previous row profile](../row-loop/README.md) identified text as the largest local cost. For a positioned field, [Npgsql 10.0.3](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/Internal/PgReader.cs#L222-L239) normally decodes a short, resident value while opening the text reader. It prepares a reader around that string and a column stream. If the payload is incomplete, it can return a streaming decoder. We timed opening, extraction, UTF-8 validation and disposal separately. **Opening the reader, including provider decoding, dominated the text acquisition cost.** The measurements do not split the provider’s internal converter, stream bookkeeping and actual string decoding.

The [initial probe](development/README.md) compared alternative ways of obtaining the same fields. A synchronous getter was fast on this fixture, but a sequential field header does not guarantee that its payload is resident. The implementation keeps asynchronous reads and supports short reads across network buffers.

## What changed in the SDK

[SDK 9134a25a](https://github.com/cohesivesystems/cohesive/commit/9134a25abadd9e337303c19508a8b6b735755e95) uses the [column stream](https://github.com/cohesivesystems/cohesive/blob/9134a25abadd9e337303c19508a8b6b735755e95/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) for small, non-null text values in bounded direct arrays. The exact data source must use Npgsql’s UTF-8 decoder. The physical column must be text, varchar or bpchar mapped to string. Borrowed transactions and other encodings keep the existing decoder.

After the async null check positions the field, [GetBytes with a null destination](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlDataReader.cs#L1412-L1430) reads its length without copying the payload. At 128 bytes or below, the SDK charges the cumulative byte limit **before copying**. Strict UTF-8 makes the wire size equal to the decoded UTF-8 charge. The first read can complete inline. Pending or partial reads finish asynchronously before the next ordinal. The SDK rejects zero bytes and invalid UTF-8. Larger fields keep the existing bounded text decoder.

The [exclusive array workspace](https://github.com/cohesivesystems/cohesive/blob/9134a25abadd9e337303c19508a8b6b735755e95/src/adapters/Cohesive.Adapters.Postgres/PostgresArrayProjection.cs) now retains a 128-byte buffer instead of four bytes. The same buffer serves consecutive integers and text fields and is cleared on return. This trades 124 extra payload bytes per workspace for reuse across calls. Longer strings remain admissible under the configured budget.

The [native tests](https://github.com/cohesivesystems/cohesive/blob/9134a25abadd9e337303c19508a8b6b735755e95/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) check 128- and 129-byte strings, rejection before copy, empty text, a following integer, cancellation, exact budgets and large fields. The [array tests](https://github.com/cohesivesystems/cohesive/blob/9134a25abadd9e337303c19508a8b6b735755e95/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) check exclusive buffers, cleanup and LATIN1 text whose UTF-8 size exceeds its wire size.

## Measuring per-field work

The [client](../row-loop/profile.patch) runs against PostgreSQL 17.10 with Npgsql 10.0.3 and one caller in a direct Linux client in the Docker VM. Each revision uses three fresh client and database pairs, each with six warmup rounds and 36 measured rounds. Each reader runs four blocks of 128 pages per round at cursors 512, 1021, 1024 and 0, yielding 8, 3, 0 and 8 rows. All 221,184 timed pages across both revisions passed size, order and value checks outside the timer.

Even cycles time just the row loop from the first advance through the final false return. Odd cycles also time the per-field operations. For each reader and mode we combine two blocks per round, dividing by 1,216 rows or 2,432 text fields. Tables give medians across the 108 measured rounds. Ratios use simultaneous measurements within each round. Loop times exclude opening the command and constructing the SDK array after the loop. The C# loop constructs its DTOs as it goes.

| Outer timer | SDK ns/row | C# ns/row | Paired SDK/C# |
| --- | ---: | ---: | ---: |
| [94685fae](previous/summary.json) | 325.75 | 104.22 | 3.174× |
| [9134a25a](optimized/summary.json) | 308.53 | 107.18 | 2.952× |

The SDK loop time fell 5.3%, and the paired SDK/C# loop ratio fell 7.0%. All 525,312 eligible SDK text fields in the control profile used the prepared text reader. All 525,312 in the new profile completed through the short stream path inline. Larger, non-UTF-8 and split payloads need separate correctness tests.

| Detailed clocks, ns/field | Open | Extract | Dispose | Charge | Entire text interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Prepared reader](sdk.patch) | 68.81 | 16.76 | 24.35 | 24.95 | 190.51 |
| [Column stream](optimized.patch) | 70.35 | 65.57 | 22.22 | 18.58 | 238.71 |

**These detailed intervals have different boundaries and clock overhead.** The prepared reader opens and decodes together, then extraction returns a ready string. The stream probe times type and length checks and opening separately, adding the two intervals under Open. Extract covers the byte read and strict decoding. Charge includes validation on the original path and the length debit on the new path. Extra clock reads inflate the new interval. We therefore use the following equal-clock comparison for the effect on text time.

## Same-session comparison with identical timers

The [paired diagnostic](paired/summary.json) isolates acquisition in SDK 9134a25a. It [switches only the short-text branch](../text-pair/sdk.patch) on and off on one retained connection, using one prepared query and the same data. The [client](../text-pair/profile.patch) balances the order of the two paths within each timing mode. A counter checks that every fixture text field uses the chosen path. The same three-trial schedule checked 110,592 pages. Both modes disable all clocks inside the text getter. The outer loop timer and the per-field timer run on different blocks.

| Timing | Reader median | Stream median | Trial 1 | Trial 2 | Trial 3 | Combined paired change | Stream faster |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Text per field | 100.20 ns | 94.82 ns | −3.48% | −12.66% | −5.17% | **−8.23%** | 81/108 |
| Loop per row | 338.51 ns | 316.78 ns | −2.20% | −13.42% | −4.97% | **−6.39%** | 79/108 |

Each percentage is the median of the stream/reader ratios in matched rounds, minus one. This need not equal the ratio of the displayed medians. The field time includes type and length checks, decoding, byte admission and cleanup. Its reduction is small relative to the database round trip.

## Uninstrumented end-to-end latency

The [crossover](crossover/summary.json) runs all three unmodified SDKs in isolated assembly contexts with a shared Npgsql build. Each reader owns a separate open connection and command. [Loaded adapter hashes](crossover/first/inputs.json) must match the staged builds. The [client](../text-cross/profile.patch) rotates reader order for each cursor. Three fresh processes measured 36 rounds of 512 pages per reader after eight warmup rounds. All 221,184 timed responses were checked outside the timer.

| Reader | Median p50 | Paired p50 vs C# | Median p99 | Paired p99 vs C# |
| --- | ---: | ---: | ---: | ---: |
| C# | 64.51 µs | — | 84.44 µs | — |
| 9c9cec04, prepared command | 68.63 µs | +6.3% | 90.90 µs | +8.2% |
| 94685fae, inline scalar cells | 67.78 µs | +5.3% | 90.56 µs | +7.4% |
| 9134a25a, short text streams | 67.44 µs | +4.6% | 89.06 µs | +6.0% |

| Candidate vs 94685fae | Trial 1 | Trial 2 | Trial 3 | All paired rounds | Faster rounds |
| --- | ---: | ---: | ---: | ---: | ---: |
| p50 | −0.37% | −1.31% | −0.32% | −0.66% | 80/108 |
| p99 | −1.52% | −2.04% | +0.09% | −1.34% | 65/108 |

The median paired p50 improvement was small. Two trials had a lower paired p99 and the third was nearly flat. Within-round ratios control for shifts in database load, although a shared process can distribute pauses across readers. These percentages use direct pairs. Dividing the displayed medians can give different results.

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| Retained trial | SDK B/page | Paired p50 vs C# | Paired p99 vs C# |
| --- | ---: | ---: | ---: |
| [Control 1](before/first/summary.json) | 1,373.33 | +10.0% | +3.7% |
| [Control 2](before/second/summary.json) | 1,373.33 | +16.6% | +9.0% |
| [Control 3](before/third/summary.json) | 1,373.33 | +11.2% | +10.2% |
| **94685fae combined** | **1,373.33** | **+11.4%** | **+8.5%** |
| [Candidate 1](after/first/summary.json) | 1,372.66 | +11.4% | +13.0% |
| [Candidate 2](after/second/summary.json) | 1,373.33 | +15.5% | +14.1% |
| [Candidate 3](after/third/summary.json) | 1,373.33 | +15.4% | +3.9% |
| **9134a25a combined** | **1,373.33** | **+13.8%** | **+12.0%** |

The SDK preserved the previous allocation savings. C# allocated 1,364.00 B/page in both runs. The latencies here are less favorable than in the interleaved comparison. SDK p50 went from 47.89 to 48.24 µs and SDK p99 from 89.10 to 94.10 µs. C# p99 went from 82.29 to 87.19 µs. The two SDKs ran in different processes, and the workload alternated blocks of pooled and retained readers. The data do not isolate why the latency results differ across schedules. We do not claim a general end-to-end speedup.

## Independent allocation check

Each [EventPipe capture](../retained/profile.patch) warmed 2,048 pages, then measured 16,384 checked pages. Only the second pair used `DOTNET_TieredCompilation=0`, on the same client and adapter binaries verified by SHA-256.

| Marked process counters | SDK B/page | C# B/page |
| --- | ---: | ---: |
| [Control, default](before/summary.json) | 1,688.4 | 1,734.0 |
| [Candidate, default](after/summary.json) | 1,766.1 | 1,849.4 |
| [Control, tiering off](before/untiered/summary.json) | 1,372.2 | 1,364.1 |
| [Candidate, tiering off](after/untiered/summary.json) | 1,372.0 | 1,364.3 |

The default traced processes differed substantially even for the unchanged C# control. Neither the separate process counters nor sampled site weights in those traces give reliable differences of a few bytes. The tiering-off runs corroborate the uninstrumented session result, with about eight extra bytes per SDK page.

## Pooled operations

The [control](control/summary.json) and [candidate](native/summary.json) passed the existing regression checks over 165,888 operations across nine cases. The pooled page case includes provider command creation, connection rental and reset.

| SDK | SDK B/page | C# B/page | Paired p50 vs C# | Paired p99 vs C# |
| --- | ---: | ---: | ---: | ---: |
| 94685fae | 2,863.38 | 2,560.09 | +5.1% | +6.5% |
| 9134a25a | 2,863.38 | 2,560.81 | +6.0% | +8.5% |

The pooled latency gaps **widened** in these runs. Allocation stayed flat. Separate SDK processes do not isolate the change as well as the interleaved comparison. These single-caller page results do not measure 32-client HTTP performance.

## Reproduce

From the eval checkout, replay both text profiles, the interleaved comparison, the marked captures, all six session trials and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/text-read"
python3.13 -B "$probe/order/test_prepared.py" -k text_acquisition
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing all three commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. Only the retained allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision 94685fae69e5cbacb9cf94d46ea70996927483bd
collect_page_study --study matrix --work "$work/native" --revision 9134a25abadd9e337303c19508a8b6b735755e95 --baseline "$work/control/results"
collect_page_study --study text-read --baseline "$work/control/results" --work "$work/previous"
collect_page_study --study text-read --baseline "$work/native/results" --work "$work/optimized"
collect_page_study --study text-pair --baseline "$work/native/results" --work "$work/paired"
collect_page_study --study text-cross --baseline "$work/native/results" --work "$work/crossover"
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
