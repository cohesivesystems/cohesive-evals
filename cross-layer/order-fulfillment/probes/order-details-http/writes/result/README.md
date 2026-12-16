# PostgreSQL write allocations with equivalent results

**Retaining an immutable result explains about 312 B of the 400 B single-write gap.** With typed parameters on both sides, Cohesive allocates about 400 B more than a writer returning only a token. Give C# the same immutable snapshot and the gap is **88–89 B**, about 5%. That difference in work matters more than the parameter change.

[SDK #918](https://github.com/cohesivesystems/cohesive/pull/918) saves roughly 48 B on ordinary writes and 72 B on optimistic updates by avoiding boxed inputs. Hand-written Npgsql can make the same change. Absolute SDK cost fell, while the gap to equally optimized C# returning only a token stayed near 400 B.

**[Insert p99 follow-up](latency/README.md)** measured #918 at −0.10% against the merged SDK and +1.80% against typed C# when interleaving inserts. The 10.3% gap did not recur in a fresh native matrix. The crossover retained the 48 B insert saving.

**[Sibling read follow-up](siblings/README.md)** found no new read regression. Interleaved p99 was 0.44% lower on #918 than on merged. Both revisions trailed C# by about 8% and allocated about 64% less per read.

## Single-row gap by control

Each cell is SDK minus C# allocated bytes per call. Each side reuses one command per SQL template. The SDK always returns a complete immutable result.

| C# binding and result | Insert | Update | Optimistic update |
| --- | ---: | ---: | ---: |
| [Merged SDK vs original reuse control](baseline/write-reuse/summary.json) | 399 | 401 | 400 |
| [Merged SDK vs same result](baseline/write-result/summary.json) | 88 | 88 | 88 |
| [#918 vs original reuse control](candidate/write-reuse/summary.json) | 352 | 353 | 327 |
| [#918 vs same result](candidate/write-result/summary.json) | 39 | 40 | 17 |
| [#918 vs typed C#, token only](candidate/write-typed/summary.json) | 399 | 399 | 400 |
| [#918 vs typed C#, same result](candidate/write-typed-result/summary.json) | 88 | 89 | 88 |

The 17–40 B row gives only the SDK typed inputs. The last row gives them to both writers. For example, in the last two update runs, the SDK allocated 1,814 B, while C# went from 1,414 B for the token to 1,726 B with the result. The earlier [isolated mapper](../execution/candidate/state/summary.json) measured 304 B including a 40 B request and no incremental validation allocation. That leaves 264 B for the owned observation snapshot and its backing values. The measured 312 B includes the outer storage result too. These are overlapping measurements. The request is a candidate for further work within the residual 88–89 B. The rest is a net difference between two execution paths.

## Native comparison

Typed parameters on both sides, C# returning only a token. The [baseline](baseline/write-typed/summary.json) and [candidate](candidate/write-typed/summary.json) each use three trials. Byte differences use separately measured arm medians, rounded after subtraction. Latency percentages are medians of 36 paired SDK/C# ratios.

| Operation | Merged SDK B | #918 B | SDK saving | Typed C# B in candidate run | Merged p99 vs C# | Candidate p99 vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Insert | 1,901 | 1,853 | 48 B | 1,454 | −7.8% | +10.3% |
| Update | 1,860 | 1,814 | 47 B | 1,414 | +0.2% | −1.8% |
| Optimistic update | 1,884 | 1,814 | 71 B | 1,414 | −15.6% | −0.6% |
| Two-row transaction | 4,342 | 4,242 | 100 B | 2,975 | +2.6% | −7.0% |

The [transaction follow-up](../transaction/README.md) compares both returned snapshots and separates caller and SDK costs. In this earlier comparison, the atomic pair uses two rows and returns a list of SDK snapshots. The typed C# transaction returns one token. Neither snapshot control changes this case. The single-write attribution does not apply to it.

**The initial latency results varied.** All nine cases passed the existing regression checks for each control. In the typed token-only comparison, candidate insert p99 was higher than C# in all three trials (+30.3%, +12.6% and +3.5%). With the original reuse control the candidate's paired insert p99 was 3.3% below C#. Across the five candidate controls the C# insert p99 median ranged from 238 to 3,667 µs. These are separate launches under varying load. They support the allocation comparison but do not resolve whether the parameter change affects p99. The [direct interleaved comparison](latency/README.md) tests that question with identical-build controls.

## What each control measures

[SDK #918](https://github.com/cohesivesystems/cohesive/pull/918) binds each slot with `NpgsqlParameter<T>.TypedValue`. The mapping determines the type before the first value, including for SQL null. Nullable slots let the existing cleanup clear each input. Entity and replica writes share the scalar conversions. Checkout, connection reset, transaction scope, optimistic fences, immutable snapshots and command disposal on failure stay in place.

| C# control | [Merged SDK 739e8ed6](https://github.com/cohesivesystems/cohesive/commit/739e8ed6043ff35b9b7f5c317c697323ad7672bf) | [Candidate 4fcd7793](https://github.com/cohesivesystems/cohesive/commit/4fcd779365733cd381c56a7ec71344cd12065d38) |
| --- | --- | --- |
| [Original](../../matrix/Writes.cs), new command per call | [Report](baseline/explicit/summary.json) | [Report](candidate/explicit/summary.json) |
| [Reusable commands](../commands/reuse.patch), token only | [Report](baseline/write-reuse/summary.json) | [Report](candidate/write-reuse/summary.json) |
| Reuse plus [snapshot](result.patch) | [Report](baseline/write-result/summary.json) | [Report](candidate/write-result/summary.json) |
| Reuse plus [typed inputs](typed.patch), token only | [Report](baseline/write-typed/summary.json) | [Report](candidate/write-typed/summary.json) |
| Reuse plus typed inputs and snapshot | [Report](baseline/write-typed-result/summary.json) | [Report](candidate/write-typed-result/summary.json) |

The token-only C# control uses raw Npgsql and returns the new `xmin` string. In the snapshot control, C# still executes its own SQL and also calls the SDK's `CreateSnapshot` with the same stock item and constructs an `EntitySnapshot`. Both paths retain the latest result. After each single-row batch, the driver checks its identity, tenant, units, version, completeness and token against the fixture and checks stored rows independently. The snapshot comparison is a diagnostic using Cohesive's representation. The independent raw C# control remains the token-only writer. The two-row transaction still returns the first token in every C# variant, so it has no matched snapshot comparison.

Ten matrices ran on .NET 10 and PostgreSQL 17.10 in Docker on Linux. Each used one serial client, a pool of one and automatic preparation. Each of three fresh processes and databases per matrix ran six warmups and 12 measured rounds with rotating case order and alternating arm order. That gives **829,440 timed operations** over nine cases, including **368,640 write calls**. Each pair counts as one call. Every run checks stale second-row rollback, distinct tokens, stored rows and read values. Only the matrix DLL changes within each SDK build. The original SDK and provider assemblies stay pinned. This is a single-client result.

## Reproduction

From the eval root with Python 3.13, replay all ten reports and reject swapped controls or reused trials.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_result
```

For fresh collection, use Docker and .NET 10 and set `sdk` to a checkout containing the two SDK revisions. The original run captured the merged build's two typed C# controls last. Every control uses the same explicit build directory for that revision.

```bash
set -eu
profile="$probe/profile_allocations.py"
work=$(mktemp -d)
for build in baseline candidate; do
    if [ "$build" = baseline ]; then
        revision=739e8ed6043ff35b9b7f5c317c697323ad7672bf
    else
        revision=4fcd779365733cd381c56a7ec71344cd12065d38
    fi
    dir="$work/$build"
    mkdir "$dir"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    for study in write-reuse write-result write-typed write-typed-result; do
        python3.13 -B "$profile" "$dir/explicit" --study "$study" \
            --baseline "$dir/explicit/results" --work "$dir/$study"
    done
done
```
