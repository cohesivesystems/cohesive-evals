# First typed nested reader

**The first version saved 15.9% in allocations per basket across six alternating process pairs, with a p99 cost in the same-process comparison.** This is the initial result on `e2cda8e7`. See the [follow-up](../typed/README.md) for the revised non-integer path.

## What changed

The [previous trace](../integer/after/sdk.json) attributed about 228 sampled bytes per basket to boxed booleans and 195 to boxed integers. The [query](../../../matrix/Reads.cs) returns eight lines. Even after removing the per-field integer tasks, the buffered reader converted every quantity back to an object before it could validate and sort the lines. The presence flags also created boxed booleans.

[SDK e2cda8e7](https://github.com/cohesivesystems/cohesive/commit/e2cda8e7238d666d3621a7c7b152135cdfb9bef1) keeps the signed integer and its original width in the same cell type used by page projections. Direct and nested projections share scalar admission checks and compiled member access. Presence checks reuse the provider's existing true and false objects. Duplicate checks compare both the type and the value. Constructors still run after the whole result passes admission.

The nested reader snapshots an owned set of object rows in provider order only on canonical fallback. Integer boxing remains possible there. Typed storage needs more space per cell, so the retention limit counts both slots of each cell and row view. Large or overlapping calls can allocate new scratch. Streaming and injected readers still accept object rows. No SQL, schema, pool reset, auto-prepare or byte-limit settings changed.

[Tests](https://github.com/cohesivesystems/cohesive/blob/e2cda8e7238d666d3621a7c7b152135cdfb9bef1/src/Cohesive.Tests/Postgres/PostgresNestedProjectionTests.cs) cover integer widths, signed extremes, absent and null fields, conflicting duplicates, scratch cleanup and fallback order. A live PostgreSQL test checks two rows with conversions and Boolean fields at the exact 38-byte limit and one byte short.

## Allocation profile

| Per marked basket | [SDK before](../integer/after/sdk.json) | [SDK after](after/sdk.json) | [C# before](../integer/after/csharp.json) | [C# after](after/csharp.json) |
| --- | ---: | ---: | ---: | ---: |
| Process bytes | 2,902 | 2,161 | 3,355 | 3,221 |
| Sampled `System.Boolean` bytes | 228 | No samples | No samples | No samples |
| Sampled `System.Int32` bytes | 195 | No samples | No samples | No samples |
| Sample weight / process bytes | 100.22% | 100.51% | 100.43% | 100.37% |

The [new trace](after/summary.json) also has no `Task<int>` samples. The [probe](../allocation/profile.patch) warms 2,048 calls in each reader process, marks 16,384 calls and checks every result outside the marked window. EventPipe samples roughly every 100 KiB of allocation traffic. Missing samples alone cannot establish zero allocations. The uninstrumented comparisons below give the primary estimate of savings.

The C# process counter moved by 134 bytes per call across captures. The new SDK profile still contains DTO allocations and asynchronous completion overhead, including `ValueTaskSourceAsTask<Basket>`.

## Native results

| Eight-line basket | SDK bytes | C# bytes | Allocation gap | p50 gap | p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Opening control, 771ec2ad](repeat/summary.json) | 2,491 | 2,851 | −12.66% | +16.01% | +8.45% |
| [Explicit, e2cda8e7](explicit/summary.json) | 2,101 | 2,843 | −26.12% | +4.79% | +10.29% |
| [Concise, e2cda8e7](concise/summary.json) | 2,104 | 2,846 | −26.07% | +5.34% | −1.65% |
| [Closing control, 771ec2ad](closing/summary.json) | 2,487 | 2,850 | −12.60% | +7.48% | +5.37% |

Each new reader allocated fewer bytes than C# in all 36 rounds. Concise saved 387 bytes per read against the opening control and 383 against the closing control. Siblings fell from 5,875 to 4,213 bytes and nested from 12,898 to 11,234 against the opening control. Both queries repeat line values across the join with notes. Optional, which has no matching lines, moved from 1,441 to 1,416 bytes.

Gaps are medians of paired ratios within rounds. The absolute medians in the first two columns are computed separately. All nine concise cases passed the existing regression checks against both controls, and the explicit run passed against its predecessor. The wide range of matrix p99 ratios makes the matched controls important.

| Concise p50 vs C# | [Previous gap](../integer/shared/summary.json) | [New gap](shared/summary.json) | Previous difference | New difference |
| --- | ---: | ---: | ---: | ---: |
| Batched | +5.17% | +5.70% | 4.57 µs | 5.97 µs |
| Interleaved | +6.17% | +6.14% | 5.61 µs | 5.88 µs |

The p50 differences are medians of within-block differences. Concise p50 differed from the mean of two independent explicit readers by +0.08% batched and +0.13% interleaved.

## Same-process p99

| [Paired p99](tail/adapters/summary.json) | Batched | Interleaved |
| --- | ---: | ---: |
| Typed cells vs mean of old readers | +4.11% | +1.73% |
| Median paired difference | +7.56 µs | +3.90 µs |
| Blocks with lower new p99 | 14/36 | 13/36 |
| Identical copy vs original | −1.10% | +0.69% |
| Mean of old readers vs C# | +4.71% | +5.78% |
| Typed cells vs C# | +11.95% | +7.74% |

Interleaved p99 rose in all six processes, by 0.31% to 5.07%. The batched effect varied from −7.23% to +9.07%. The upward interleaved result warranted checking the decoder's extra work. This version sends every non-null field through the array reader's PostgreSQL type check, even though only integers use its wire decoder. Text and presence flags then return to the regular provider path.

## Alternating processes

| [Paired result](tail/summary.json) | Old vs C# | New vs C# | Matched change | Pairs favoring new |
| --- | ---: | ---: | ---: | ---: |
| Matrix p50 | +13.88% | +16.89% | +1.85% | 3/6 |
| Matrix p99 | +13.74% | +19.38% | +5.33% | 2/6 |
| Matrix bytes | −12.74% | −26.13% | −15.41% | 6/6 |
| Batched p99, concise | +4.59% | +5.17% | +2.44% | 3/6 |
| Interleaved p99, concise | +5.49% | +4.82% | −1.29% | 4/6 |

The matrix and larger basket-only runs differ in magnitude and direction. Absolute process timings varied substantially. The consistent increase in the direct interleaved comparison was the clearest signal to investigate.

## Measurement and controls

The [explicit](explicit/definitions.json) and [concise](concise/definitions.json) definitions match their predecessors byte for byte, including SQL, query fingerprints and PostgreSQL artifact fingerprints. The [opening](repeat/inputs.json) and [closing](closing/inputs.json) controls verified all managed DLL hashes against the [previous concise binary](../integer/concise/inputs.json). Each matrix uses three trials, 12 rounds per trial and 128 calls per reader per round over nine cases. The separate [six-process p50 comparison](shared/summary.json) checks all reader preparation orders.

We repeated both [matched p99 controls](../tail/README.md) with the new pair. In [alternating processes](tail/inputs.json), the same trial index is used twice in succession, and which SDK runs first alternates between pairs. Within each process we take the median of the SDK/C# ratios for matched rounds or blocks. We then divide the new process ratio by the old one in each pair and take the median across six pairs. The raw SDK change uses each process's own median without C# normalization.

In the [same-process comparison](tail/adapters/inputs.json), the two adapters and a second independent preparation of the older one share Npgsql, a single-connector pool, prepared plans and a database. The unchanged [C# probe](../adapters.patch) records historical arm names. In these six raw files, `rows` and `clone` load [771ec2ad](../integer/shared/inputs.json), and `integer` loads [e2cda8e7](shared/inputs.json). Replay verifies the actual loaded DLL hashes. Each p99 is the 3,042nd of 3,072 ordered observations per reader in a balanced block. We compare the new reader to the mean of the two old p99s in each block and report the median of 36 block ratios per schedule. Blocks within a process are correlated.

The four matrices and p50 comparison cover 1,216,512 timed operations. The 24 alternating processes and six direct adapter comparisons add 2,985,984, for **4,202,496 timed operations** plus 32,768 marked reads. These are serial native calls on Linux in Docker on macOS, .NET 10.0.13 and PostgreSQL 17.10. They do not measure concurrent HTTP traffic.

## Replay

From the eval checkout with Python 3.13, replay the original and new runs and compare with the archived summaries.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
profile="$probe/profile_allocations.py"
root="$probe/authoring/basket"
current="$root/boxing"
python3.13 -B "$probe/order/test_prepared.py" -k basket
python3.13 -B "$profile" "$current/after" --study basket-allocations --baseline "$current/explicit"
python3.13 -B "$profile" "$current/tail/adapters" --study boxing-adapters --baseline "$root"
python3.13 -B "$profile" "$current/tail" --study boxing-tail --baseline "$root"
```

## Collect

Use Docker and .NET 10. Set `sdk` to a Cohesive checkout containing the SDK commit and `previous` to the original [integer decoder work directory](../integer/README.md#collect). Rebuilt binaries can have different hashes. Use the corresponding local manifests and definition dumps. Run the commands sequentially in the same shell as above.

```sh
rev=e2cda8e7238d666d3621a7c7b152135cdfb9bef1
work=$(mktemp -d)
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/repeat"
python3.13 -B "$profile" "$sdk" --study matrix --revision "$rev" --baseline "$previous/explicit/results" --work "$work/explicit"
baseline="$work/explicit/results"
python3.13 -B "$profile" "$sdk" --study authoring --baseline "$baseline" --work "$work/concise"
for arm in explicit concise; do
    (
        cd "$work/$arm"
        mkdir inspect
        cp matrix/*.cs matrix/matrix.csproj inspect/
        cd inspect
        git apply "$probe/authoring/inspect.patch"
        dotnet build -c Release
        dotnet bin/Release/net10.0/matrix.dll > ../results/definitions.json
        cmp "../results/definitions.json" "$previous/$arm/results/definitions.json"
    )
done
python3.13 -B "$profile" "$sdk" --study basket-allocations --baseline "$baseline" --work "$work/after"
python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$baseline" --work "$work/shared"
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/closing"
paired=$(mktemp -d)
mkdir -p "$paired/clients" "$paired/baseline/integer" "$paired/baseline/boxing"
ln -s "$previous" "$paired/clients/integer"
ln -s "$work" "$paired/clients/boxing"
for revision in integer boxing; do
    for arm in concise shared; do
        ln -s "$paired/clients/$revision/$arm/results" "$paired/baseline/$revision/$arm"
    done
done
python3.13 -B "$profile" "$paired/clients" --study boxing-adapters --baseline "$paired/baseline" --work "$paired/adapters"
python3.13 -B "$profile" "$paired/clients" --study boxing-tail --baseline "$paired/baseline" --work "$paired/tail"
```
