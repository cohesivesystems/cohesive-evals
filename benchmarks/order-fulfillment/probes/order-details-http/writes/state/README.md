# Typed PostgreSQL write allocations

**[Insert and optimistic-update p99 follow-up](../latency/README.md)** found less than 1% change in both schedules across 24 matched processes. The 168 B saving held.

[SDK #886](https://github.com/cohesivesystems/cohesive/pull/886) removes **168 bytes per typed write** in an isolated repository check. With both writers reusing commands, the fresh native update gap fell from 720 to 552 B, closing 23% of the difference. This is a single-client result.

## Where the bytes went

The [previous update trace](../commands/candidate/profile/update-sdk.json) included the immutable observation and its backing values, an entity state wrapper, and two enumerators in validation. To distinguish retained data from temporary objects, the [control](state.patch) calls the real typed repository mapping extension against an in-memory sink. The sink retains the last request and returns a prebuilt task. One pass also calls the same entity definition validation used by PostgreSQL. It checks the mapped request against a canonical snapshot. Each loop warms up for 2,048 calls, then reads the current thread allocation counter over 16,384 calls.

| Managed bytes per call | [Before](baseline/control/summary.json) | [After](candidate/control/summary.json) |
| --- | ---: | ---: |
| Map one typed request, including its snapshot | 360 | 304 |
| Map and validate that request | 472 | 304 |
| Validate an existing observation | 112 | 0 |
| Construct a full state with lineage | 320 | 320 |
| Wrap an existing snapshot in state and lineage | 56 | 56 |
| Construct only the request | 40 | 40 |
| Enumerate the observation through its dictionary interface | 72 | 72 |

These are overlapping controls. The largest **avoidable** cost was validation. The dictionary enumerator accounts for 72 B. The remaining 40 B are consistent with the boxed required-field enumerator seen in the trace. The SDK now walks present ordinals and an immutable required-field array. It still validates each field against the receiving definition and checks for missing required values.

The mapper also saved 56 B by calling `EntityDefinition.CreateSnapshot` directly. State callers still get a lineage. Subtracting the 40 B request leaves 264 B for the immutable snapshot and its backing data in this fixture. These objects escape the call and can be retained by consumers. The sink excludes connection, command execution, caller continuations and construction of the returned repository result.

The [new update trace](candidate/profile/update-sdk.json) still samples snapshot backing values. It contains no samples for the temporary `EntityState` or the two validation enumerators. These eight additional 16,384-call traces used the original [write profiler](../profile.patch) in separate processes. They are sampling evidence. The thread-local controls measure exact allocations for the isolated calls, and the matched uninstrumented matrix measures the end-to-end gap.

## Both writers reuse commands

The [baseline](baseline/matched/summary.json) uses [45f9d476](https://github.com/cohesivesystems/cohesive/commit/45f9d476e848678c4d368b819ac77675770bd6b5). The [candidate](candidate/matched/summary.json) uses [13974b1b](https://github.com/cohesivesystems/cohesive/commit/13974b1bbd12ed961b5646f4295b2343b591818b). Both apply the [same C# control](../commands/reuse.patch). Each control uses the same SDK and Npgsql binaries as its own explicit matrix. Only the matrix DLL changes. The SDK also includes a [worker fence correction](https://github.com/cohesivesystems/cohesive/commit/31e446b101e2e527747bf5752c53c8bb8a58381d). The measured repository does not bind a worker fence.

| Operation | SDK B before → after | C# B after | Excess B before → after | Final gap | p50 gap before → after | p99 gap before → after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Insert | 2,220 → 2,052 | 1,500 | 720 → 551 | +36.8% | +4.08% → +0.90% | −1.99% → +5.89% |
| Update | 2,180 → 2,012 | 1,460 | 720 → 552 | +37.7% | +3.50% → +3.14% | +4.04% → +2.01% |
| Two-row transaction | 4,984 → 4,645 | 3,075 | 1,909 → 1,571 | +51.2% | +4.41% → +1.62% | +8.43% → +2.17% |
| Optimistic update | 2,203 → 2,036 | 1,484 | 719 → 552 | +37.2% | +0.34% → +0.59% | −1.92% → +7.92% |

Bytes are medians. Excess bytes subtract unrounded medians. Percentages are medians of 36 within-round SDK/C# ratios. The original writer still creates a command per call. Against that writer the [concise matrix](candidate/concise/summary.json) shows 18–32% fewer allocated bytes for Cohesive. The optimized comparison above is the basis for the remaining gap.

## Insert latency alert and repeats

The [first explicit matrix](candidate/explicit/summary.json) triggered the existing insert p99 alert against the [previous session](../commands/candidate/explicit/summary.json). All three SDK/C# trial ratios were around 1.25 against a previous median of 0.876. Even C# insert p99 rose from 199 to 624 µs between these sessions. Other containers were busy during the investigation. The data cannot apportion that change to host load or SDK code.

We kept the original alert and then repeated the exact [before](baseline/repeat/summary.json) and [after](candidate/repeat/summary.json) binaries on fresh databases. The insert p99 gap moved from +0.52% to +6.99%. The three new candidate ratios were 1.158, 0.920 and 1.129. The matched optimized writers also showed higher relative insert and optimistic-update p99, while update and transaction p99 moved down. The original 25% gap did not persist. A smaller regression remains possible. These 128-call batches estimate p99 from the second-slowest call. A longer same-process test with alternating SDK revisions would resolve the tail more reliably.

The repeat, optimized-writer and concise comparisons passed the existing nine-case regression checks. The offline test also reproduces the initial alert. No budgets changed.

## Scope and reproduction

All **497,664** new timed operations, including **221,184 writes**, are archived. Six matrices ran in separate processes on Linux with .NET 10.0.13 and PostgreSQL 17.10. Each used three launches, nine cases, six warmup rounds, 12 measured rounds, two implementations and 128 calls per batch. The collection order was candidate explicit, candidate matched, baseline matched, candidate concise, baseline explicit repeat and candidate explicit repeat. The benchmark uses a one-connection pool with normal resets, checks stored values and versions, verifies concurrency tokens and tests rollback on a stale second write. It does not measure concurrent load.

Separate allocation profiles and thread-local controls are excluded from these totals. The tests use the [archived baseline](../commands/candidate) and the new candidate. Reproduce the offline checks from the eval root.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_state
```

For new runs set `sdk` to a Cohesive clone containing both revisions. Docker and .NET 10 are required. The original explicit build directories supply all managed dependencies to the matched and mapper controls. The archived baseline binaries were available locally for this run. Build them anew for a fresh comparison.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
for build in baseline candidate; do
    dir="$work/$build"
    mkdir "$dir"
    if [ "$build" = baseline ]; then
        revision=45f9d476e848678c4d368b819ac77675770bd6b5
    else
        revision=13974b1bbd12ed961b5646f4295b2343b591818b
    fi
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
done
for build in candidate baseline; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/explicit" --study write-reuse --baseline "$dir/explicit/results" --work "$dir/matched"
done
python3.13 -B "$profile" "$sdk" --study authoring --baseline "$work/candidate/explicit/results" --work "$work/candidate/concise"
for build in baseline candidate; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/explicit" --study matrix-repeat --baseline "$dir/explicit/results" --work "$dir/repeat"
done
for build in baseline candidate; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/explicit" --study write-state --baseline "$dir/explicit/results" --work "$dir/control"
done
python3.13 -B "$profile" "$sdk" --study writes --baseline "$work/candidate/explicit/results" --work "$work/candidate/profile"
```
