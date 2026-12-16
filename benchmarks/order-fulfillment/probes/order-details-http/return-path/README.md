# Returning pooled PostgreSQL pages to the caller

**With equivalent async wrappers, `ReadOnceAsync` cut whole-page p99 by 1.9% and saved 73 B/page.** It was 1.5% behind hand-written C# at p99. With both results forwarded directly the new API used less memory but measured 1.1% slower at p99 than Task forwarding. These results cover single-caller typed page reads on native PostgreSQL.

## Where the return time went

The [previous profile](../page-project/README.md) grouped everything after the projection workspace was released into one interval. The [SDK marker](sdk.patch) now starts just after the workspace is cleared and returned. The [client](profile.patch) takes a timestamp when its first await resumes and another at the outer caller. We recorded managed thread changes at both boundaries.

The existing `ReadAsync` converts the typed reader's pooled `ValueTask` to a reusable `Task`. The [initial diagnostic](before/summary.json) used [fe4ddf34](https://github.com/cohesivesystems/cohesive/commit/fe4ddf3423c0597e2cbb2f57b4215e942f9047bd) with a [temporary method](preview.patch) returning the same internal value directly. Across 36 rounds, bypassing conversion cut p99 to the first awaiter by 26.6% and p99 through both awaits by 20.9%. We repeated the diagnostic with the published API on [644ae72c](https://github.com/cohesivesystems/cohesive/commit/644ae72ca01bf0aaf128bb489bd0c894fa42b86e). All comparisons below use the same SDK for both arms within each round.

| [Published SDK diagnostic](after/summary.json) | Task p99 | Single await p99 | Paired change | Wins |
| --- | ---: | ---: | ---: | ---: |
| Workspace release to first awaiter | 0.563 µs | 0.459 µs | −23.2% | 32/36 |
| First awaiter to outer caller | 0.334 µs | 0.334 µs | 0.0% | 15/36 |
| Entire return | 0.854 µs | 0.708 µs | −15.8% | 32/36 |

The largest measured cost was completing the SDK operation and resuming its immediate consumer. Skipping the conversion reduced median return time by 19.7%. The outer wrapper's median paired ratio was 1.00 at both p50 and p99. Forwarding the original Task directly also helped, with a median round p99 of 0.584 µs for the entire return. Individual stage percentiles do not add up to the total.

There were no observed thread changes during return across 55,296 timed SDK reads per diagnostic, including the forwarded Task. Same-thread queues and preemption remain possible. The markers do not measure time inside the scheduler or thread changes earlier in the database read.

## API and usage

```csharp
// Consume this invocation once.
var page = await reader.ReadOnceAsync(cursor, cancellationToken);

// Keep the reusable Task when several consumers need the same operation.
var shared = reader.ReadAsync(cursor, cancellationToken);
```

[ReadOnceAsync](https://github.com/cohesivesystems/cohesive/blob/644ae72ca01bf0aaf128bb489bd0c894fa42b86e/src/adapters/Cohesive.Adapters.Postgres/PostgresPersistenceRegistration.cs) exposes the existing pooled operation on the concrete prepared PostgreSQL reader. Await each returned value once. Every call starts an independent read. The existing Task API and the query interface retain their previous contract. Both entry points share binding, validation, cancellation, fallback and connection handling. [Native tests](https://github.com/cohesivesystems/cohesive/blob/644ae72ca01bf0aaf128bb489bd0c894fa42b86e/src/Cohesive.Tests/Postgres/PostgresArrayProjectionTests.cs) cover readers waiting on a single pool slot, repeated Task awaits, cancellation, strict rejection and recovery after a byte limit error.

## Whole-page comparisons

The [wrapped rotation](crossover/summary.json) compares the same async Task-returning client method using either `await page.ReadAsync(cursor)` or `await page.ReadOnceAsync(cursor)`. The client methods have identical responsibilities. A third SDK arm forwards the original Task directly. The hand-written C# baseline reads the same fields from Npgsql.

| Wrapped rotation | p50 vs C# | p99 vs C# | [Bytes/page](allocation/summary.json) |
| --- | ---: | ---: | ---: |
| Wrapped Task (`task`) | +2.80% | +3.02% | 1,659 |
| Wrapped ValueTask (`once`) | +2.24% | +1.47% | 1,586 |
| Forwarded Task (`forward`) | +1.98% | +1.58% | 1,554 |
| Hand-written C# | — | — | 2,555 |

With matching wrappers, `ReadOnceAsync` reduced p50 by 0.46% (147/216 wins) and p99 by 1.89% (133/216). The p99 improvement was 0.70% in the first three processes and 3.13% in the repeat. All six favored the new API. Allocation dropped by 4.4%, about 73 B/page, and was 37.9% below C#. Against a forwarded Task the wrapped ValueTask was essentially tied at p99 (−0.27%, 110/216 wins) and allocated 2.0% more. This is why the second experiment removes both wrappers.

The [direct rotation](direct-crossover/summary.json) tests a client that simply passes through the SDK return value. Its [allocation run](direct/summary.json) measures the same three SDK callers without clock markers inside the reader.

| Direct rotation | p50 vs C# | p99 vs C# | Bytes/page |
| --- | ---: | ---: | ---: |
| Wrapped Task (`task`) | +3.01% | +2.97% | 1,665 |
| Forwarded Task (`forward`) | +2.11% | +2.18% | 1,561 |
| Forwarded ValueTask (`once`) | +2.18% | +1.85% | 1,473 |
| Hand-written C# | — | — | 2,563 |

Direct ValueTask forwarding allocated 5.6% less than Task forwarding (36/36 wins) and 42.5% less than C#. Against the forwarded Task, its p50 was essentially flat (+0.03%) and p99 was **1.07% slower** (98/216 wins). The first and second groups of three trials measured +1.36% and +0.35% respectively. Pairing the two methods directly gives the relevant comparison. Subtracting their separate median gaps to C# can even reverse the direction.

Use the single-consumer operation to avoid allocations when the caller can honor its lifetime. Forwarding the existing Task remains reasonable for a pass-through API, particularly if another consumer may await it again.

## Existing callers

The [unmodified matrix](native/summary.json) continues to use `ReadAsync` through the original combined SDK/C# fixture method. All nine checks passed. Its page p50 and p99 were 3.3% and 3.5% above C#, with 1,763 B/page versus 2,555 for C#. The [matched trials](sessions/sessions.json) put pooled p99 0.7% below C# and retained p99 4.8% above. These runs verify compatibility and do not exercise the new entry point. The dedicated comparisons use small client methods, so their absolute allocations differ from the combined fixture's async state machine. Each reported saving compares readers within one study.

## Measurements and reproduction

One serial client in the Docker Linux VM used .NET 10.0.13, Npgsql 10.0.3 and PostgreSQL 17.10. Each trial started a fresh client and database. All four readers shared the same one-connection pool with normal resets and auto-prepare enabled. Each response was checked for length, order and every field. Cursors 512, 1021, 1024 and 0 yield 8, 3, 0 and 8 rows. The SDK enforces the same eight-row and 65,536-byte page limits.

* The return diagnostics and [allocation blocks](../return-alloc/profile.patch) follow the [session schedule](../page-session/profile.patch). Each group of three trials has six warmup rounds and twelve measured rounds per trial, with four rotating blocks of 128 calls per reader per round. That gives 73,728 checked timed pages per group. Process allocation deltas bracket each block. Only runs without timing markers supply allocation claims.
* The [per-call comparisons](../return-cross/profile.patch) rotate the four readers through each position equally for each cursor. Each trial has eight warmups and 36 measured rounds of 512 pages per reader. Each six-trial set checks 442,368 timed pages. All comparisons report medians of within-round ratios. The median of each reader's raw measurements need not reproduce the paired ratio. Rounds sharing a process are correlated.
* The [forwarding variant](../return-direct/profile.patch) changes only the client method that returns the single-use result. The label `once` identifies this method in both runs. Only the direct variant removes its outer async wrapper. The two control labels `task` and `forward` keep the same code in both runs.

From the eval checkout root, set `sdk` to a Cohesive checkout containing both SDK commits. Collection needs Docker, Python 3.13 and .NET 10.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
prior="$probe/page-project/native"
run_page_study() {
    python3.13 -B "$probe/profile_allocations.py" "$@"
}

# Replay saved results and run failure checks offline.
python3.13 -B "$probe/order/test_prepared.py" -k page_return

# Collect with pinned source exports and isolated workloads.
work=$(mktemp -d)
run_page_study "$sdk" --study return-path --baseline "$prior" --work "$work/before"
run_page_study "$sdk" --study matrix --baseline "$prior" --work "$work/native" --revision 644ae72ca01bf0aaf128bb489bd0c894fa42b86e
base="$work/native/results"
for study in return-path return-alloc return-cross return-direct return-direct-cross
do
    run_page_study "$sdk" --study "$study" --baseline "$base" --work "$work/$study"
done
for trial in first second third
do
    run_page_study "$sdk" --study page-session --baseline "$base" --work "$work/$trial"
done
```
