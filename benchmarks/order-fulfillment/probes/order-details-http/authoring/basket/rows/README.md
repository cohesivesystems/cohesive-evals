# Reusing buffered rows for nested PostgreSQL reads

**The eight-line basket now allocates 2.1% more than hand-written C# in the concise matrix.** Reusing the temporary rows reduced the SDK median from 3,822 to 2,952 bytes per basket (−22.8%) against the opening control. C# moved from 2,856 to 2,889. The change removed about 93% of the previous excess. The explicit run confirmed a 2.2% allocation gap.

## What changed

The [previous SDK trace](../allocation/after/sdk.json) attributed about 559 sampled bytes per basket to temporary `object[]` rows at `ReadRawRowAsync`. That was the largest type difference from [hand-written C#](../allocation/after/csharp.json). The buffered reader also built a complete immutable result and allocated separate arrays to order and assemble the children.

[SDK c053f6c3](https://github.com/cohesivesystems/cohesive/commit/c053f6c36573b2368e15482fe57618f27d9ff99e) decodes directly into a workspace owned by one buffered projection invocation. The same sequential decoder and provider loop enforce the byte budget, field count and row bound. The sort order stays separate from provider order. Constructors run after admission, and each call produces owned objects and collections. On rejection, the original rows transfer to the fallback assembler without being cleared or sorted in place. The existing array, streaming and injected-executor paths keep their own decoding policies.

Each prepared nested projection retains at most one cleared workspace with a limit of 1,024 slots, including row storage and sort references. This trades a small amount of retained memory for fewer allocations on subsequent reads. Overlapping reads get independent storage. Workspaces above the cap are discarded. Cold and concurrent reads can still allocate rows. The tests cover partially filled rows, cancellation, cleanup, overlap, oversized results, stable DTOs, and a late conflict after duplicate rows. The fixture exercises a single serial caller.

## Allocation evidence

| Per marked read | [SDK before](../allocation/after/sdk.json) | [SDK after](after/sdk.json) | [C# before](../allocation/after/csharp.json) | [C# after](after/csharp.json) |
| --- | ---: | ---: | ---: | ---: |
| Process bytes | 4,530 | 3,298 | 3,612 | 3,480 |
| Sampled raw object array bytes | 559 | No samples | No samples | No samples |
| Sample weight / process bytes | 100.22% | 100.22% | 100.14% | 100.39% |

The [new profile](after/summary.json) contains no sampled raw row arrays, down from the [previous profile](../allocation/after/summary.json). The largest remaining sampled difference is now `Task<int>` during integer decoding at about 475 bytes per read. This is a diagnostic estimate. The two C# counters themselves differed by 132 bytes across the marked runs, and profiling changes the execution environment.

The [unchanged probe](../allocation/profile.patch) warms 2,048 reads in each reader process, marks 16,384 reads for EventPipe and checks every basket outside the marked window. It uses the compiled explicit query and the original C# reader. Allocation ticks sample about 100 KiB of traffic at a time. An absent type in the sample does not imply zero allocations. The uninstrumented matrices provide the primary allocation comparison.

## Native evidence

| Basket matrix in collection order | SDK bytes | C# bytes | Paired allocation gap | Paired p50 gap | Paired p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Opening concise control, 97a8021f](repeat/summary.json) | 3,822 | 2,856 | +33.84% | +5.17% | +6.67% |
| [Explicit, c053f6c3](explicit/summary.json) | 2,953 | 2,890 | +2.20% | +15.14% | +11.21% |
| [Concise, c053f6c3](concise/summary.json) | 2,952 | 2,889 | +2.14% | +14.12% | +7.77% |
| [Closing concise control, 97a8021f](closing/summary.json) | 3,843 | 2,879 | +33.45% | +15.15% | +15.14% |

The concise build passed the existing regression checks for all nine cases against both controls. We added the closing control after observing a much faster C# reference. On the same old binary, SDK and C# p50 medians moved from 72.98 and 68.87 µs to 56.23 and 49.12 µs. On the new concise binary they were 53.04 and 44.78 µs. The two control runs give a consistent allocation comparison but a wide range of latency ratios. The siblings p99 ratio also moved substantially, from +15.09% to +34.35% on the same control, with the new run at +31.60%.

| Concise vs C# in the six-process schedule | [Previous gap](../allocation/shared/summary.json) | [New gap](shared/summary.json) | Previous paired difference | New paired difference |
| --- | ---: | ---: | ---: | ---: |
| Batched p50 | +8.09% | +5.13% | 5.61 µs | 3.00 µs |
| Interleaved p50 | +7.23% | +9.90% | 5.33 µs | 5.63 µs |

For the last two columns, subtract the C# median from the concise median within each balanced block, then take the median of the 36 differences per schedule. The two schedules disagree on the direction of change. These runs support an allocation reduction without establishing a general latency improvement.

Compared with the opening control, the new concise reader also reduced allocations for siblings from 10,051 to 7,171 bytes (−28.7%), optional from 1,866 to 1,452 (−22.2%) and nested from 17,072 to 14,196 (−16.8%).

The [opening](repeat/inputs.json) and [closing](closing/inputs.json) repeats checked all managed assembly hashes against the [previous concise client](../allocation/concise/inputs.json) before running it again. The [explicit](explicit/definitions.json) and [concise](concise/definitions.json) builds have byte-identical SQL, query fingerprints and PostgreSQL artifact fingerprints to their respective predecessors. Separate offline copies of the clients produced the metadata. Connection resets, auto-prepare, row and byte limits and the eight ordered line results are unchanged.

The four matrices contain 331,776 timed operations with three trials each. Each case has 36 paired rounds of 128 calls per reader. The [shared-process comparison](shared/summary.json) adds 884,736 checked reads over six processes using the [original schedule](../README.md). Reported ratios are medians of within-round or within-block ratios. Blocks in one process are correlated. All runs used Linux in Docker on macOS, .NET 10.0.13 and PostgreSQL 17.10. These measurements do not cover HTTP concurrency.

## Replay

From the eval checkout with Python 3.13, verify the original and new captures and regression checks.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/authoring/basket"
profile="$probe/profile_allocations.py"
python3.13 -B "$probe/order/test_prepared.py" -k basket
for run in allocation rows; do
    python3.13 -B "$profile" "$root/$run/after" --study basket-allocations --baseline "$root/$run/explicit"
done
```

## Collect

Use Docker, .NET 10 and a Cohesive checkout in `sdk` containing the published SDK commit. Set `previous` to the work directory from the [previous collection](../allocation/README.md#collect). A local rebuild can have different DLL hashes, so use its own verified manifest to repeat it.

```sh
set -e
work=$(mktemp -d)
rev=c053f6c36573b2368e15482fe57618f27d9ff99e
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/repeat"
python3.13 -B "$profile" "$sdk" --study matrix --revision "$rev" --baseline "$root/allocation/explicit" --work "$work/explicit"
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
        cmp "../results/definitions.json" "$root/allocation/$arm/definitions.json"
    )
done
python3.13 -B "$profile" "$sdk" --study basket-allocations --baseline "$baseline" --work "$work/after"
python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$baseline" --work "$work/shared"
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/closing"
```
