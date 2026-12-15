# Typed nested reads with direct text and Boolean decoding

**The eight-line basket allocates about 26% less than hand-written C# and 15% less than the preceding SDK.** The allocation savings held in every alternating pair. Same-process p99 was 0.30% higher in batches and 1.48% higher when interleaved. A small tail cost remains possible.

## Why there are two builds

The [first typed reader](../boxing/README.md) removed per-field integer and Boolean boxes. It also sent every non-null field through the page decoder's PostgreSQL type check. Text and presence flags could never take its integer fast path. That build's interleaved p99 rose in all six same-process trials.

[SDK 45289e9d](https://github.com/cohesivesystems/cohesive/commit/45289e9d6e4d52d9f7ad0e66e505a7cffafff341) limits those checks to integers. Other non-null fields go straight to the existing asynchronous provider reader. The result stays in a typed cell through admission, duplicate detection, ordering and construction. Boolean fields reuse the two existing boxed constants. Integers are boxed only when canonical fallback needs an owned snapshot of the original rows. Injected executors and streaming readers can still supply object rows. The larger cells and row views count twice against the existing workspace retention limit.

The [first](../boxing/README.md) and final studies independently use SDK [771ec2ad](../integer/README.md) as the control. The measurements compare each version with that baseline. They cannot isolate the effect of the last edit alone.

## Allocation evidence

| Per marked basket | [Previous SDK](../integer/after/sdk.json) | [Final SDK](after/sdk.json) | [Final C#](after/csharp.json) |
| --- | ---: | ---: | ---: |
| Process bytes | 2,902 | 2,287 | 3,589 |
| Sampled `System.Boolean` bytes | 228 | No samples | No samples |
| Sampled `System.Int32` bytes | 195 | No samples | No samples |
| Sample weight / process bytes | 100.22% | 100.42% | 100.23% |

The [final capture](after/summary.json) also had no `Task<int>` samples. The [allocation probe](../allocation/profile.patch) warmed 2,048 reads per reader process and marked 16,384 calls per reader, checking every result outside the marked window. EventPipe samples about every 100 KiB of allocation traffic. Missing samples alone cannot prove zero allocations. The uninstrumented runs below provide the primary estimate of savings.

## Native results

| Eight-line basket | SDK bytes | C# bytes | Allocation gap | p50 gap | p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Opening control, 771ec2ad](repeat/summary.json) | 2,513 | 2,879 | −12.62% | +13.46% | +14.42% |
| [Explicit, 45289e9d](explicit/summary.json) | 2,106 | 2,851 | −26.15% | +9.45% | +10.70% |
| [Concise, 45289e9d](concise/summary.json) | 2,110 | 2,855 | −26.12% | +11.66% | +18.42% |
| [Closing control, 771ec2ad](closing/summary.json) | 2,515 | 2,888 | −12.93% | +14.67% | +17.52% |

Both new readers allocated less than C# in all 36 paired rounds each. Concise saved 403 bytes per basket against the opening control and 405 against the closing control. The sibling and nested cases, which repeat line values across the join with notes, fell from 5,875 to 4,212 bytes and from 12,899 to 11,235. Optional, with no matching lines, moved from 1,443 to 1,419 bytes.

Ratios are paired within rounds before aggregation. The absolute column medians are computed separately. All nine concise cases passed the existing regression checks against both controls. The explicit build passed against its predecessor. The new concise p99 gap exceeded both controls in this matrix. Its 128-call batches estimate p99 from the second-slowest observation.

| Concise p50 vs C# | [Previous gap](../integer/shared/summary.json) | [Final gap](shared/summary.json) | Previous difference | Final difference |
| --- | ---: | ---: | ---: | ---: |
| Batched | +5.17% | +5.81% | 4.57 µs | 4.16 µs |
| Interleaved | +6.17% | +6.94% | 5.61 µs | 5.11 µs |

The differences are medians of within-block p50 differences. The percentage gaps grew slightly as the absolute differences fell. Concise p50 differed from the mean of two independent explicit readers by −0.79% batched and −0.10% interleaved.

## Same-process p99

| [Paired p99](tail/adapters/summary.json) | Batched | Interleaved |
| --- | ---: | ---: |
| Final vs mean of old readers | +0.30% | +1.48% |
| Median paired difference | +0.29 µs | +1.24 µs |
| Blocks with lower new p99 | 16/36 | 13/36 |
| Identical copy vs original | −0.23% | −0.67% |
| Mean of old readers vs C# | +7.15% | +7.81% |
| Final vs C# | +6.73% | +8.95% |

The batched difference was close to the difference between identical readers. Interleaved p99 was higher in four of six processes, with process effects ranging from −2.13% to +6.82%. The [first typed reader](../boxing/tail/adapters/summary.json) had measured +4.11% batched and +1.73% interleaved against the same prior revision. The final comparison leaves a possible small interleaved penalty. It does not establish a latency improvement.

## Alternating processes

| [Paired result](tail/summary.json) | Old vs C# | Final vs C# | Matched change | Pairs favoring final |
| --- | ---: | ---: | ---: | ---: |
| Matrix p50 | +15.69% | +13.02% | −2.31% | 6/6 |
| Matrix p99 | +7.80% | +12.39% | +2.74% | 2/6 |
| Matrix bytes | −12.87% | −25.98% | −15.00% | 6/6 |
| Batched p99, concise | +7.14% | +3.79% | −3.13% | 4/6 |
| Interleaved p99, concise | +6.74% | +5.34% | −1.45% | 4/6 |

In the six matrix pairs, median process allocations fell from 2,519 to 2,140 bytes per basket, with C# at 2,892 and 2,893. The raw paired SDK saving was 15.04%. The normalized savings ranged from 14.93% to 15.19%. Matrix p99 changes ranged from −4.67% to +11.66%. The larger basket-only measurements favored the final reader in four of six pairs on each schedule. Since the measurements disagree on latency, the supported claim is the reduction in allocation.

## Measurement and controls

The [explicit](explicit/definitions.json) and [concise](concise/definitions.json) definitions match their predecessors byte for byte, including SQL, query fingerprints and PostgreSQL artifact fingerprints. The [opening](repeat/inputs.json) and [closing](closing/inputs.json) controls verified all managed DLL hashes against the [previous concise binary](../integer/concise/inputs.json). Each matrix uses three trials, 12 rounds per trial and 128 calls per reader per round over nine cases. The separate [six-process p50 comparison](shared/summary.json) checks all reader preparation orders.

We repeated both [matched p99 controls](../tail/README.md) with the new pair. In [alternating processes](tail/inputs.json), the same trial index is used twice in succession, and which SDK runs first alternates between pairs. Within each process we take the median of the SDK/C# ratios for matched rounds or blocks. We then divide the new process ratio by the old one in each pair and take the median across six pairs. The raw SDK change uses each process's own median without C# normalization.

In the [same-process comparison](tail/adapters/inputs.json), the two adapters and a second independent preparation of the older one share Npgsql, a single-connector pool, prepared plans and a database. The unchanged [C# probe](../adapters.patch) records historical arm names. In these six raw files, `rows` and `clone` load [771ec2ad](../integer/shared/inputs.json), and `integer` loads [45289e9d](shared/inputs.json). Replay verifies the actual loaded DLL hashes. Each p99 is the 3,042nd of 3,072 ordered observations per reader in a balanced block. We compare the new reader to the mean of the two old p99s in each block and report the median of 36 block ratios per schedule. Blocks within a process are correlated.

The four matrices and p50 comparison cover 1,216,512 timed operations. The 24 alternating processes and six direct adapter comparisons add 2,985,984, for **4,202,496 timed operations** plus 32,768 marked reads. These are serial native calls on Linux in Docker on macOS, .NET 10.0.13 and PostgreSQL 17.10. They do not measure concurrent HTTP traffic.

## Replay

From the eval checkout with Python 3.13, replay the original and new runs and compare with the archived summaries.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
profile="$probe/profile_allocations.py"
root="$probe/authoring/basket"
current="$root/typed"
python3.13 -B "$probe/order/test_prepared.py" -k basket
python3.13 -B "$profile" "$current/after" --study basket-allocations --baseline "$current/explicit"
python3.13 -B "$profile" "$current/tail/adapters" --study typed-adapters --baseline "$root"
python3.13 -B "$profile" "$current/tail" --study typed-tail --baseline "$root"
```

## Collect

Use Docker and .NET 10. Set `sdk` to a Cohesive checkout containing the SDK commit and `previous` to the original [integer decoder work directory](../integer/README.md#collect). Rebuilt binaries can have different hashes. Use the corresponding local manifests and definition dumps. Run the commands sequentially in the same shell as above.

```sh
rev=45289e9d6e4d52d9f7ad0e66e505a7cffafff341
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
mkdir -p "$paired/clients" "$paired/baseline/integer" "$paired/baseline/typed"
ln -s "$previous" "$paired/clients/integer"
ln -s "$work" "$paired/clients/typed"
for revision in integer typed; do
    for arm in concise shared; do
        ln -s "$paired/clients/$revision/$arm/results" "$paired/baseline/$revision/$arm"
    done
done
python3.13 -B "$profile" "$paired/clients" --study typed-adapters --baseline "$paired/baseline" --work "$paired/adapters"
python3.13 -B "$profile" "$paired/clients" --study typed-tail --baseline "$paired/baseline" --work "$paired/tail"
```
