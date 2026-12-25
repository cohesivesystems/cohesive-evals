# Allocation with both page readers retaining a connection

**Cohesive allocated 20.7% less per typed page when both readers retained a connection and command.** SDK allocation fell from 2,968 to 2,354 B/page. Hand-written C# stayed at 1,364 B/page. This closed 38.3% of the excess allocation and moved the ratio from 2.18× to 1.73×. The remaining difference is about 990 B/page.

The [row storage follow-up](../buffers/README.md) measures each temporary allocation site and reruns this comparison at SDK `bfffabf0`.

## Where the bytes went

The [original session study](../socket/README.md) measured 2.18× C# allocation with both readers retaining a command on a dedicated connection. The [fresh control](before/sessions.json) reproduced it. Both readers have to await PostgreSQL, but the SDK also suspended four intermediate operations on the way back to the session. Each allocated an object to hold its state until the read completed.

For the [control profile](before/summary.json), the allocated type identifies the suspended method even when the nearest sampled frame belongs to Npgsql. The largest identifiable SDK-specific group was these four state machines at roughly 618 B/page combined. Object arrays and row buffers together accounted for about 436 B/page. Integer tasks accounted for about 202 B/page.

| Suspended SDK operation | Sampled B/page before |
| --- | ---: |
| `ReadTypedAsync` | 208 |
| `ExecuteCommandAsync` | 156 |
| `ReadRawAsync` | 137 |
| `ExecuteCommandRowsAsync` | 117 |

[SDK d79bf897](https://github.com/cohesivesystems/cohesive/commit/d79bf8972c2c6fb104b10976f74d4e73fabb994b) uses the .NET pooling async method builder for those operations. Each internal `ValueTask` has one consumer. For retained readers the existing session task awaits it directly. Ordinary typed reads convert it to a `Task` at the public boundary. [Native tests](https://github.com/cohesivesystems/cohesive/blob/d79bf8972c2c6fb104b10976f74d4e73fabb994b/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) await earlier tasks again after subsequent reads and check cancellation, projection ownership, transactions and byte and row limits. The SDK does not pool result pages or change query text, connection lifetime or pool reset policy.

The [marker patch](profile.patch) builds on the [unchanged session client](../page-session/profile.patch). In separate Linux processes for each reader and revision, we warmed 2,048 pages, then checked all 16,384 results after the marked batch. EventPipe samples approximately every 100 KiB. A sample weight estimates traffic associated with the allocation that crossed the threshold. Individual type estimates can be noisy. We check their sum against the process allocation counter within 5%. Profiling itself changes allocation, so the headline comes from uninstrumented runs.

The [candidate profile](after/summary.json) no longer sampled any of the four internal state machines. It still sampled the public session task and Npgsql operations. The marked process-counter difference between readers shrank from 1,597 to 975 B/page, close to the 615 B/page reduction in the uninstrumented trials. The clearest remaining group is temporary storage for rows, with about 228 sampled B/page in object arrays and 163 in row buffers. These objects preserve the raw values until projection checks succeed or the reader falls back to canonical assembly.

## Matched native trials

The client runs directly on Linux in the Docker VM against PostgreSQL 17.10, with .NET 10.0.13, Npgsql 10.0.3 and one caller. Each revision ran three fresh trials. The order was control, candidate, candidate, control, control, candidate. Each trial used six warmup rounds and 12 measured rounds. We rotated four blocks of 128 calls per reader in each round. Cursors 512, 1021, 1024 and 0 returned 8, 3, 0 and 8 rows. All 147,456 timed results across both revisions and all four readers passed size, order and content checks. Connection and command acquisition for the retained readers happened outside the measurement.

The [control](before/sessions.json) and [candidate](after/sessions.json) report medians of 36 round statistics. Relative gaps use the median of the SDK/C# ratio within each round. Dividing the displayed medians can give a different answer. The two SDK revisions ran separately.

| Revision | Reader | p50 µs | p99 µs | B/page |
| --- | --- | ---: | ---: | ---: |
| [7627ac5d](https://github.com/cohesivesystems/cohesive/commit/7627ac5dc53f0c03ad92ac1a34a3ef288cd702fb) | C# retained | 61.70 | 167.15 | 1,364 |
| 7627ac5d | SDK retained | 70.65 | 180.19 | 2,968 |
| [d79bf897](https://github.com/cohesivesystems/cohesive/commit/d79bf8972c2c6fb104b10976f74d4e73fabb994b) | C# retained | 59.89 | 126.71 | 1,364 |
| d79bf897 | SDK retained | 66.40 | 151.98 | 2,354 |

| Matched SDK/C# | Control | Candidate | Candidate trials |
| --- | ---: | ---: | --- |
| Bytes/page | 2.176× | 1.726× | [1.725×](after/first/summary.json), [1.724×](after/second/summary.json), [1.726×](after/third/summary.json) |
| p50 gap | +8.8% | +7.1% | +3.5%, +10.6%, +8.7% |
| p99 gap | +17.1% | +9.5% | +8.4%, +5.7%, +16.8% |

The allocation reduction repeated in all three trials. Latency is less conclusive. The candidate beat C# in just 3/36 p50 and 7/36 p99 rounds. The [earlier run of the same control](../socket/sessions.json) had a 1.4% p99 gap, compared with 17.1% here. C# p99 also moved substantially across runs. The smaller gap versus this fresh control does not establish a repeatable latency improvement.

## Ordinary pooled reads

The separate [control](control/summary.json) and [candidate](native/summary.json) matrices ran all nine operations with ordinary pooling. They checked 165,888 operations in total. The candidate passed the existing regression thresholds. SDK page allocation fell from 4,558 to 4,023 B/page (1.78× to 1.57× C#). The paired p50 gap widened from 4.7% to 7.6% and the p99 gap narrowed from 10.3% to 3.6%. These single-client typed page measurements do not establish a change in HTTP latency under load.

## Reproduce

From the eval checkout, replay the marked captures, all six session trials, the combined reports and the pooled comparison offline.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/retained"
python3.13 -B "$probe/order/test_prepared.py" -k retained
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
```

For fresh evidence use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both commits. The diagnostic commands select the SDK revision from the supplied matrix and rebuild in a fresh directory. Only the allocation profiles use EventPipe. The [analyzer](../cpu/Stacks/AllocationStacks.cs) reduces the marked traces to weighted samples. Keep the full traces in the scratch directory.

```sh
work=$(mktemp -d)
collect_page_study() {
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" "$@"
}
collect_page_study --study matrix --work "$work/control" --revision 7627ac5dc53f0c03ad92ac1a34a3ef288cd702fb
collect_page_study --study matrix --work "$work/native" --revision d79bf8972c2c6fb104b10976f74d4e73fabb994b --baseline "$work/control/results"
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
