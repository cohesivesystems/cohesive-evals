# Where sibling reads spend time

**The generated SQL accounts for most of the execution gap on this fixture.** In the same process the SDK took 6.54 µs longer than conventional C# in `ExecuteReaderAsync`. Handwritten Npgsql executing the SDK statement reproduced 6.24 µs of that gap. With the same SQL the SDK and handwritten reader differed by only 0.13 µs during execution. Row reading and assembly also cost more on the SDK.

The [unmodified nine-case matrix](baseline/summary.json) on [merged SDK e3de171a](https://github.com/cohesivesystems/cohesive/commit/e3de171a84c0c4aca147c9e04ee8fdcebf326775) measured +14.67% sibling p50 and +13.30% p99 against conventional C#. It allocated 2,798 B per read versus 7,746 B on C#, **63.9% less**. These separate trials followed the [revision comparison](../../writes/result/siblings/README.md) that found a gap on both SDK revisions. All clock and query changes below apply only to disposable profiles.

## Phase measurements

The [stage comparison](profile/summary.json) times the original [two sibling readers](../../matrix/Reads.cs) alongside two diagnostic readers. Every call returns the same parent, eight ordered lines with quantities and three ordered notes from 24 joined rows. Positive times mean the SDK took longer. Each cell is the median of 18 within-block differences in microseconds.

| Stage | Interleaved vs C# | Batched vs C# | Interleaved vs C# with deferred grouping | Near p99 vs C#, interleaved |
| --- | ---: | ---: | ---: | ---: |
| Setup through binding | +0.46 | +0.08 | +0.46 | +0.89 |
| ExecuteReaderAsync | +7.52 | +5.19 | +7.53 | +14.18 |
| Read and decode | +2.83 | +2.50 | +2.54 | +3.19 |
| Assembly after reading | +1.69 | +1.44 | +1.13 | +2.01 |
| Cleanup and completion | +0.36 | +0.21 | +0.38 | +0.82 |
| Whole call | +12.83 | +9.21 | +12.08 | +22.27 |

The first three columns use stage medians and whole-call p50. The last takes the mean of the same whole calls ranked from p98.5 through p99.5 per reader in each block. Median differences need not add. The actual interleaved whole-call p99 gap in this instrumented run was 20.88 µs. Execution was the largest gap both at the median and near p99. It includes driver, network, PostgreSQL and continuation time.

Conventional C# inserts into dictionaries inside its read loop. To separate that work, the [staged reader](phases.patch) saves the decoded fields before grouping and ordering. Its asynchronous getters and tuple buffer also change the work done while reading. Switching just this staged reader from default to sequential access moved interleaved median read time by 0.001 µs. This control does not implement the SDK's bounded decoding.

Inside [SDK assembly](assembly.patch), checking the parent and children, sorting and deduplicating cost 1.83 µs at the median. Constructing the objects took 0.21 µs. The staged C# reader spent 0.54 µs grouping and 0.33 µs ordering and finishing. It relies on a known fixture and does less validation.

## Same SQL and server measurements

The [SQL comparison](query.patch) captures the prepared two-text-parameter lookup after warming only the SDK reader. The raw arm runs that exact statement from handwritten Npgsql, reads all five columns including both presence markers, and restores the bound parent key. The filtered arm also adds an ordinary equality predicate on each child's order key inside its left join, retaining the original ordinal comparisons and the 65-row overflow sentinel. This is a fixture-specific diagnostic.

| Interleaved difference | ExecuteReaderAsync | Whole-call p50 | Whole-call p99 |
| --- | ---: | ---: | ---: |
| SDK vs conventional C# | +6.54 µs | +11.82 µs | +17.54 µs |
| Raw SDK SQL vs conventional C# | +6.24 µs | +6.22 µs | +11.48 µs |
| SDK vs raw SDK SQL | +0.13 µs | +5.56 µs | +8.00 µs |
| Filtered vs raw SDK SQL | −3.56 µs | −3.68 µs | −13.10 µs |

After timing, the client ran 96 `EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) EXECUTE` calls per prepared statement in each process. The PostgreSQL medians for conventional C# were 14, 11 and 12 µs. The SDK statement took 19, 16 and 17 µs. The filtered control took 16, 13 and 13 µs. These measurements include EXPLAIN overhead and cannot be subtracted from client timings. All three statement variants used both columns of the order primary key. The filtered plan rescanned the eight-line table three times, while the unmodified statements materialized the lines once.

## Why a blanket filter is risky

The [scaling control](scale.patch) populated the other 1,023 orders, keeping the measured result fixed. It rotated three index layouts across three fresh databases. The larger tables held 8,192 lines and 3,073 notes, including the existing optional note. Each layout checked 32 calls per reader before measuring server plans. Times below are medians of the three process medians in µs. They exclude client decoding and assembly.

| Child order-key indexes | Conventional C# | SDK SQL | Filtered SDK SQL |
| --- | ---: | ---: | ---: |
| None | 290 | 284 | 805 |
| Column default collation | 28.5 | 285 | 37 |
| Explicit C collation | 292 | 36 | 35 |

With ordinary indexes PostgreSQL used both child indexes for C# but scanned both child tables for the SDK's C-collated joins. The filtered control used both indexes. With C-collated indexes the original SDK statement used both and the conventional statement scanned both tables. Without either child index the filtered plan scanned notes eight times. These plan choices recurred in all three processes. The scaled study measures only server execution.

The next experiment should test child lookups that can use existing indexes while retaining strict text equality and left-join semantics. The unindexed regression rules out shipping this filter unconditionally. Keep the default schema, existing validation, byte limits and allocation savings as controls. No production SDK behavior changed here.

## Evidence and replay

The reference matrix covers 82,944 measured operations. Each of the two instrumented studies covers 442,368 measured calls across three fresh Linux processes. Each uses one client with one pooled connector, normal resets, two warmup blocks, six batched and six interleaved blocks, all 24 reader permutations per block and 128 calls per reader per permutation. Result checks run outside timing. The [raw phase](profile/timing/inputs.json), [SQL](profile/query/inputs.json) and [scaled plan](profile/scale/inputs.json) manifests pin the build inputs and trials. The uninstrumented reference and diagnostic profiles use PostgreSQL 17.10. They do not measure concurrent throughput.

From the eval root with Python 3.13, replay every schedule, timing sum and plan.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
profile="$probe/profile_allocations.py"
root="$probe/siblings/cost"
python3.13 -B "$profile" "$root/profile" --study sibling-cost --baseline "$root/baseline"
python3.13 -B "$probe/order/test_prepared.py" -k sibling_cost
```

For a fresh run, set `sdk` to a checkout containing the merged commit. Docker and .NET 10 are required.

```sh
work=$(mktemp -d)
python3.13 -B "$profile" "$sdk" --study matrix --revision e3de171a84c0c4aca147c9e04ee8fdcebf326775 --work "$work/base"
python3.13 -B "$profile" "$sdk" --study sibling-cost --baseline "$work/base/results" --work "$work/diagnostics"
```
