# Allocation cost of a buffered basket read

**Reusing the command reduced allocation by 32.6% on the eight-line basket.** The concise reader went from 5,664 to 3,818 bytes per read. Hand-written C# stayed near 2,850 bytes. This removed 65.7% of the excess, leaving a 1.34× allocation ratio.

The [six-process comparison](shared/summary.json) puts the remaining concise p50 gap to C# at 8.09% batched and 7.23% interleaved, versus [7.78% and 7.09% before](../lookup/shared/summary.json). Both gaps widened slightly. Across individual processes the new gaps ranged from 6.95% to 9.07% batched and 6.58% to 7.44% interleaved. The matrix comparison moved in the opposite direction. The evidence supports an allocation improvement with similar latency. It does not establish a speedup or exact timing equivalence.

## What the traces showed

The [marked run](profile.patch) profiles the original explicit basket query with the usual pool resets, the same parameterized lookup and the same eight ordered lines. [Before](before/sdk.json) the change, the largest sampled type difference was `NpgsqlParameter` at about 748 bytes per SDK read versus 150 bytes in [C#](before/csharp.json). The next two were raw `object[]` row storage at 449 bytes and `Task<int>` at 442 bytes. The SDK command also copied about 150 sampled bytes of parameter slots per call. Types can share a call path and these estimates depend on where allocation ticks landed.

[SDK 97a8021f](https://github.com/cohesivesystems/cohesive/commit/97a8021fae01e4ff7e055c93e0a0fc3e726d6b65) extends the direct array reader's single idle command to buffered typed reads. It binds scalar overrides directly from the immutable template. Each ordinary invocation still acquires and releases its own connection. A successful read clears parameter values and detaches connector-specific preparation state. Overlap uses independent commands and failure discards the command. Transactions and retained sessions do not borrow the spare. Injected executors receive fully bound commands. The byte and row checks and the canonical fallback remain in place.

| Per marked read | [SDK before](before/sdk.json) | [SDK after](after/sdk.json) | [C# before](before/csharp.json) | [C# after](after/csharp.json) |
| --- | ---: | ---: | ---: | ---: |
| Process bytes | 6,071 | 4,530 | 3,390 | 3,612 |
| Sampled Npgsql parameter bytes | 748 | No samples | 150 | 124 |
| Sampled SDK parameter array bytes | 150 | No samples | — | — |
| Sample weight / process bytes | 100.18% | 100.22% | 100.35% | 100.14% |

The optimized SDK trace has no samples for the data-source command or parameter collections either. Reuse changes several allocations together, including the asynchronous execution wrapper. The overall reduction cannot be attributed to parameter objects alone. The largest remaining sampled excess is 559 bytes per read in `object[]` at `ReadRawRowAsync`. The next is 305 bytes per read in `Task<int>` at the provider and scalar decoder. These are candidates for a separate experiment.

The [original](before/summary.json) and [optimized](after/summary.json) EventPipe profiles each measure two fresh Linux processes. Each warms 2,048 reads then checks 16,384 results after closing the measurement window. The [stack analyzer](../../../cpu/Stacks/AllocationStacks.cs) aggregates allocation ticks between the markers. Each tick samples approximately 100 KiB of traffic. An absent sample does not establish zero allocations. The replay requires tick weight within 5% of the process allocation counter and the same diagnostic binaries for both readers. Profiling affects execution. Use the ordinary matrices for the primary bytes/read comparison.

## Native runs

| Basket matrix | SDK bytes | C# bytes | Paired allocation ratio | Paired p50 gap | Paired p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Concise repeat, 2e143580](repeat/summary.json) | 5,664 | 2,849 | 1.990× | +10.79% | +13.02% |
| [Explicit, 97a8021f](explicit/summary.json) | 3,819 | 2,850 | 1.340× | +8.54% | +4.82% |
| [Concise, 97a8021f](concise/summary.json) | 3,818 | 2,851 | 1.340× | +5.55% | +5.90% |

The two concise runs had similar absolute p50s (79.10 to 78.92 µs for the SDK and 73.86 to 73.07 µs for C#). These are medians of the batch p50s, while the table reports ratios calculated within each round before aggregation. All nine cases passed the existing regression checks against the fresh repeat. Passing the checks does not imply that every measurement improved. For example, the siblings p50 gap was 28.25% versus 19.58% in the repeat and 30.34% in the [earlier capture](../lookup/concise/summary.json).

Other buffered reads also allocated less. Compared with the fresh concise repeat, siblings fell from 12,117 to 10,052 bytes, optional from 3,927 to 1,863 and nested from 19,137 to 17,073. The direct page reader already reused its command and remained near 1,635 bytes.

The [original concise build](../lookup/concise/inputs.json) ran again after verification of all managed assembly hashes. The new [explicit](explicit/definitions.json) and [concise](concise/definitions.json) builds match the previous definitions, SQL and fingerprints for all four queries. Inspection used separate copies outside timing. All runs used the same Linux .NET 10.0.13 and PostgreSQL 17.10 images in Docker on macOS with one serial caller, auto-prepare and one resetting pool connector. This does not assess HTTP concurrency.

The three matrix captures cover 248,832 timed operations across nine cases. Each case has 36 paired rounds of 128 calls per reader. The [six-process crossover](shared/summary.json) adds 884,736 checked reads. It uses all preparation orders and balances all 24 reader permutations within each block as in the [original schedule](../README.md). Ratios are medians of paired round or block ratios. Dividing the displayed aggregate medians gives a different estimate. Blocks within a process are correlated, and separate runs can move the C# reference.

## Replay

From the eval checkout with Python 3.13, check all reports, runtime pins and regression budgets.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/authoring/basket"
out="$root/allocation"
profile="$probe/profile_allocations.py"
python3.13 -B "$probe/order/test_prepared.py" -k basket
python3.13 -B "$profile" "$out/before" --study basket-allocations --baseline "$root/lookup/explicit"
python3.13 -B "$profile" "$out/after" --study basket-allocations --baseline "$out/explicit"
```

## Collect

Set `sdk` to a checkout containing both published SDK commits. Use Docker, .NET 10 and the prior [lookup collection](../lookup/README.md#collect) work directory in `previous`. If rebuilding that control, use its own result manifest for the repeat since DLL hashes can vary across builds.

```sh
set -e
work=$(mktemp -d)
rev=97a8021fae01e4ff7e055c93e0a0fc3e726d6b65
python3.13 -B "$profile" "$sdk" --study basket-allocations --baseline "$root/lookup/explicit" --work "$work/before"
python3.13 -B "$profile" "$previous/concise" --study matrix-repeat --baseline "$previous/concise/results" --work "$work/repeat"
python3.13 -B "$profile" "$sdk" --study matrix --revision "$rev" --baseline "$root/lookup/explicit" --work "$work/explicit"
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
        cmp "../results/definitions.json" "$root/lookup/$arm/definitions.json"
    )
done
python3.13 -B "$profile" "$sdk" --study basket-allocations --baseline "$baseline" --work "$work/after"
python3.13 -B "$profile" "$sdk" --study basket-p50 --baseline "$baseline" --work "$work/shared"
```
