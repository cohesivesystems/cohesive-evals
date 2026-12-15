# PostgreSQL matrix after rebasing #824

[Rebased decoder](https://github.com/cohesivesystems/cohesive/commit/3ed0413ad6d91c86eb999e9d76471406cdd6a9d5) on [main](https://github.com/cohesivesystems/cohesive/commit/b1d4f786d1487406342696a3ba00a581588024a3) includes 32 additional commits. The decoder patch is unchanged. The [original decoder study](../README.md) and [balanced p99 comparison](../rotation/README.md) still describe the [archived SDK](https://github.com/cohesivesystems/cohesive/tree/benchmarks/order-details-208-f3c13a03).

## Verification

The [main](main/summary.json) and [rebased](candidate/summary.json) matrices each use three fresh Linux trials with normal pool resets and one serial caller. Each trial alternates hand-written C# and SDK readers across 12 rounds of 128 operations per reader for each of nine cases. The six trials checked 165,888 timed operations plus missing data, empty results and stale rollback. The case summaries report medians of within-round SDK/C# ratios.

All nine cases passed the existing regression checks against main. The median allocation per page was 1,636.5 bytes on main and 1,636.7 bytes after rebasing. The median paired allocation ratio on the rebased SDK was 0.6401, about 36% below hand-written C#.

The matrix runs the revisions in separate processes and flags persistent regressions. Its page batches have 128 observations per reader. They cannot resolve small changes in p99 as precisely as the balanced study. No new claim about the decoder's latency improvement follows from this check.

## Reproduction

From the eval checkout, use Python 3.13 with `sdk` set to the Cohesive checkout. Replay the pinned evidence offline with the following commands.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/page-tail/rebase"
python3.13 -B "$probe/profile_allocations.py" "$root/candidate" --study matrix --baseline "$root/main"
```

To collect new trials with .NET 10 and Docker, run the same comparison from the two published SDK revisions.

```sh
work=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --work "$work/main" --revision b1d4f786d1487406342696a3ba00a581588024a3
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study matrix \
    --work "$work/candidate" --revision 3ed0413ad6d91c86eb999e9d76471406cdd6a9d5 \
    --baseline "$work/main/results"
```
