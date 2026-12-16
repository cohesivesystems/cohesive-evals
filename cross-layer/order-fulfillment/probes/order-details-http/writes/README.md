# Native PostgreSQL write allocations

**[Typed parameters and equivalent results](result/README.md)** save about 48–72 B per single write in the SDK. When both writers use typed inputs, the gap is about 400 B against token-only C# and 88–89 B when C# retains the same immutable result.

**[Two-row transaction p99](execution/latency/README.md)** was 1.36% above optimized C# in the interleaved crossover. The 7–9% gap did not recur in the native rerun.

**[Mapped write execution](execution/README.md)** reduced the gap to optimized C# from 552 B to about 400 B per single-row write by pooling the private async operation.

**[Insert and optimistic-update p99 follow-up](latency/README.md)** found less than 1% change in both schedules across 24 matched processes. The 168 B saving held.

**[Typed write follow-up](state/README.md)** removes 168 B per row. With command reuse on both sides the remaining single-row gap is about 552 B.

**[Command reuse follow-up](commands/README.md)** reduced SDK allocations by another 38–44%. It includes a second C# control with matching command reuse.

**The write allocation gap to hand-written C# fell from 79–92% to 33–43%.** Cohesive saved about 1,400 bytes per entity and 2,800 per two-row transaction. This closed 54–59% of the excess allocation measured against C#.

[Baseline 6340387b](https://github.com/cohesivesystems/cohesive/commit/6340387b7b33778d89fcbd13352556bb567476ac) · [Candidate cedac8b4](https://github.com/cohesivesystems/cohesive/commit/cedac8b48859e01b509d1eb3a868e68599480a65)

| Write | SDK before, B | SDK after, B | C# after, B | Gap before | Gap after | SDK reduction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Insert | 5,188 | 3,788 | 2,813 | +84.4% | +34.7% | 27.0% |
| Update | 5,148 | 3,748 | 2,774 | +85.7% | +35.1% | 27.2% |
| Two-row transaction | 10,915 | 8,116 | 5,691 | +91.8% | +42.6% | 25.6% |
| Optimistic update | 5,364 | 3,964 | 2,988 | +79.4% | +32.7% | 26.1% |

**[Update p99 follow-up](tail/README.md).** Across 24 matched processes, batched p99 moved +0.79% and interleaved p99 moved −1.49%. Identical copies differed by 5.49% at batched p99. The earlier large increase did not reproduce consistently and the 1,400 B update saving held.

## Native matrix

The table above uses the [baseline](baseline/concise/summary.json) and [candidate](candidate/concise/summary.json) with concise query declarations. Repeating with [explicit declarations before](baseline/explicit/summary.json) and [after](candidate/explicit/summary.json) put the new write gaps at 34.7%, 35.2%, 42.6% and 32.6% respectively. Both variants share [the same write code](../matrix/Writes.cs). Each variant ran in separate processes.

| Latency vs C# in the concise matrix | Before p50 | After p50 | Before p99 | After p99 |
| --- | ---: | ---: | ---: | ---: |
| Insert | −0.46% | −1.56% | +2.77% | −4.54% |
| Update | +5.12% | +0.81% | −2.42% | +3.51% |
| Two-row transaction | +3.13% | +3.67% | +1.39% | −0.62% |
| Optimistic update | +2.57% | +1.87% | +1.77% | −1.64% |

All nine cases passed the existing regression checks. Reads remained 34–64% below C# in allocated bytes. The short latency results vary by process, including a higher update p99 in both declaration variants. SDK tests overlapped parts of the matrix runs on this host. These timings serve as regression checks and do not establish a latency improvement.

The [native matrix](../matrix/README.md) ran .NET 10.0.13 on Linux with PostgreSQL 17.10, one serial client, a one-connection pool, normal resets and auto-prepare. Four matrices × three independent launches × nine cases × 12 paired rounds × 128 calls × two implementations gave **331,776 checked operations**, including 147,456 writes. Six warmup rounds precede measurement. The driver alternates writer order and rotates cases. Byte counts and latency quantiles come from uninstrumented batches. Gaps use medians of 36 within-round SDK/C# ratios. SDK reductions compare the SDK byte medians between revisions.

The insert and update both use upsert, with new IDs and an existing ID respectively. Each transaction updates two rows atomically. The optimistic update supplies the previous `xmin`. Both implementations return a token. Cohesive also constructs a validated snapshot. The fixture checks distinct numeric tokens, all stored rows and versions, and rollback when the second write in a pair has a stale token.

### Reverse-order repeat and update p99

The [candidate repeat](candidate/repeat/summary.json) ran before the [baseline repeat](baseline/repeat/summary.json), using the identical concise binaries and fresh databases after the SDK test suite finished. The offline eval suite ran alongside this repeat. This adds 165,888 operations, for **497,664 total** including 221,184 writes outside of tracing. The allocation results held. Candidate gaps were +34.72% for insert, +35.16% for update, +42.56% for the two-row transaction and +32.63% for optimistic update.

**Update p99 deserves a follow-up.** The median within-round p99 gap widened on all three comparisons. It went from −2.13% to +3.82% on explicit, −2.42% to +3.51% on concise and +0.40% to +11.20% on the repeat. Each batch has 128 observations, so its p99 depends on the second-slowest request. The three individual candidate repeat ratios ranged from −2.7% to +17.2%.

As a sensitivity check after seeing these results, pooling all 1,536 updates per writer within each process and then taking the median of nine process p99 ratios gave +9.20% before and +9.04% after. The individual process gaps range from −74% to +327%. This alternative summary cannot rule out a regression. A larger same-process test rotating both SDK revisions and C# would help distinguish a sustained change from burst timing.

Recompute that sensitivity check from this directory with the eval root on `PYTHONPATH`.

```python
import gzip
import json
from pathlib import Path
from statistics import median
from cohesive_evals.order_details.load import percentile

for build in ("baseline", "candidate"):
    ratios = []
    for variant in ("explicit", "concise", "repeat"):
        for trial in (Path(build) / variant).glob("*.json.gz"):
            samples = {"sdk": [], "csharp": []}
            for row in json.loads(gzip.decompress(trial.read_bytes()))["observations"]:
                if row["name"] == "update":
                    samples[row["reader"]].extend(row["ticks"])
            ratios.append(percentile(samples["sdk"]) / percentile(samples["csharp"]))
    print(build, len(ratios), median(ratios))
```

## Where the bytes went

The extra allocation was almost constant for the three single-row writes (about 2,375 B each). A transaction that maps two rows added about 5,220 B. To separate work common to both implementations from SDK overhead, we ran the [marked writer](profile.patch) for each case and implementation, then used an [independent mapping control](mapping.patch) without PostgreSQL.

### Native allocation profiles

The [baseline](baseline/profile/summary.json) and [candidate](candidate/profile/summary.json) each have eight EventPipe captures. Each fresh process warms up 2,048 writes, resets the table and measures 16,384 more between two markers. Token validation and independent table verification run after the second marker. That gives 262,144 checked write operations outside the timed matrix. The archive contains aggregate allocation sites, sampled weights and process counters. The replay checks that sample weights cover the counter within 5%. All 16 were within 0.8%.

| Sampled model allocation in B/call | Before | After |
| --- | ---: | ---: |
| Insert | 1,757 | 501 |
| Update | 2,005 | 410 |
| Two-row transaction | 3,852 | 1,022 |
| Optimistic update | 1,808 | 534 |

The sampled group counts methods declared under `Cohesive.Model` or `Cohesive.Transitions.Model`. C# had zero samples there. For example, on the [original update](baseline/profile/update-sdk.json) the CLR property map accounted for about 560 B, normalizing its fields for another 319 B and building validation strings for 345 B. None of those sites appeared in the [new update](candidate/profile/update-sdk.json). Npgsql parameters also accounted for substantial allocations on both sides. A tick samples roughly 100 KiB of intervening traffic, so these weights cannot establish exact object sizes or a full attribution of the remaining gap.

### Synchronous isolation

Separate Linux clients run the same stock definition without opening a connection. Each loop warms up 2,048 calls before using the current thread’s allocation counter over 16,384 calls. Typed and canonical snapshots must agree before measurement. The input object and preprojected fields are prepared outside the measured loops.

| Independent control, B/call | [Before](baseline/profile/mapping.json) | [After](candidate/profile/mapping.json) |
| --- | ---: | ---: |
| Project CLR object to generic property map | 600 | 600 |
| Construct state from preprojected fields | 936 | 752 |
| Construct state from typed object | 1,536 | 320 |
| Revalidate snapshot and create state wrapper | 360 | 168 |
| Validate only the observation | 304 | 112 |

**Typed state construction was the biggest cost.** It accounted for about 65% of the original single-row gap. The first two controls explain its old cost and overlap with it. The old repository used the third and fourth paths, totaling 1,896 B. The new repository uses the third and fifth, totaling 432 B. These isolated controls predict 1,464 B saved per row. The end-to-end saving was about 1,400 B. The controls exclude other work such as reading fields to bind parameters, async state machines and returning the repository result.

## Implementation and limits

[SDK cedac8b4](https://github.com/cohesivesystems/cohesive/commit/cedac8b48859e01b509d1eb3a868e68599480a65) reuses the existing compiled CLR projection for complete scalar records without computed fields. Previously each `Stock("a", "local", 123)` became a sorted property map and then a second dictionary before reaching PostgreSQL. The new path writes each value into a fresh array owned by the snapshot. It reads getters once, validates in canonical field-name order and formats type errors only on failure.

The projection is cached per entity definition and runtime type. Partial shapes, computed fields, custom JSON conversions and platforms without dynamic code keep the general mapping path. PostgreSQL revalidates the observation directly, avoiding an unused state and lineage. The public API, persisted shape, SQL, identity and partition checks, concurrency fences and transaction boundaries are unchanged.

These measurements cover warmed-up scalar writes. They exclude the cost of compiling a projection on first use. More complex records can still incur the cost of generic mapping. Per-call command parameters, asynchronous repository calls and batch bookkeeping remain candidates for further profiling.

## Replay and collection

From the eval repository root, replay both revisions, both authoring variants, the profiles and cross-revision budgets offline with Python 3.13.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_profiles
```

For a fresh run set `sdk` to a local Cohesive clone containing both commits. Docker and .NET 10 are required. Keep the new data in the external work directory. Each profile runs in a separate process from the matrix.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
for build in baseline candidate; do
    dir="$work/$build"
    mkdir "$dir"
    if [ "$build" = baseline ]; then
        revision=6340387b7b33778d89fcbd13352556bb567476ac
        set --
    else
        revision=cedac8b48859e01b509d1eb3a868e68599480a65
        set -- --baseline "$work/baseline/explicit/results"
    fi
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" "$@" --work "$dir/explicit"
    base="$dir/explicit/results"
    python3.13 -B "$profile" "$sdk" --study authoring --baseline "$base" --work "$dir/concise"
    python3.13 -B "$profile" "$sdk" --study writes --baseline "$base" --work "$dir/profile"
done
for build in candidate baseline; do
    dir="$work/$build"
    python3.13 -B "$profile" "$dir/concise" --study matrix-repeat --baseline "$dir/concise/results" --work "$dir/repeat"
done
```

The first diagnostic captured the SDK writer first on the baseline. The integrated collector runs C# first. Each writer gets its own fresh process and database. The baseline mapping control was rebuilt separately to add direct observation validation. Early setup attempts failed during patch application and SDK reference resolution, before measurement. All completed native matrix trials and marked writer captures are included.
