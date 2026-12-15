# Scalar command binding and retained page latency

**Sharing prepared command metadata and removing the input box saved 160 bytes per page.** The SDK now allocates 1,373 B/page against 1,364 for hand-written C# with both readers retaining a connection and command. That leaves about 9 bytes per page, or 0.7%.

**The previous p99 regression did not repeat in a same-process comparison.** Against C# the new SDK was 4.1% slower at p50 and 5.1% slower at p99. Against the immediately preceding SDK, the p99 difference was +0.23%, with the new build faster in 50 of 108 paired rounds. Separate trials were much more variable. The evidence supports an allocation improvement. It does not show a reliable latency improvement.

The [row decoding follow-up](../row-loop/README.md) separates text and integer costs and compares the optimized reader against this revision.

## Where the allocation went

The [previous study](../boxing/README.md) found integer samples in parameter conversion after eliminating result boxing. To distinguish those samples from allocating a command on every page, the [instrumented client](profile.patch) reads synchronous thread-local allocation counters around each step, separately from the process-wide batch counter. No byte delta spans an await. Each reader owns a connection and a command. The probes run with one request in flight and check every result outside the measured interval.

[SDK da9f30dc](current/summary.json) allocated **184 B/page** across these steps. C# paid 24 B/page to set the Npgsql parameter. The largest avoidable allocation was copying a three-slot parameter array and rebuilding the immutable command description, together 136 B/page. Passing the integer cursor through an object cost another 24 B. The final boxed value passed to the provider still costs 24 B on both paths.

[SDK 9c9cec04](https://github.com/cohesivesystems/cohesive/commit/9c9cec0481e2dca884774e3bddcbb3ee6331b3dd) prepares the [command description](https://github.com/cohesivesystems/cohesive/blob/9c9cec0481e2dca884774e3bddcbb3ee6331b3dd/src/adapters/Cohesive.Adapters.Postgres/PostgresQueryRowsReader.cs) once for native direct arrays with one supported scalar input and immutable constants. Each invocation carries the validated value and its one-based position in a value type. An Int32 input goes straight to the existing signed observation representation. Conversion, text validation and row and byte limits still apply. The [provider binder](https://github.com/cohesivesystems/cohesive/blob/9c9cec0481e2dca884774e3bddcbb3ee6331b3dd/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) checks the entire retained shape before refreshing values. Other executors still get owned parameter snapshots. Tests exercise overlapping reads on two leases, separate snapshots, trailing constant truncation and a shape mismatch after the changed parameter.

| Measured bytes/page | Input | Conversion | Slot array | Descriptor | Npgsql binding | Total |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [535505c8](prior/summary.json) | 24 | 24 | 72 | 64 | 0 | 184 |
| [da9f30dc](current/summary.json) | 24 | 24 | 72 | 64 | 0 | 184 |
| [9c9cec04](bound/summary.json) | 0 | 24 | 0 | 0 | 0 | 24 |
| C# in all three runs | 0 | 0 | 0 | 0 | 24 | 24 |

The [old probe](sdk.patch) measures the clone and descriptor separately. The [new probe](bound.patch) measures the value-type invocation in the descriptor column. The slot-copy site no longer exists, so that counter stays at zero. These counters cover only named binding steps. The independent uninstrumented process delta below checks the end-to-end saving.

## What happened to p99

The [last run](../boxing/README.md) put the retained p99 gap to C# at 7.7% before result unboxing and 10.4% after. The [earlier](prior/summary.json) and [later](current/summary.json) instrumented runs also differed substantially in absolute latency. Even C# went from 257 to 107 µs p99 between them.

For each revision, the diagnostic rotated 128-page blocks between two retained readers over 36 measured rounds after six warmups. Each reader returned 18,432 checked pages. Setup ends just before calling `ExecuteReaderAsync`. Execute includes PostgreSQL, network delivery and continuation scheduling through the return from that await. Read includes the rest of the provider loop. C# constructs DTOs in that loop, while the SDK validates and constructs them during Finish. Finish also includes disposal and session cleanup. The counters themselves add overhead, especially in SDK setup.

The table gives median round p99 in µs for each phase. Outside Execute is computed by removing that interval from **each call** before taking a percentile. Phase percentiles cannot be added. The final column counts how often Execute was the longest interval among the 184 slowest complete calls for each reader.

| Run | Setup | Execute | Read | Finish | Outside Execute | Execute longest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 535505c8 | 5.42 | 242.23 | 7.52 | 6.75 | 20.94 | 181 |
| C# alongside 535505c8 | 0.56 | 253.13 | 3.35 | 2.25 | 5.90 | 179 |
| da9f30dc | 3.44 | 107.73 | 5.88 | 4.12 | 12.02 | 182 |
| C# alongside da9f30dc | 0.27 | 105.40 | 2.04 | 1.02 | 3.25 | 182 |
| [9c9cec04](bound/summary.json) | 1.31 | 80.87 | 4.02 | 2.44 | 6.88 | 180 |
| C# alongside 9c9cec04 | 0.25 | 79.35 | 1.63 | 0.79 | 2.17 | 183 |

The provider await dominates **absolute** tail time on both paths. It does not explain the entire **difference**. After the change the largest remaining gap among the local phase p99s is in the read loop. Session setup was longest on just two of the 184 slowest SDK calls before the change and three after. These observations do not establish that allocation or GC caused the original p99 movement.

An [initial candidate capture](development/summary.json) measured 1.35 µs setup p99 and the same 24 B of binding cost. We repeated it after removing a trailing blank context line from the instrumentation patch so the published patch digest matches the run above. The [original patch](development/bound.patch.gz), [manifest](development/inputs.json) and [samples](development/command.json.gz) are retained separately. To replay that development capture, decompress the patch into a scratch checkout in place of `command/bound.patch` and run the command diagnostic on `command/development` with `command/native` as baseline. Neither instrumented run enters the unmodified comparisons.

### Same-process comparison

The [retained crossover](crossover/summary.json) loaded three unmodified SDKs into separate assembly contexts and checked each adapter digest against the [staged builds](crossover/first/inputs.json). It shared one Npgsql build and gave each of the four readers its own open connection and command. Each reader occupied each position equally often at each cursor. Three fresh client and database pairs ran identical binaries. After eight warmup rounds per trial, 36 measured rounds per trial of 512 calls per reader produced 221,184 checked results. Checks ran after each timer stopped. The [client patch](../command-cross/profile.patch) builds on the [original crossover](../crossover/profile.patch). No SDK probes or EventPipe sessions were active.

| Reader | Median p50 | Paired p50 vs C# | Median p99 | Paired p99 vs C# |
| --- | ---: | ---: | ---: | ---: |
| Hand-written C# | 64.98 µs | — | 85.40 µs | — |
| 535505c8, boxed results | 68.96 µs | +6.5% | 91.25 µs | +6.7% |
| da9f30dc, unboxed results | 67.94 µs | +4.8% | 89.58 µs | +5.5% |
| 9c9cec04, shared command metadata | 67.77 µs | +4.1% | 89.42 µs | +5.1% |

| Direct comparison of p99 | Trial 1 | Trial 2 | Trial 3 | Median of 108 paired ratios | Faster rounds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Unboxed vs boxed | −1.15% | −0.14% | −2.90% | −1.46% | 69/108 |
| New binding vs unboxed | +0.52% | −0.74% | +0.43% | +0.23% | 50/108 |

The earlier p99 regression after unboxing did not reproduce. The new binding changed p50 by −0.35% versus da9f30dc (72/108 wins). Its p99 difference changed sign and stayed below 1% in each trial. We see no consistent p99 gain from the binding change. Each percentage compares the two named arms within a round before taking the median. Separate medians of ratios need not agree with the ratio of medians. Rotating readers controls for short-term changes in server load, although a shared process can spread GC or scheduling pauses across arms.

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| Retained run | SDK B/page | Allocation vs C# | p50 vs C# | p99 vs C# |
| --- | ---: | ---: | ---: | ---: |
| [Control 1](before/first/summary.json) | 1,534 | 1.125× | +6.1% | −1.1% |
| [Control 2](before/second/summary.json) | 1,533 | 1.124× | +4.4% | +16.1% |
| [Control 3](before/third/summary.json) | 1,533 | 1.124× | +10.2% | +10.0% |
| **da9f30dc combined** | **1,533** | **1.124×** | **+6.5%** | **+1.7%** |
| [Candidate 1](after/first/summary.json) | 1,373 | 1.007× | +5.1% | +0.5% |
| [Candidate 2](after/second/summary.json) | 1,373 | 1.007× | +9.7% | +29.7% |
| [Candidate 3](after/third/summary.json) | 1,373 | 1.007× | +13.8% | +4.1% |
| **9c9cec04 combined** | **1,373** | **1.007×** | **+8.2%** | **+7.9%** |

C# allocated 1,364 B/page in both runs. SDK medians fell from 1,533.25 to 1,373.33 B/page, a 10.4% reduction that closed 94.5% of the excess. The SDK’s absolute p99 fell from 211.0 to 174.4 µs while C# fell from 203.1 to 151.9 µs. Relative to the simultaneous C# control the gap **widened**. The same unmodified control SDK also measured +10.4% in the preceding study and +1.7% here. This variation is why we also compared the SDKs side by side.

## Independent allocation traces

The [marked profiles](../retained/profile.patch) warmed 2,048 calls and checked 16,384 measured pages per reader in separate processes. The default EventPipe runs were sensitive to runtime compilation, as [seen previously](../boxing/README.md). The C# control alone moved by 172 B/page. We repeated the diagnostic with `DOTNET_TieredCompilation=0` on the same client and adapter binaries, checking their SHA-256 hashes. Only these additional traces used that runtime setting.

| Trace | SDK B/page | C# B/page |
| --- | ---: | ---: |
| [Control, default](before/summary.json) | 1,920.8 | 1,708.1 |
| [Candidate, default](after/summary.json) | 1,591.7 | 1,880.3 |
| [Control, tiering off](before/untiered/summary.json) | 1,532.3 | 1,364.2 |
| [Candidate, tiering off](after/untiered/summary.json) | 1,372.2 | 1,364.2 |

With tiering off, the [control](before/untiered/sdk.json) sampled 11 parameter arrays, seven command descriptions and two input boxes. The [candidate](after/untiered/sdk.json) sampled none of those. Both sampled integer conversion. EventPipe samples are sparse and cannot give exact per-site counts. The marked process counters in the last two rows show a 160.1 B/page reduction. The uninstrumented session trials are the primary allocation evidence.

## Ordinary pooled reads

The [control](control/summary.json) and [candidate](native/summary.json) passed the existing regression checks over 165,888 checked operations across nine cases. Each trial used a fresh client. The pooled page case includes renting and resetting connections and creating Npgsql commands.

| SDK | SDK B/page | C# B/page | Allocation ratio | Paired p50 vs C# | Paired p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: |
| da9f30dc | 3,019 | 2,554 | 1.182× | +11.3% | +7.0% |
| 9c9cec04 | 2,859 | 2,555 | 1.119× | +5.5% | +3.9% |

Pooled allocation fell by about 161 B/page. The candidate run also had lower C# latency, so comparing raw times across runs would overstate the change. These runs use a single caller and say nothing about 32-client HTTP tails.

## Reproduce

From the eval checkout, replay the three command profiles, the interleaved comparison, the marked captures, all six session trials and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/command"
python3.13 -B "$probe/order/test_prepared.py" -k command
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing all three commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. Only the retained allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision da9f30dcf7b521566187de306b9a5389c09d0a6f
collect_page_study --study matrix --work "$work/native" --revision 9c9cec0481e2dca884774e3bddcbb3ee6331b3dd --baseline "$work/control/results"
for trial in control-first native-first native-second control-second control-third native-third; do
  collect_page_study --study page-session --baseline "$work/${trial%-*}/results" --work "$work/$trial"
done
for rev in control native; do
  collect_page_study --study retained --baseline "$work/$rev/results" --work "$work/$rev-trace"
  python3.13 -B "$probe/profile_allocations.py" "$work/$rev-trace" --study retained-untiered \
    --baseline "$work/$rev/results" --work "$work/$rev-trace/untiered"
done
collect_page_study --study command --baseline "$probe/boxing/control" --work "$work/prior"
collect_page_study --study command --baseline "$probe/boxing/native" --work "$work/current"
collect_page_study --study command --baseline "$work/native/results" --work "$work/bound"
collect_page_study --study command-cross --baseline "$work/native/results" --work "$work/crossover"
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
