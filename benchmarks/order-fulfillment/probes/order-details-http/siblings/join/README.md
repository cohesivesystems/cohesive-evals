# Sibling lookups with declared reference indexes

**Ordinary child indexes cut interleaved p50 by 78.6% and p99 by 68.6%** when the compiler matched their collation. The indexed SDK still took 14.0% longer than conventional C# at p50. It allocated 2,847 bytes per read against 7,759 for C#, a 63.3% saving. These are direct Linux reads with a single client.

The [execution profile](../cost/README.md) identified the generated SQL as the largest contributor to the small-fixture gap and found a much larger scaling problem. [SDK #940](https://github.com/cohesivesystems/cohesive/pull/940) addresses the scaling problem. It does not accelerate the original unindexed query.

## What triggers the change

Both [baseline e3de171a](https://github.com/cohesivesystems/cohesive/commit/e3de171a84c0c4aca147c9e04ee8fdcebf326775) and [candidate 8bfbda0e](https://github.com/cohesivesystems/cohesive/commit/8bfbda0e825775035a280979341868bd09f43f1f) validate the same schema and pre-existing indexes in the ordinary-index runs.

```csharp
b.Schema(configure: schema => schema.Index(lines, x => x.OrderId, "line_ref")
    .Index(notes, x => x.OrderId, "note_ref"));
```

For these inverse traversals the candidate compares both text operands with `COLLATE "default"` instead of `COLLATE "C"`. PostgreSQL's deterministic default breaks ties by bytes. The parent predicates, left joins, presence markers, 65-row overflow sentinel and 65,536-byte budget remain in place. There is no automatic catalog discovery during reads. Without an index declaration, an ordinary physical index alone will still be missed. For C-collated columns, declare the column collation too.

## Populated tables

The [fixture](layouts.patch) populates 1,024 local orders with 8,192 lines and 3,073 notes. The measured order always returns eight lines and three notes from 24 joined rows. The heap and C-expression-index controls use the original registration without schema declarations. Both SDKs emitted identical SQL in those controls. Compare revisions within a layout, since schema admission also changes the root filter and projection.

| Child indexes | PostgreSQL µs, old → new / C# | Interleaved p50 µs, old → new / C# | Paired p50 vs old | Paired p99 vs old |
| --- | ---: | ---: | ---: | ---: |
| Ordinary, declared | 426 → 35 / 32.5 | 482.1 → 102.5 / 86.2 | −78.6% | −68.6% |
| None | 279 → 278 / 281 | 369.0 → 367.9 / 366.0 | 0.0% | −2.6% |
| C expressions | 28 → 31 / 285 | 103.1 → 105.3 / 366.5 | +0.8% | +5.8% |

In all three ordinary-index runs the previous SDK scanned both child tables. The candidate and C# used both indexes. The candidate won all 18 interleaved p50 blocks and all 18 p99 blocks. Batched p50 and p99 fell 79.9% and 70.5%. The heap plans scanned each child once. Both SDKs used both C indexes. In that last control the interleaved p99 moved +5.8% against the primary and −0.9% against an identical baseline copy. These short blocks give noisy tails.

The [layout archive](layouts/summary.json) covers 82,944 checked calls across nine fresh processes and databases, excluding warmups and plan inspection. Each layout rotates through the three launch positions. Each process runs two warmup blocks then 12 measured blocks of all 24 permutations of baseline, an isolated baseline clone, candidate and C#. Each reader makes eight calls per permutation. Schedules alternate batched and interleaved calls. Absolute client times are medians of 18 block statistics per schedule, with nearest-rank p99 over 192 calls per arm per block. Percentages use median within-block ratios. Allocation counters cover only the single-reader batches.

Warming one reader at a time identifies the prepared SQL by the increase in generic plan executions on a shared connector. Server entries are medians of three process medians, each from 96 post-timing `EXPLAIN (ANALYZE, TIMING OFF, FORMAT JSON) EXECUTE` samples per arm. These include EXPLAIN overhead. The archive retains the first plan per arm in each process.

## Original small fixture

The unmodified [baseline](baseline/explicit/summary.json) and [candidate](candidate/explicit/summary.json) matrices each cover 82,944 operations across nine cases in three independent processes. In the candidate matrix sibling p50 was 11.2% above C#, p99 was 6.6% above and allocations were 63.9% lower (2,797 vs 7,743 bytes). The independent baseline gaps were 12.9% and 11.7%. Machine load varied between runs.

The [small-fixture crossover](paired/summary.json) ran 1,769,472 checked calls in six reversed pairs of processes. Each process prepared the two SDKs and a duplicate of one, alternating which SDK was duplicated, plus conventional C#. Both SDKs allocated 2,795 bytes per read versus 7,752 for C#. Interleaved p50 was −0.02% versus the previous SDK and +16.9% versus C#. Batched p50 moved −0.14%. Interleaved process p99 moved −0.14% and batched p99 moved +2.46% with a 6.69% same-build spread. There is no clear small-fixture latency improvement or regression.

As a separate correctness check, the captured ordinary-index statements for both SDK revisions returned identical results for mixed case and composed versus decomposed text, empty and one-sided collections, a missing parent and a 70-child order truncated at the 65th row. The check used a C-collated parent key and ordinary child keys.

### Rejected experiment

An [exploratory materialized join](rejected/prototype.patch) kept the ordinal check and added native filters to expose ordinary indexes without a schema declaration. It changed row order and reduced adjacent text reuse. The [same crossover](rejected/paired/summary.json) measured 2,956 vs 2,796 bytes, +5.7% batched p50 and +6.5% interleaved p50. This patch is archived for reproduction only. Its local commit `82c274b8` was never shipped. Apply it to the baseline to reconstruct its source.

## Replay and collection

From the eval checkout, use Python 3.13 for the offline checks.

```sh
probe=cross-layer/order-fulfillment/probes/order-details-http
root="$probe/siblings/join"
profile="$probe/profile_allocations.py"
export PYTHONPATH="$PWD"
python3.13 -B "$profile" "$root/candidate/explicit" --study matrix --baseline "$root/baseline/explicit"
python3.13 -B "$profile" "$root/layouts" --study sibling-indexes --baseline "$root"
for archive in "$root" "$root/rejected"; do
    python3.13 -B "$profile" "$archive/paired" --study sibling-join-tail --baseline "$archive"
done
```

For native collection set `sdk` to a checkout containing both commits and use the [matrix prerequisites](../../matrix/README.md). Use the fresh manifests together with their original build directories.

```sh
work=$(mktemp -d)
mkdir -p "$work/archive/baseline" "$work/archive/candidate" "$work/baseline" "$work/candidate"
for revision in baseline candidate; do
    pin=e3de171a84c0c4aca147c9e04ee8fdcebf326775
    if [ "$revision" = candidate ]; then pin=8bfbda0e825775035a280979341868bd09f43f1f; fi
    dir="$work/$revision/explicit"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$pin" --work "$dir"
    cp -R "$dir/results" "$work/archive/$revision/explicit"
done
python3.13 -B "$profile" "$work" --study sibling-indexes --baseline "$work/archive" --work "$work/layouts"
python3.13 -B "$profile" "$work" --study sibling-join-tail --baseline "$work/archive" --work "$work/paired"
```
