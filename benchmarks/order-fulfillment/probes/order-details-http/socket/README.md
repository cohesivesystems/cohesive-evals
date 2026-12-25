# Typed page reads and PostgreSQL session resets

**The opt-in typed session reduced p50 by 13.9%, p99 by 12.6% and managed allocation by 34.9% versus pooled SDK reads.** The new path won 34, 32 and 36 of 36 paired rounds respectively. When both readers retained a connection and command, Cohesive took 8.6% longer at p50 and 1.4% longer at p99, with 2.18× the allocation of hand-written C#.

The [retained allocation follow-up](../retained/README.md) profiles both readers under the same reuse policy and reruns this comparison with SDK `d79bf897`.

## What delayed ExecuteReaderAsync

The [decoder study](../decoder/README.md) located most of the slow-call time inside `ExecuteReaderAsync`. On SDK [08e9fe0a](https://github.com/cohesivesystems/cohesive/commit/08e9fe0aba9de0e8b63672555a35e4ed7834e620) we ran the same single-client typed page with one dedicated pool per reader and per reset policy. We rotated order at each cursor and checked all 55,296 diagnostic calls in nine Linux processes against PostgreSQL 17.10 in the Docker VM. Each process warmed up for five rounds and measured 12 rounds of 128 calls per arm. The [client](profile.patch) and [provider markers](../tail/sdk.patch) reuse the [socket timer](../io/TailTiming.cs.in) from the HTTP study.

The largest measured interval was waiting for socket data. The biggest removable cost we isolated was **resetting the session between independent calls**. Npgsql sent the pool reset ahead of the prepared query, and the reset added 176 response bytes on average. The first receive could contain only the reset response. A second receive can require another worker handoff, even when there was only one outgoing request. SQL execution itself was similar for both readers.

The [logged split run](profile/summary.json) matched reset, bind and execute durations to individual operations by backend PID and sequence between prepared-statement snapshots. The [verifier](../../../../../cohesive_evals/order_details/delivery.py) checks prepared execution counts and unchanged SQL across reset policies. Times in µs are means over the indicated calls. Each tail comprises 72 calls, the two slowest by command duration in each 128-call round. PostgreSQL timings overlap client intervals and cannot be added to them.

| Logged population | Command | Dispatch | Socket | Worker handoff | Provider remainder | PG reset | PG bind | PG execute |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C# pooled, all | 231.1 | 28.9 | 139.5 | 47.1 | 15.7 | 37.0 | 7.8 | 17.5 |
| SDK pooled, all | 241.7 | 30.0 | 144.2 | 51.3 | 16.1 | 34.8 | 9.9 | 16.8 |
| SDK without reset, all | 202.2 | 30.6 | 128.0 | 34.8 | 8.7 | 0 | 15.3 | 17.7 |
| C# pooled, tail | 704.3 | 56.3 | 403.1 | 198.2 | 46.6 | 65.4 | 12.8 | 33.1 |
| SDK pooled, tail | 699.5 | 60.6 | 403.4 | 205.3 | 30.3 | 65.6 | 15.2 | 43.4 |

Dispatch ends at the first receive. The timer sums all receives and counts work between receives and resumption of the caller in the provider remainder. With standard scheduling, delivery already includes worker dispatch. To estimate that part separately, the split diagnostic requests inline socket completion and explicitly yields to a worker before returning bytes to Npgsql. This intervention changes scheduling. Its handoff measurement cannot recover the exact stock queue delay. Socket time includes waiting for the backend, transport and event notification. It cannot establish a pure network latency.

### Reset intervention

Only the isolated diagnostic pools used `No Reset On Close`. The table compares the SDK with and without that reset over 4,608 calls per condition. Percentages are medians of paired command-duration ratios. The unlogged split tail averaged 410.7 µs in socket waits and 209.5 µs in worker handoff. Those waits also occur in C#.

| Diagnostic | Multiple receives, pooled → no reset | p50 change | p99 change | p99 wins |
| --- | ---: | ---: | ---: | ---: |
| Standard scheduling | 1,237 → 0 | −10.2% | −9.5% | 21/36 |
| Split, no logging | 3,826 → 0 | −8.4% | −16.4% | 27/36 |
| Split, duration logging | 4,184 → 0 | −16.3% | −22.3% | 31/36 |

The reset intervention affects PostgreSQL work, response size and receive scheduling together. The largest interval is shared by both implementations. These observations do not explain every burst or uniquely attribute the SDK/C# gap to resets.

## SDK change

[7627ac5d](https://github.com/cohesivesystems/cohesive/commit/7627ac5dc53f0c03ad92ac1a34a3ef288cd702fb) adds `OpenReadSessionAsync` to the typed reader. The caller can retain one command on one connection for a short sequence within a single trust boundary.

```csharp
await using var session = await page.OpenReadSessionAsync(token);
var first = await session.ReadAsync(0, token);
var next = await session.ReadAsync(8, token);
```

Each call gets a new statement snapshot, fresh parameter values, the original row and UTF-8 limits and the prepared projection policy. The session clears inputs after each read and rejects overlapping reads, premature disposal and ambient transactions. Server state persists across calls. Dispose promptly to release the pool slot and use a transaction when multiple reads need a stable snapshot. Ordinary pooling and its reset policy are unchanged. The [typed page tests](https://github.com/cohesivesystems/cohesive/blob/7627ac5dc53f0c03ad92ac1a34a3ef288cd702fb/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) include an intervening commit and recovery after a budget rejection.

## Uninstrumented typed pages

The [session client](../page-session/profile.patch) uses published SDK binaries with ordinary pool reset settings. Pooled calls rent and return a connection for every page. For the retained arms, both C# and the SDK hold a dedicated connection and reuse a command. Lease acquisition and disposal are outside timing. The session savings include command and parameter reuse as well as avoiding resets between pages.

Each of the [first](first/summary.json), [second](second/summary.json) and [third](third/summary.json) trials uses fresh binaries, processes and databases. After six warmup rounds each trial measures 12 rounds with four rotated blocks of 128 pages per reader. All 73,728 results were checked for size, order and content. Each cursor cycle returns 8, 3, 0 and 8 rows. Absolute figures below are medians of 36 round statistics. [Relative comparisons](sessions.json) use within-round ratios, so dividing the displayed medians can give a different result and even a different direction.

| Reader | p50 µs | p99 µs | Bytes/page |
| --- | ---: | ---: | ---: |
| C# pooled | 73.47 | 151.48 | 2,555 |
| SDK pooled | 76.60 | 195.33 | 4,557 |
| C# retained | 64.90 | 160.08 | 1,364 |
| SDK retained | 68.68 | 139.04 | 2,968 |

Against its own pooled path, the SDK session cut p99 by 15.0%, 7.4% and 12.4% by trial. Against retained C# the corresponding changes were −4.0%, +4.9% and +9.7%. The SDK won 17/36 matched p99 rounds. The 1.4% paired gap does not establish a consistent advantage for either reader. C# also benefited from retaining its command. Its allocation fell by 46.6%, which explains the higher relative allocation ratio under matched reuse.

### Ordinary pooling check

The [control](control/summary.json) and [new SDK](native/summary.json) each ran the [nine-operation matrix](../matrix/README.md) without using sessions, for 165,888 checked operations. Pooled SDK page allocation was 4,547 and 4,557 bytes respectively. The p50 gap widened from 5.4% to 12.9%, and p99 went from 1.7% faster to 15.1% slower. C# median time also moved from 65.1 to 142.9 µs. The new SDK passed all regression checks against the fresh control and the [historical archive](../decoder/native/summary.json). The unchanged control crossed the historical sibling and nested p50 thresholds. These runs show no speedup for callers that keep using ordinary pooling.

## Reproduce

From the eval repository root, verify the saved profiles, snapshots, native trials and combined report.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
study="$probe/socket"
python3.13 -B "$probe/order/test_prepared.py" -k socket
python3.13 -B "$probe/order/test_prepared.py" -k typed_sessions
python3.13 -B "$probe/profile_allocations.py" "$study/profile" --study socket --baseline "$study/control"
python3.13 -B "$probe/profile_allocations.py" "$study/native" --study matrix --baseline "$study/control"
for run in first second third; do
  python3.13 -B "$probe/profile_allocations.py" "$study/$run" --study page-session --baseline "$study/native"
done
```

For a fresh run, use Docker, .NET 10, the [pinned images](native/inputs.json) and a `COHESIVE_SDK` checkout containing both revisions. Diagnostics require the tested .NET and Npgsql socket hooks. Only normalized server timings are archived. Detailed server logs stay in the scratch directory. The [existing HTTP comparison](../io/README.md) and this study share the same [server duration parser](../../../../../cohesive_evals/order_details/server.py).

```sh
work=$(mktemp -d)
old=08e9fe0aba9de0e8b63672555a35e4ed7834e620
new=7627ac5dc53f0c03ad92ac1a34a3ef288cd702fb
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$old" --work "$work/control"
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study socket --baseline "$work/control/results" --work "$work/profile"
python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study matrix --revision "$new" --work "$work/native" --baseline "$work/control/results"
for run in first second third; do
  python3.13 -B "$probe/profile_allocations.py" "$COHESIVE_SDK" --study page-session --baseline "$work/native/results" --work "$work/$run"
done
python3.13 -B - "$work" <<'PY'
import sys
from pathlib import Path
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.delivery import session_summary

root = Path(sys.argv[1])
trials = [read_json(root / run / "results/summary.json") for run in ("first", "second", "third")]
dump(root / "sessions.json", session_summary(trials))
PY
```
