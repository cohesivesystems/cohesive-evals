# Two-row PostgreSQL transaction costs

**The result contract accounts for just over half of the original gap.** The [earlier comparison](../result/README.md) returned two immutable snapshots on Cohesive and a single token on typed C#. This study retains both ordered snapshots on both writers. After the SDK change, unconditional writes using the simpler batch overload allocate about 10% more than the optimized equivalent C# writer.

[Previous SDK 8bfbda0e](https://github.com/cohesivesystems/cohesive/commit/8bfbda0e825775035a280979341868bd09f43f1f) · [Candidate 98559072](https://github.com/cohesivesystems/cohesive/commit/9855907263641056c3a1bfd243b269af7ee98384)

## Native results

| Writer control | Previous SDK / C# B | Candidate SDK / C# B | Paired bytes vs C#, before → after | Candidate p50 / p99 vs C# |
| --- | ---: | ---: | ---: | ---: |
| Original matrix | [4,275 / 5,730](baseline/explicit/summary.json) | [4,141 / 5,701](candidate/explicit/summary.json) | −25.4% → −27.4% | +3.0% / +2.9% |
| Typed C#, token only | [4,259 / 2,996](baseline/write-typed-result/summary.json) | [4,161 / 3,005](candidate/write-typed-result/summary.json) | +42.4% → +38.6% | +2.3% / +0.6% |
| Matched snapshots | [4,260 / 3,654](baseline/write-pair/summary.json) | [4,163 / 3,664](candidate/write-pair/summary.json) | +16.6% → +13.6% | 0.0% / +1.3% |
| Matched repeat | [4,252 / 3,648](baseline/repeat/summary.json) | [4,148 / 3,649](candidate/repeat/summary.json) | +16.6% → +13.7% | +0.4% / +0.8% |
| Unfenced, matched snapshots | [4,120 / 3,650](baseline/write-pair-unfenced/summary.json) | [4,037 / 3,679](candidate/write-pair-unfenced/summary.json) | +12.8% → +9.8% | +1.7% / +9.5% |
| Unfenced repeat | [4,137 / 3,675](baseline/unfenced-repeat/summary.json) | [4,036 / 3,674](candidate/unfenced-repeat/summary.json) | +12.7% → +9.9% | +1.5% / +5.8% |

Each cell in the byte columns shows the median SDK and C# bytes per transaction across 36 batches. Percentages are medians of paired SDK/C# ratios. Each [matrix](../../matrix/README.md) runs nine operations with three fresh Linux processes and databases, 12 measured rounds, two writers and 128 calls per batch. The twelve matrices cover 995,328 measured operations including 110,592 two-row transactions. Within a revision every control shares the same SDK and provider binaries. Each repeat reuses its original executable.

On the previous SDK the gap fell from 1,263 to 605 B when the C# writer retained both snapshots. This difference includes the construction and retention of the result array. On the candidate the matched gap was 499 B in both runs. Changing only the call site for unconditional writes brought the gap to 358 B and 362 B. Command reuse and typed parameters are part of all three optimized C# controls.

**Latency remains less certain than allocation.** The original matched baseline p99 gap fell from +26.1% to +3.5% in the same-binary repeat. The candidate measured +1.3% and +0.8%. With the unfenced overload the previous SDK measured +3.8% and −0.7%, while the candidate measured +9.5% and +5.8%. The last repeat ran the candidate first. These are separate launches with a 128-call p99 determined by the second-slowest call. The unfenced gap deserves attention for latency-sensitive users. These runs cannot separate a revision effect from variation across processes.

## Matching the work

Both implementations open a pooled connection, begin one transaction, write two rows, read both `xmin` values, commit once and release their resources. The [matched control](../result/pair.patch) preallocates storage for the returned lists outside the timed loop. The timed C# path constructs both snapshots with the same entity definition and a new two-element array. Both writers publish the pair after successful commit. The harness verifies every snapshot outside the timed loop against independent expected IDs, signed quantities, partition, version and each call's concurrency token. It checks the final database rows, distinct tokens and rollback after a stale second write.

The [unfenced variant](../result/unfenced.patch) uses the existing overload below when neither row has a concurrency condition. It retains the full request form for the stale-write rollback check.

```csharp
var snapshots = await repository.UpsertBatch(
    context, new[] { first, second }, EntityBatchAtomicity.AllOrNothing);
```

Use the request overload when a row requires a fence. The simpler form changes the cost of packaging the caller's inputs. Both forms retain the same atomicity and ordered results.

## Where the bytes go

The [synchronous mapping probe](map.patch) measures 16,384 warmed invocations per operation with a completed repository task and no database. Its sink checks the mapped order and the second row's token. Values are rounded bytes per pair from the [baseline](baseline/write-pair-map/summary.json) and [candidate](candidate/write-pair-map/summary.json).

| Measurement | Before | After |
| --- | ---: | ---: |
| Construct caller's typed request | 176 | 176 |
| Construct two snapshots | 528 | 528 |
| Package canonical requests around existing snapshots | 152 | 152 |
| Map an existing typed request, including snapshots and canonical requests | 784 | 680 |
| Enumerate the canonical array through the list interface in isolation | 32 | 32 |

The 104 B difference between full mapping and constructing the snapshots and canonical requests disappeared when the two input adapters stopped capturing the repository and selectors. The PostgreSQL validation loop now uses indexed access, as the execution loop already did. The 32 B enumeration control measures an isolated operation. It does not establish an additional 32 B native saving. The measurements overlap and should not be added. Caller-side requests, the public async result adapter and the canonical batch contract still distinguish Cohesive from the hand-written transaction.

## Regression checks

The SDK's [allocation tests](https://github.com/cohesivesystems/cohesive/blob/9855907263641056c3a1bfd243b269af7ee98384/src/Cohesive.Tests/Storage/EntityIdentitySelectorTests.cs) run in normal .NET CI. They compare both warmed batch overloads with direct construction in the same runtime, allowing 16 B per call for measurement noise over 4,096 calls. The eval workflow replays the archived measurements and existing [matrix budgets](../../matrix/README.md). It cannot detect changes to an SDK that has no new measurements.

## Reproduce

Run from the eval checkout with Python 3.13. Offline replay verifies the binaries, source patches, unique trials and all saved summaries.

```sh
export PYTHONPATH="$PWD"
probe=cross-layer/order-fulfillment/probes/order-details-http
python3.13 -B "$probe/order/test_prepared.py" -k transaction_allocations -k transaction_mapping
```

For fresh runs use the matrix prerequisites and set `sdk` to a checkout containing both revisions.

```sh
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
for arm in baseline candidate; do
    revision=8bfbda0e825775035a280979341868bd09f43f1f
    if [ "$arm" = candidate ]; then revision=9855907263641056c3a1bfd243b269af7ee98384; fi
    dir="$work/$arm"
    mkdir "$dir"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    for study in write-typed-result write-pair-map write-pair write-pair-unfenced; do
        python3.13 -B "$profile" "$dir/explicit" --study "$study" \
            --baseline "$dir/explicit/results" --work "$dir/$study"
    done
    python3.13 -B "$profile" "$dir/write-pair" --study matrix-repeat \
        --baseline "$dir/write-pair/results" --work "$dir/repeat"
done
for arm in candidate baseline; do
    dir="$work/$arm"
    python3.13 -B "$profile" "$dir/write-pair-unfenced" --study matrix-repeat \
        --baseline "$dir/write-pair-unfenced/results" --work "$dir/unfenced-repeat"
done
```
