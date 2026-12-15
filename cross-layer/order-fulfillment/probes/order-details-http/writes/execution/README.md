# PostgreSQL mapped write execution

**Pooling the inner write continuation closed about 28% of the remaining allocation gap.** With both writers reusing commands the single-row gap went from 552 B to 400 B. The two-row transaction gap fell by about 300 B. This measures one warmed client. Savings depend on runtime pool reuse under load.

[Baseline ff6f99dc](https://github.com/cohesivesystems/cohesive/commit/ff6f99dc09f2a23e291cb5216a4d98ea429ffcdb) · [Candidate cad33ce5](https://github.com/cohesivesystems/cohesive/commit/cad33ce532133a09dea8aa03f3c79c411cd0b759)

**[Transaction p99 follow-up](latency/README.md)** found a +0.62% interleaved p99 change versus the merged SDK and a +1.36% gap to optimized C#. The prior 7–9% gap did not persist. The fresh native rerun saved 292 B per two-row transaction.

## Both writers reuse commands

| Write | [SDK before](baseline/matched/summary.json) | [SDK after](candidate/matched/summary.json) | Optimized C# after | Gap before → after | Paired bytes vs C# after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Insert | 2,050 B | 1,901 B | 1,501 B | 552 → 400 B | +26.6% |
| Update | 2,011 B | 1,862 B | 1,462 B | 552 → 400 B | +27.3% |
| Optimistic update | 2,035 B | 1,886 B | 1,486 B | 552 → 400 B | +26.9% |
| Two-row transaction | 4,645 B | 4,343 B | 3,074 B | 1,566 → 1,269 B | +41.3% |

The gap narrowed by 152 B per single write. The SDK median itself fell about 149 B and the C# median rose about 3 B. Reversing SDK launch order with the same binaries gave single-row gaps of 399–401 B and a two-row gap of 1,266 B ([before](baseline/repeat/summary.json), [after](candidate/repeat/summary.json)). The extra baseline-first confirmation measured 400 B for all three single-row gaps and 1,261 B for the pair ([before](baseline/confirm/summary.json), [after](candidate/confirm/summary.json)).

Against the original command-per-call C# implementation the candidate used 32–37% fewer bytes for single writes and 24% fewer for the pair ([before](baseline/explicit/summary.json), [after](candidate/explicit/summary.json)). That comparison includes the different command lifetimes.

## Attribution

The [baseline traces](baseline/trace/summary.json) recorded 26 insert, 20 update, 16 optimistic update and 58 two-row allocation samples for the private `UpsertMapped` state machine. The [candidate traces](candidate/trace/summary.json) had zero such samples across all four SDK runs. Pool misses can still allocate. Each trace covers 16,384 calls after 2,048 warmups in its own process. Sampling identifies the site. The uninstrumented matrices above measure the net saving.

## What changed

The typed writer awaits Npgsql and returns an immutable snapshot. Its public `Task<EntitySnapshot>` can be awaited repeatedly. The inner `UpsertMapped` state machine has a single consumer inside the repository. [SDK #906](https://github.com/cohesivesystems/cohesive/pull/906) uses the runtime's pooled async value-task builder for that inner operation. The local transaction path consumes the operation once. History continues to use its existing transaction helpers. The change leaves connection checkout and reset, command disposal on failure, parameter binding and `xmin` checks intact.

The [baseline](baseline/state/summary.json) and [candidate](candidate/state/summary.json) thread-local controls both measure 304 B for mapping and validation. The request alone costs 40 B and the owned snapshot and backing values account for the other 264 B in this fixture. The 304 B explains roughly three quarters of the remaining 400 B. The other ~96 B is a net difference between two implementations. The SDK returns a full result snapshot and C# returns a token string. We have not attributed that residual to a particular object.

## Measurement

A single serial client talks directly to PostgreSQL 17.10 on the Docker Linux bridge, with .NET 10 and a one-connection pool. Both writers use auto-prepare. Each standalone call checks out and closes its connection. The atomic case writes two rows in one transaction. The [matched C# control](../commands/reuse.patch) keeps one spare command per SQL template. [Original C#](../../matrix/Writes.cs) creates a new command per write.

Each of the eight nine-case matrices used three new processes and databases, six warmup rounds, then 12 measured rounds of 128 calls per arm. Case and arm order rotate. Across 663,552 measured operations, 294,912 were write calls including 73,728 atomic pairs. Checks cover read values, distinct numeric concurrency tokens, persisted rows and rollback after a stale second write. Percent changes use the median of 36 within-round SDK/C# ratios per matrix. Byte gaps subtract the two arm medians before rounding. Trace and mapper calls are separate.

## Latency checks

The table shows the paired p99 change against optimized C# within each run. Each cell compares the old and new SDK ratios from separate launches. A positive value means the SDK took longer than C#.

| Workload | Baseline first | Candidate first | Confirmation |
| --- | ---: | ---: | ---: |
| Insert | −4.3% → −2.6% | +3.5% → +7.5% | +5.0% → −3.7% |
| Update | +1.6% → −2.8% | −7.6% → −3.1% | +13.5% → −2.9% |
| Optimistic update | −2.5% → −15.0% | −10.2% → +0.8% | −5.9% → +6.2% |
| Two-row transaction | +5.4% → +8.6% | −2.4% → +8.1% | −0.3% → +7.0% |

Other containers were active during collection. The optimized C# transaction median ranged from 234 to 468 µs across the initial and reversed launches. The candidate had a 4.4–6.2% paired transaction p50 gap in those runs. We added the confirmation after observing the two p99 gaps near 8%. The confirmation showed transaction p50 at +1.6% and p99 at +7.0% against optimized C#. The merged SDK was at +1.4% and −0.3% respectively. All matrix regression checks passed, including the 25% persistent p99 budget. The smaller transaction p99 gap recurred in all three candidate matrices. Each batch contains just 128 calls and the revisions ran in separate processes. This prompted the [direct interleaved comparison with an identical-build control](latency/README.md).

## How to verify

From the eval repository root with Python 3.13, replay all eight matrices, the mapping controls and the 16 reduced EventPipe traces. The tests check source and assembly pins, raw trial hashes, the unchanged mapping cost, the reduction in sampled inner state machines and the paired regression budgets.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_execution
```

For fresh captures set `sdk` to a Cohesive clone containing both commits. Use Docker and .NET 10. Reuse the original export directory for each build so every control runs with identical provider and SDK assemblies. The collection below runs the two initial comparisons in baseline-first order and the matched repeats in candidate-first order. It finishes with an extra baseline-first confirmation. Each repeat uses its saved executable.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
for build in baseline candidate; do
    dir="$work/$build"
    mkdir "$dir"
    if [ "$build" = baseline ]; then
        revision=ff6f99dc09f2a23e291cb5216a4d98ea429ffcdb
    else
        revision=cad33ce532133a09dea8aa03f3c79c411cd0b759
    fi
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    python3.13 -B "$profile" "$dir/explicit" --study write-reuse \
        --baseline "$dir/explicit/results" --work "$dir/matched"
done
for build in candidate baseline; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/matched" --study matrix-repeat \
        --baseline "$dir/matched/results" --work "$dir/repeat"
done
for build in baseline candidate; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/explicit" --study write-execution \
        --baseline "$dir/explicit/results" --work "$dir/trace"
    python3.13 -B "$profile" "$dir/explicit" --study write-state \
        --baseline "$dir/explicit/results" --work "$dir/state"
done
for build in baseline candidate; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/matched" --study matrix-repeat \
        --baseline "$dir/matched/results" --work "$dir/confirm"
done
```

The archive keeps the contents of each matrix's `results/` directory and the diagnostic JSON files. The baseline profiles were collected before building the candidate. The [profiling patch](../profile.patch) checks the returned transaction IDs and stored values and marks only the measured calls for EventPipe. The separate [mapping control](../state/state.patch) measures thread allocations with an in-memory sink.
