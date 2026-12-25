# Shared asynchronous row decoding

**The new reader saved 214 bytes per eight-line basket and reduced the measured extra row-reading cost by about 0.4 µs. End-to-end median latency barely moved.** In the concise native matrix, [5c971b2b](https://github.com/cohesivesystems/cohesive/commit/5c971b2bff21a75b999e3da541706f555ef9ea91) used 33.7% fewer bytes than handwritten C#, up from 26.1% on [45289e9d](../typed/README.md). P99 moved in different directions across schedules.

## Same-process comparison

| Against the mean of two previous readers | Batched | Interleaved |
| --- | ---: | ---: |
| [Paired p50 change](tail/adapters/p50.json) | −0.12% (−0.08 µs) | −0.21% (−0.15 µs) |
| Lower p50 blocks | 20/36 | 23/36 |
| [Paired p99 change](tail/adapters/summary.json) | −2.61% (−4.73 µs) | +0.73% (+1.19 µs) |
| Lower p99 blocks | 20/36 | 17/36 |
| New p50 vs handwritten C# | +6.04% | +10.34% |
| New p99 vs handwritten C# | +4.70% | +9.65% |

All six interleaved process medians favored the new SDK at p50. The difference was small, comparable in scale to the two old preparations differing by 0.15%. The batched p50 comparison split three processes each way. P99 favored the new reader in four batched and two interleaved processes. This is evidence for retaining the allocation improvement, with no clear general p99 win. The separate [p50 study](shared/summary.json) with only the new SDK and C# measured gaps of 7.07% batched and 6.37% interleaved. These comparisons use different reader mixes.

## Alternating binaries

| [New vs old, paired processes](tail/summary.json) | SDK/C# ratio change | Lower ratio | Raw SDK change | Raw C# change |
| --- | ---: | ---: | ---: | ---: |
| Concise matrix allocation | −10.00% | 6/6 | −9.93% | −0.04% |
| Concise matrix p50 | −3.26% | 6/6 | −3.27% | +0.10% |
| Concise matrix p99 | +5.92% | 1/6 | −0.98% | −4.02% |
| Shared client, concise batched p99 | +1.54% | 3/6 | −20.51% | −3.69% |
| Shared client, concise interleaved p99 | +0.03% | 3/6 | +4.73% | +13.05% |

Allocation savings survived both launch orders. The short matrix shows a relative p99 regression in five of six pairs, even though the median raw SDK change was slightly negative. The C# control also got faster. Each column takes a separate median, so dividing the two raw changes will not recover the paired change. The shared client's batched p99 effect reversed with launch order (+9.38% old first, −7.08% new first). Taken together with the same-process results, these measurements leave a small tail regression possible.

## Allocation and limits

| Eight-line basket | SDK bytes | C# bytes | Allocation gap | p50 gap | p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Old concise, opening](repeat/summary.json) | 2,104 | 2,846 | −26.14% | +7.16% | +19.10% |
| [New explicit](explicit/summary.json) | 1,891 | 2,852 | −33.72% | +6.82% | +11.47% |
| [New concise](concise/summary.json) | 1,890 | 2,851 | −33.68% | +8.86% | +11.19% |
| [Old concise, closing](closing/summary.json) | 2,104 | 2,849 | −26.08% | +11.43% | +4.12% |

The new concise reader saved 214 bytes per basket against each control, about 10.2%. Both new readers used fewer bytes than C# in all 36 rounds each. The sibling case fell from 4,212–4,215 to 2,813 bytes, and the nested case from 11,232 to 9,829. The optional case without matching children rose by 8 bytes. All nine cases passed the existing regression checks against both repeat controls.

The controls used the same old DLLs. Their p99 gaps differed by almost 15 percentage points. At 128 calls per round the p99 is the second-slowest call. Use the direct comparison above for the SDK change.

### Checking the trace discrepancy

Each EventPipe capture warms 2,048 calls and marks 16,384 reads per reader. These process totals include tracing overhead. The string column estimates allocated bytes from allocation ticks and can vary with the sample positions.

| SDK captures | Old total B/read | New total B/read | Old string B/read | New string B/read |
| --- | ---: | ---: | ---: | ---: |
| [Prior study](../typed/after/summary.json) and [first new capture](after/summary.json) | 2,287 | 2,512 | 631 | 371 |
| [Old first](traces/first/typed/summary.json), [new second](traces/first/async/summary.json) | 2,528 | 2,325 | 618 | 338 |
| [New first](traces/second/async/summary.json), [old second](traces/second/typed/summary.json) | 2,456 | 2,329 | 631 | 364 |

The first marked total was higher than the old study despite fewer sampled string bytes. Two fresh pairs with verified original binaries saved 203 and 127 bytes in opposite launch orders. The initial discrepancy remains unexplained. The uninstrumented measurements above are the primary allocation evidence.

## Where the time went

The [new uninstrumented lookup comparison](reader/summary.json) put concise p50 at +6.45% batched and +7.62% interleaved against C#, and p99 at +7.13% and +2.84%. The SDK and schema setup plans retained both columns of the primary key. Against handwritten Npgsql running the exact bounded SDK command, the p50 gaps were +2.65% and +3.49%.

| Instrumented SDK minus handwritten reader on identical SQL | [Previous batched](../latency/summary.json) | [New batched](reader/summary.json) | Previous interleaved | New interleaved |
| --- | ---: | ---: | ---: | ---: |
| Read stage, median | +1.67 µs | +1.21 µs | +1.69 µs | +1.27 µs |
| Finish stage, median | +1.06 µs | +0.87 µs | +1.25 µs | +1.04 µs |
| Read stage for calls near p99 | +5.43 µs | +1.74 µs | +3.53 µs | +2.06 µs |

The read interval includes column checks, asynchronous row traversal and scalar decoding. Finish includes remaining projection and cleanup. The near-p99 row uses the mean read time of whole calls between p98.5 and p99.5. Each entry is a median of within-block differences, so the entries cannot be added to reconstruct a percentile. The decoder and text reuse shipped together. These measurements cannot assign a separate effect to each change.

## What changed

[SDK 5c971b2b](https://github.com/cohesivesystems/cohesive/commit/5c971b2bff21a75b999e3da541706f555ef9ea91) shares the array reader's asynchronous field loop with nested projections. A completed header or value stays in the loop. If either needs I/O, the continuation consumes that operation once before advancing to the next column. Each leased buffer holds its own 128-byte scratch space and one mode per column, cleared on release.

On a known UTF-8 source the decoder reads the field, charges its full byte length and compares short ASCII payloads with the same column in the preceding row. An eight-line basket can reuse seven copies of its order ID. Borrowed transactions and other encodings keep provider text conversion. No SQL, argument, row limit, byte limit or connection reset setting changed.

The [native test](https://github.com/cohesivesystems/cohesive/blob/5c971b2bff21a75b999e3da541706f555ef9ea91/src/Cohesive.Tests/Postgres/PostgresNestedProjectionTests.cs) spans multiple network buffers with a 65,538-byte UTF-8 field. It verifies failure one byte short of that payload and one byte short of the complete result, then reads both rows at the exact limit. The repeated key shares its string reference and counts twice against the limit. Local PostgreSQL tests passed 587 with 10 skipped.

## How to interpret the measurements

All timings are serial native calls in Linux containers on macOS, using .NET 10.0.13 and PostgreSQL 17.10. The four nine-case matrices run three processes each, 12 rounds per process and 128 calls per reader per round. The [opening](repeat/inputs.json) and [closing](closing/inputs.json) controls pin the [previous concise binary](../typed/concise/inputs.json). The [explicit](explicit/definitions.json) and [concise](concise/definitions.json) query definitions match the previous build byte for byte. Each control and candidate gets a fresh database.

The [direct comparison](tail/adapters/inputs.json) loads both versions of the PostgreSQL adapter into the same process with the same Npgsql, reset-enabled single-connector pool, prepared plans and database. The historical wire labels `rows` and `clone` identify two independent preparations of [45289e9d](../typed/shared/inputs.json). The label `integer` identifies [5c971b2b](shared/inputs.json). Replay checks the loaded DLL hashes. The six processes cover every SDK preparation order. Each block combines 24 permutations × 128 calls per arm. It compares the candidate to the mean of the two old reader medians or the mean of their two nearest-rank p99s. Reported ratios and differences are separate medians across 36 balanced blocks per schedule. Blocks within one process share runtime state.

The [alternating study](tail/inputs.json) repeats six adjacent process pairs per client, reversing launch order after each pair. Each process has its own C# control. The normalized effect divides the candidate/C# ratio by the previous/C# ratio within the pair, then takes the median across six pairs. The [reader diagnostics](reader/summary.json) reuse the [earlier stage definitions](../latency/README.md) on the new SDK. They keep the uninstrumented and instrumented results separate. Comparing two stage studies across runs gives a weaker estimate of the SDK effect than the direct comparison.

The matrices and [six-process p50 study](shared/summary.json) cover 1,216,512 timed operations. The alternating and same-process studies add 2,985,984, and the uninstrumented and instrumented reader crossovers add 884,736. This gives **5,087,232 checked timed operations**. Allocation traces use separate marked calls with instrumentation enabled.

## Replay

From the eval checkout with Python 3.13, replay the original and new runs and compare with the archived summaries.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
profile="$probe/profile_allocations.py"
root="$probe/authoring/basket"
current="$root/async"
python3.13 -B "$probe/order/test_prepared.py" -k basket
python3.13 -B "$profile" "$current/reader" --study basket-reader --baseline "$current/explicit"
python3.13 -B "$profile" "$current/after" --study basket-allocations --baseline "$current/explicit"
python3.13 -B "$profile" "$current/tail/adapters" --study async-adapters --baseline "$root"
python3.13 -B "$profile" "$current/tail" --study async-tail --baseline "$root"
```

## Collect

Use Docker and .NET 10. Set `sdk` to a Cohesive checkout containing the SDK commit and `previous` to the original [typed reader work directory](../typed/README.md#collect). Rebuilt binaries can have different hashes. Use the corresponding local manifests and definition dumps. Run the commands sequentially in the same shell as above.

```sh
rev=5c971b2bff21a75b999e3da541706f555ef9ea91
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
mkdir -p "$paired/clients" "$paired/baseline/typed" "$paired/baseline/async"
ln -s "$previous" "$paired/clients/typed"
ln -s "$work" "$paired/clients/async"
for revision in typed async; do
    ln -s "$paired/clients/$revision/after" "$paired/baseline/$revision/after"
    for arm in explicit concise shared; do
        ln -s "$paired/clients/$revision/$arm/results" "$paired/baseline/$revision/$arm"
    done
done
python3.13 -B "$profile" "$sdk" --study basket-reader --baseline "$baseline" --work "$work/reader"
repeat_trace() {
    python3.13 -B "$profile" "$paired/clients/$2/after" --study basket-allocation-repeat \
      --baseline "$paired/baseline/$2" --work "$paired/$1-$2"
}
repeat_trace first typed
repeat_trace first async
repeat_trace second async
repeat_trace second typed
python3.13 -B "$profile" "$paired/clients" --study async-adapters --baseline "$paired/baseline" --work "$paired/adapters"
python3.13 -B "$profile" "$paired/clients" --study async-tail --baseline "$paired/baseline" --work "$paired/tail"
python3.13 -B - "$probe/matrix" "$paired/baseline" "$paired/adapters/results" <<'PYTHON'
import sys
from pathlib import Path
from statistics import median
from cohesive_evals.evidence import dump
from cohesive_evals.order_details.basket_tail import adapter_summary
source, builds, folder = map(Path, sys.argv[1:])
dump(folder / "p50.json", adapter_summary(
    folder, source, builds, revisions=("typed", "async"), statistic=median
))
PYTHON
```
