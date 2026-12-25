# Integer decoding on typed pages

**Retained page allocation fell 9.9%, from 1,925 to 1,735 bytes per SDK call.** Hand-written C# stayed at 1,364 bytes with both readers retaining a connection and command. The ratio fell from 1.41× to 1.27×, closing 33.9% of the excess. About 371 bytes per page remain. The paired p50 and p99 gaps widened slightly in the retained runs.

The [unboxed projection follow-up](../boxing/README.md) keeps decoded integers typed through construction and repeats the native comparison at SDK `da9f30dc`.

## Separating task allocation from boxing

The [previous profile](../buffers/README.md) sampled about 208 B/page in `Task<int>` allocations. We tested [bfffabf0](https://github.com/cohesivesystems/cohesive/commit/bfffabf0754a48ef366922186d81aba7270a052a) with two [thread-local counter windows](sdk.patch) in a disposable SDK build. The first measures the call that returns Npgsql’s task. The second measures boxing the decoded integer into the object row. Neither crosses an await. Separately, the probe checks whether each task has completed by the time it inspects it. It cannot measure allocations during an asynchronous suspension.

The [counter client](profile.patch) resets totals after every block. It checks each page's size, order and fields. The [replay checks](../../../../../cohesive_evals/order_details/delivery.py) verify cursor mix, field counts, block rotation, process totals and the absence of SDK charges on the C# arms.

| [Measured cost](sites/summary.json) | SDK retained | SDK pooled |
| --- | ---: | ---: |
| Pages | 6,144 | 6,144 |
| Integer reads | 29,184 | 29,184 |
| Tasks still pending at inspection | 0 | 0 |
| Calls with zero provider allocation | 12,288 | 12,288 |
| Provider bytes/page | 198 | 198 |
| Boxing bytes/page | 114 | 114 |

Each page averages 4.75 rows. The 16,896 calls with nonzero allocation averaged 72 bytes each, consistent with an uncached completed task. Boxing cost 24 bytes per integer. Together these costs account for about 56% of the prior 561 B/page excess. The provider call is the larger contributor. The diagnostic totals cover these SDK sites only. The end-to-end comparisons include the C# reader’s own work.

[Npgsql 10.0.3](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlDataReader.cs#L1544-L1576) returns a task even for an already buffered integer. With sequential access, the [asynchronous null check](https://github.com/npgsql/npgsql/blob/v10.0.3/src/Npgsql/NpgsqlDataReader.cs#L1993-L2014) can position the field after reading just its length. A synchronous getter might still wait for the payload.

## SDK change

[SDK 535505c8](https://github.com/cohesivesystems/cohesive/commit/535505c83af4662c71b5b14fd773a3a257929955) reuses four bytes of private workspace for each compiled direct array read. For a non-null binary PostgreSQL `int4` that Npgsql maps to `int`, the [positioned decoder](https://github.com/cohesivesystems/cohesive/blob/535505c83af4662c71b5b14fd773a3a257929955/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) charges the budget before opening the field stream. It verifies the length, awaits exactly four bytes and decodes the signed big-endian value. This avoids a per-value `Task<int>` while allowing the payload to arrive over multiple receives. The decoded integer is still boxed.

This path requires the SDK's binary command and exclusive array workspace. Other physical types keep Npgsql conversions. Already buffered reads keep their existing getters. The [native tests](https://github.com/cohesivesystems/cohesive/blob/535505c83af4662c71b5b14fd773a3a257929955/src/Cohesive.Tests/Postgres/PostgresNpgsqlExecutionTests.cs) cover signed extrema, zero, nulls, neighboring fields, large prefixes, smallint conversion, byte order, cancellation and byte rejection. The [workspace tests](https://github.com/cohesivesystems/cohesive/blob/535505c83af4662c71b5b14fd773a3a257929955/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) check isolation and clearing.

## Independent allocation traces

We ran the [retained client](../retained/profile.patch) in four separate processes, one per SDK revision and reader. Each warmed 2,048 pages and checked 16,384 more after the marked interval. The [control](before/sdk.json) recorded 31 `Task<int>` samples in the scalar getter and Npgsql, about 202 B/page. The [candidate](after/sdk.json) recorded zero such samples. It still sampled boxed integers in `ReadBinaryInt32Async`.

EventPipe samples at roughly 100 KiB intervals. Individual type estimates vary. Profiling itself changes allocation. The process-counter gap under tracing was [479 B/page before](before/summary.json) and [378 B/page after](after/summary.json). The totals below come from uninstrumented runs. The next measurable cost to isolate is the integer box passed through the object row. This study measures its exact cost only on the control.

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| SDK revision | Reader | p50 µs | p99 µs | B/page |
| --- | --- | ---: | ---: | ---: |
| bfffabf0 | C# retained | 84.03 | 207.40 | 1,364 |
| bfffabf0 | SDK retained | 89.74 | 208.19 | 1,925 |
| 535505c8 | C# retained | 87.69 | 211.81 | 1,364 |
| 535505c8 | SDK retained | 97.14 | 211.58 | 1,735 |

| SDK vs retained C# | Bytes ratio | p50 gap | p99 gap |
| --- | ---: | ---: | ---: |
| [Control 1](before/first/summary.json) | 1.412× | +5.8% | +5.2% |
| [Control 2](before/second/summary.json) | 1.411× | +4.9% | +0.2% |
| [Control 3](before/third/summary.json) | 1.411× | +7.4% | +0.5% |
| **Control combined** | **1.411×** | **+6.0%** | **+1.5%** |
| [Candidate 1](after/first/summary.json) | 1.273× | +5.8% | +1.1% |
| [Candidate 2](after/second/summary.json) | 1.272× | +6.9% | +1.9% |
| [Candidate 3](after/third/summary.json) | 1.272× | +6.5% | +12.4% |
| **Candidate combined** | **1.272×** | **+6.3%** | **+2.8%** |

The candidate saved about 190 B/page in each trial. The relative latency gaps widened slightly. The SDK won 11/36 p99 rounds, compared with 14/36 for the control. The [earlier run of the same control](../buffers/after/sessions.json) had a +8.0% p99 gap. The third candidate trial reached +12.4%. These results support the allocation improvement and leave the latency effect uncertain.

## Ordinary pooling

The [control](control/summary.json) and [candidate](native/summary.json) matrices checked 165,888 operations across nine cases and passed the existing regression checks. SDK page allocation fell from 3,411 to 3,220 B/page (1.34× to 1.26× C#). The paired p50 gap narrowed from +11.8% to +8.1%, and p99 from +6.5% to +4.6%. The C# p50 alone moved from 222.6 to 125.9 µs. These separate runs do not establish an absolute latency improvement or predict HTTP performance under load.

## Reproduce

From the eval checkout, replay the integer counters, marked captures, all six session trials, the combined reports and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/integers"
python3.13 -B "$probe/order/test_prepared.py" -k integer
python3.13 -B "$probe/profile_allocations.py" "$study/sites" --study integers --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. The integer counter patch applies to the control revision only. Only the retained allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision bfffabf0754a48ef366922186d81aba7270a052a
collect_page_study --study matrix --work "$work/native" --revision 535505c83af4662c71b5b14fd773a3a257929955 --baseline "$work/control/results"
collect_page_study --study integers --baseline "$work/control/results" --work "$work/sites"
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
