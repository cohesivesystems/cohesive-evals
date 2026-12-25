# Insert and optimistic-update p99 with command reuse

**The earlier 8–10% increases look like benchmark variability.** Across 24 fresh processes, the direct SDK comparisons moved less than 1% in either direction. The candidate retained the 168 B per-write saving in both workloads. We kept [SDK 13974b1b](https://github.com/cohesivesystems/cohesive/commit/13974b1bbd12ed961b5646f4295b2343b591818b) unchanged.

| Workload | Candidate p99 vs previous SDK | Identical SDK spread | Candidate lower | Candidate p99 vs optimized C# |
| --- | ---: | ---: | ---: | ---: |
| [Insert](insert/summary.json), batched | −0.76% | 7.72% | 3/6 pairs | +0.91% |
| Insert, interleaved | −0.20% | 1.14% | 3/6 | +1.67% |
| [Optimistic update](optimistic/summary.json), batched | −0.94% | 4.89% | 4/6 | +1.78% |
| Optimistic update, interleaved | +0.66% | 0.78% | 2/6 | +1.45% |

The last column is the median of the candidate/C# ratios in 12 processes per workload. The first column compares SDKs directly within reversed pairs. Dividing two separately summarized C# ratios gives a different statistic.

## Why the original gap moved

**Short batches amplify bursts.** At 128 writes the p99 is the second-slowest call. The [previous insert and optimistic results](../state/README.md) shifted by 8.04% and 10.02% relative to their respective baseline SDK/C# ratios. We split each process into four non-overlapping sets of 36 batched comparisons, the original matrix sample count. In each set we divided the larger identical-copy median p99/C# ratio by the smaller. Identical SDKs reproduced at least the original magnitude in 12 of 48 insert windows and 8 of 48 optimistic windows. The largest spreads were 19.0% and 24.0%. These windows share processes.

**Slow requests clustered across implementations.** For each process we used interleaved C# p99 as a common threshold. Among 7,047 slow SDK inserts, 2,484 (35.2%) shared a four-call cycle with a slow C# insert. Shifting the C# series by 64 cycles within the same permutation reduced this to 319 (4.5%). For optimistic updates the counts were 2,527 of 6,970 (36.3%) and 240 (3.4%). The unshifted count was higher in 12 of 12 insert processes and 11 of 12 optimistic processes. At a fixed 1 ms threshold the counts were 630 vs 94 for inserts and 67 vs 2 for optimistic updates. This identifies shared bursts. It cannot attribute them to PostgreSQL, the driver or host scheduling.

**Placement mattered for batches.** When the previous SDK was duplicated, candidate p99 was 6.01% higher on inserts and 1.56% higher on optimistic updates. Duplicating the candidate reversed both signs to −3.20% and −3.98%. Interleaving largely removed that difference. The paired analysis balances both placements.

| Candidate vs previous SDK | 128-call p99 | 3,072-call p99 | p99 excluding GC-pause windows | Process p50 |
| --- | ---: | ---: | ---: | ---: |
| Insert, batched | −0.04% | +0.55% | +2.04% | −0.04% |
| Insert, interleaved | +0.45% | +0.25% | −1.19% | −0.01% |
| Optimistic update, batched | −0.81% | −0.23% | −0.80% | −0.11% |
| Optimistic update, interleaved | +0.24% | +0.19% | +0.89% | −0.08% |

A small optimistic-update cost remains possible. Interleaved p99 was higher in four of six pairs, and in five of six after excluding windows with a GC pause. The pause-free subset retained 1,518 of 1,728 interleaved permutations. The magnitude is close to the variation between copies, and the batched comparison favors the candidate. This study does not establish an exact zero effect.

The crossover checked **3,538,944 timed writes**. Median batched allocations fell from 2,231 to 2,063 B per insert and from 2,216 to 2,048 B per optimistic update. C# used 1,512 and 1,496 B respectively. Only batches isolate one writer between process allocation counters. The uninstrumented rerun below measures allocation separately.

## Nine-case native rerun

After both crossovers we reran the [previous](baseline/summary.json) and [candidate](candidate/summary.json) command-reuse matrices with fresh PostgreSQL databases. The executable and all managed libraries for each build matched its previous hashes. Each used three new processes, nine cases, six warmups and 12 rounds of 128 operations per implementation. The **165,888 additional operations** passed the existing relative regression checks for all nine cases.

| Operation | Previous p99 vs C# | Candidate p99 vs C# | Previous SDK B | Candidate SDK B | Candidate C# B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Insert | +7.55% | −1.47% | 2,218 | 2,050 | 1,498 |
| Optimistic update | +0.48% | −7.43% | 2,203 | 2,035 | 1,483 |
| Update | −5.19% | +5.19% | 2,179 | 2,011 | 1,459 |
| Atomic pair | +1.27% | −1.32% | 5,009 | 4,666 | 3,102 |

The insert and optimistic p99 ratios reversed the direction of the original comparison. The ordinary update ratio moved higher. These are short-batch medians from separate launches. They are useful for broad regression checks and do not establish latency gains or losses. The allocation saving held across all three single-row operations. Cohesive still used about 552 B more per single write than optimized C#.

## What the crossover tests

The [earlier comparison](../state/README.md) gave optimized C# its own command reuse. Its separate runs showed larger relative p99 gaps after the snapshot change. Here both [45f9d476](https://github.com/cohesivesystems/cohesive/commit/45f9d476e848678c4d368b819ac77675770bd6b5) and [13974b1b](https://github.com/cohesivesystems/cohesive/commit/13974b1bbd12ed961b5646f4295b2343b591818b) run inside each Linux process with the same Npgsql driver, one-connection pool, normal resets, PostgreSQL 17.10 database and optimized C# writer. Each process independently loads a second copy of one SDK. The process records hashes of every isolated SDK assembly.

For each workload, six pairs of fresh processes cover all SDK preparation orders. Within a pair, the two processes swap which SDK is duplicated. The first placement alternates across pairs. Every measured block visits all 24 orders of the four writers. Six blocks use 128-call batches and six alternate writers after every call. Two warmup blocks precede measurement. That gives 18,432 measured calls per writer per schedule per process. All trials are included.

The [workload patch](workloads.patch) extends the [update crossover](../tail/update.patch) and applies the writer from the [command reuse control](../commands/reuse.patch). Inserts use new keys and verify each stored row and returned `xmin`. Optimistic updates pass the preceding token to the next writer, including across SDK boundaries. Each writer checks rollback with a stale second fence before measurement. The driver also checks distinct numeric tokens, persisted units, tenant and observation version, and the last returned token. The benchmark is serial. It does not measure contention between concurrent writers.

The primary estimate takes each writer’s p99 over all calls in one schedule in one process, gives the two copies equal weight via a geometric mean, and forms the candidate/baseline ratio. Each pair combines the two opposite placements by geometric mean. Tables report the median of the six pair ratios. Identical-build spread is the median larger/smaller p99 ratio across the 12 launches. It describes the variability of this experiment and is not a confidence bound. The 128-call and 3,072-call checks compute quantiles over smaller windows. The GC sensitivity check excludes an entire four-writer permutation if any pause was observed.

## Reproduction

From the eval root, run the offline verifier with Python 3.13. It checks the SDK and dependency hashes, both assembly placements, every permutation, the control counters, the prior comparison and all six native repeat trials.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
profile="$probe/profile_allocations.py"
python3.13 -B "$probe/order/test_prepared.py" -k write_tail
```

To collect again, set `sdk` to a local Cohesive checkout containing both commits. Use Docker and .NET 10. The published run used the saved explicit and command-reuse binaries. A new checkout can reconstruct the two workspaces and their manifests from source. Use separate output directories so the archived evidence stays unchanged.

```bash
set -eu
work=$(mktemp -d)
archive="$work/archive"
for name in baseline candidate; do
    if [ "$name" = baseline ]; then
        revision=45f9d476e848678c4d368b819ac77675770bd6b5
        folder="$archive/commands/candidate"
    else
        revision=13974b1bbd12ed961b5646f4295b2343b591818b
        folder="$archive/state/candidate"
    fi
    dir="$work/$name"
    mkdir -p "$dir" "$folder" "$archive/state/$name"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    cp -R "$dir/explicit/results" "$folder/explicit"
    python3.13 -B "$profile" "$dir/explicit" --study write-reuse --baseline "$folder/explicit" --work "$dir/reuse"
    cp -R "$dir/reuse/results" "$archive/state/$name/matched"
done
for op in insert optimistic; do
    python3.13 -B "$profile" "$work" --study "$op-tail" --baseline "$archive" --work "$work/$op"
done
for name in baseline candidate; do
    python3.13 -B "$profile" "$work/$name/reuse" --study matrix-repeat --baseline "$archive/state/$name/matched" --work "$work/$name/repeat"
done
```
