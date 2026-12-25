# Asynchronous integer decoding for buffered basket reads

**Cohesive allocated 12.6% less than hand-written C# for the eight-line basket.** The concise reader used 2,504 bytes per read, down 15.0% from the opening control and 14.2% from the closing control. Both new readers used fewer bytes than C# in all 36 paired rounds each. The p99 gap was wider than either control.

## Where the allocations came from

The [fixture](../../../matrix/Program.cs) returns eight lines with quantities from 3 through 24 in steps of three. [Hand-written C#](../../../matrix/Reads.cs) reads those quantities with `GetInt32`. The buffered SDK reader awaited `GetFieldValueAsync<int>` for every non-null quantity. The [prior SDK profile](../rows/after/sdk.json) attributed about 390 sampled bytes per read in `Task<int>` to `ReadScalarAsync` and 85 to Npgsql’s `GetFieldValueAsync`. [C#](../rows/after/csharp.json) had no samples of that type.

[SDK 771ec2ad](https://github.com/cohesivesystems/cohesive/commit/771ec2ade9c204b5042827b0aaedd8bfaec9ccf6) uses the page reader’s asynchronous decoder for buffered nested integers. For matching PostgreSQL and CLR types it charges the projected width first, reads four or eight bytes into a single scratch array and decodes the signed value. The workspace is exclusive to the invocation and cleared on release. Other physical widths still use Npgsql conversions. The buffered row still boxes each integer so canonical fallback can consume the same values.

[Native tests](https://github.com/cohesivesystems/cohesive/blob/771ec2ade9c204b5042827b0aaedd8bfaec9ccf6/src/Cohesive.Tests/Postgres/PostgresNestedProjectionTests.cs) cover both signed extremes, nulls, conversion from smaller widths, a 36-byte result at budgets of 35 and 36 bytes, and scratch isolation and clearing. The change keeps the same SQL, pool resets, auto-prepare, row and byte limits, and output checks.

## Native results

| Eight-line basket in collection order | SDK bytes | C# bytes | Allocation gap | p50 gap | p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Opening control, c053f6c3](repeat/summary.json) | 2,946 | 2,889 | +2.34% | +11.67% | +6.24% |
| [Explicit, 771ec2ad](explicit/summary.json) | 2,514 | 2,866 | −12.59% | +10.26% | +16.68% |
| [Concise, 771ec2ad](concise/summary.json) | 2,504 | 2,864 | −12.62% | +8.68% | +8.91% |
| [Closing control, c053f6c3](closing/summary.json) | 2,920 | 2,844 | +2.64% | +9.11% | +0.82% |

The concise reader saved 442 bytes per basket against the opening control. The sibling and nested cases each read the same line quantities three times because of the join with notes. They saved about three times as much, falling from 7,171 to 5,875 and from 14,197 to 12,899 bytes. The optional case without lines changed by only four bytes.

The absolute p50 medians for the concise build were 57.62 µs for the SDK and 60.93 µs for C#. Those medians combine rounds at different speeds. C# won 29 of 36 head-to-head rounds, so the paired median shows an 8.68% SDK latency gap.

The same old SDK binary moved from 55.62 to 134.75 µs at p50 and from 94.25 to 270.23 µs at p99. C# also slowed substantially. The new concise and explicit p99 gaps both exceeded the two control gaps. The concise reader passed the existing checks for all nine cases against both controls. The p99 check requires all three trial ratios to exceed 125% of the reference ratio. Passing it leaves smaller regressions possible.

## Shared-process latency

| Concise vs C# | [Previous p50 gap](../rows/shared/summary.json) | [New p50 gap](shared/summary.json) | Previous difference | New difference |
| --- | ---: | ---: | ---: | ---: |
| Batched | +5.13% | +5.17% | 3.00 µs | 4.57 µs |
| Interleaved | +9.90% | +6.17% | 5.63 µs | 5.61 µs |

The interleaved percentage narrowed because the C# median rose from 56.90 to 95.54 µs. The paired difference barely moved. In batches the percentage stayed about the same while the paired difference grew. Against the mean of the two explicit readers in the new comparison, concise p50 differed by −0.94% batched and +0.03% interleaved. These runs establish an allocation saving. They give no clear evidence of a latency improvement.

## Allocation profile

| Bytes per marked read | [SDK before](../rows/after/sdk.json) | [SDK after](after/sdk.json) | [C# before](../rows/after/csharp.json) | [C# after](after/csharp.json) |
| --- | ---: | ---: | ---: | ---: |
| Process counter | 3,298 | 2,902 | 3,480 | 3,355 |
| Sampled `Task<int>` | 475 | No samples | No samples | No samples |
| Sampled boxed `int` | 215 | 195 | No samples | No samples |
| Sample weight / process bytes | 100.22% | 100.22% | 100.39% | 100.43% |

In the [new trace](after/summary.json), the largest remaining sampled differences are `System.Boolean` in `ReadScalarAsync` (228 bytes per basket) and `System.Int32` in the buffered row decoder and `Snapshot` (195 bytes). These are estimates. The C# process total itself moved by 125 bytes between marked runs, so the trace helps identify allocation sites while the uninstrumented comparison measures savings.

## How to read the results

The [opening](repeat/inputs.json) and [closing](closing/inputs.json) runs checked managed assembly hashes against the [prior concise build](../rows/concise/inputs.json). We compared [explicit](explicit/definitions.json) and [concise](concise/definitions.json) definitions from separate inspection builds byte for byte with their predecessors, including SQL and both query and PostgreSQL artifact fingerprints.

The four matrices cover 331,776 timed operations. Each uses three trials across nine cases with 36 paired rounds per case and 128 calls per reader per round. The [shared comparison](shared/summary.json) adds 884,736 checked reads across six processes using the [balanced schedule](../README.md). Ratios are medians of within-round or within-block ratios. Absolute differences in the shared comparison are medians of the 36 paired p50 differences per schedule. Blocks in one process are correlated.

The [allocation probe](../allocation/profile.patch) warms 2,048 reads per process, then measures 16,384 reads per reader on the explicit build. Results are checked outside the marked window. EventPipe samples roughly every 100 KiB of allocation traffic. A missing sample cannot prove zero allocations. Use the uninstrumented matrices for allocation comparisons.

These are serial native calls on Linux in Docker on macOS, .NET 10.0.13 and PostgreSQL 17.10. They do not measure concurrent HTTP requests.

## Replay

From the eval checkout with Python 3.13, verify the original and new captures and regression checks.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/authoring/basket"
profile="$probe/profile_allocations.py"
python3.13 -B "$probe/order/test_prepared.py" -k basket
for run in rows integer; do
    python3.13 -B "$profile" "$root/$run/after" --study basket-allocations --baseline "$root/$run/explicit"
done
```

## Collect

Use Docker, .NET 10 and a Cohesive checkout in `sdk` containing the published SDK commit. Set `previous` to the work directory from the [previous collection](../rows/README.md#collect). A local rebuild can have different DLL hashes, so use its own verified manifest to repeat it.

```sh
set -e
work=$(mktemp -d)
rev=771ec2ade9c204b5042827b0aaedd8bfaec9ccf6
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/repeat"
python3.13 -B "$profile" "$sdk" --study matrix --revision "$rev" --baseline "$root/rows/explicit" --work "$work/explicit"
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
        cmp "../results/definitions.json" "$root/rows/$arm/definitions.json"
    )
done
python3.13 -B "$profile" "$sdk" --study basket-allocations --baseline "$baseline" --work "$work/after"
python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$baseline" --work "$work/shared"
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/closing"
```
