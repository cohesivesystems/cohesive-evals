# PostgreSQL entity writes with reusable commands

**[Typed write follow-up](../state/README.md)** removes 168 B per row. With command reuse on both sides the remaining single-row gap is about 552 B.

[SDK #886](https://github.com/cohesivesystems/cohesive/pull/886) cut Cohesive write allocations by **38–44%**. The largest saving came from reusing the command and its parameters. Removing a forwarding async state machine also saved about 240 B per row.

**The C# comparison depends on command lifetime.** Cohesive now allocates 12–26% less than the [original C# writer](../../matrix/Writes.cs), which creates a command on every call. When [C# also reuses commands](reuse.patch), Cohesive allocates 48–61% more. Both keep the usual connection checkout, disposal and pool resets.

## What changed

The first three columns are median managed bytes per operation in the explicit matrix. The transaction contains two writes. The final two columns compare SDK and original C# bytes using median within-round ratios.

| Operation | [Merged](baseline/explicit/summary.json) | [Direct forwarding](forward/explicit/summary.json) | [Reuse](candidate/explicit/summary.json) | Original C# at final revision | Gap before | Gap after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Insert | 3,786 | 3,546 | 2,218 | 2,809 | +34.7% | −21.1% |
| Update | 3,747 | 3,507 | 2,177 | 2,769 | +35.2% | −21.4% |
| Two-row transaction | 8,160 | 7,678 | 5,020 | 5,735 | +42.3% | −12.5% |
| Optimistic update | 3,963 | 3,721 | 2,201 | 2,985 | +32.7% | −26.3% |

- [Merged SDK f319796e](https://github.com/cohesivesystems/cohesive/commit/f319796e3fe73943024d0c4be09309503eaf1a6a) reproduced the previous allocation gap. The [update trace](baseline/profile/update-sdk.json) attributed about 768 B per call to Npgsql parameters and 299 B to the suspended `UpsertCore` state machine. The [C# trace](baseline/profile/update-csharp.json) also showed substantial parameter creation.
- [ed3d6d2a](https://github.com/cohesivesystems/cohesive/commit/ed3d6d2aa38d637cb1168ec9d93db17228f6bc6b) returns the mapped write task directly. Only the path opening a history transaction needs to await its commit and disposal.
- [45f9d476](https://github.com/cohesivesystems/cohesive/commit/45f9d476e848678c4d368b819ac77675770bd6b5) additionally keeps one spare per repository write template. This saved another 1,330 B per update. No command or parameter allocations appeared in the [candidate update samples](candidate/profile/update-sdk.json). These are weighted EventPipe samples. The table uses independent uninstrumented counters.

The [baseline](baseline/concise/summary.json) and [candidate](candidate/concise/summary.json) concise clients repeated the four final allocation ratios to within 0.1 percentage point of the explicit clients. The two declaration styles change read queries and share the same writes.

## Matched command lifetime

The [matched matrix](matched/summary.json) replaces only the client DLL. The [candidate](candidate/explicit/inputs.json) and [control](matched/inputs.json) use byte-identical SDK and Npgsql assemblies. Both writers reuse one detached command per hot template, clear inputs on return and discard failed commands. Both return an xmin token. The repository also constructs and validates state and returns snapshots.

| Operation | SDK B | C# B | SDK byte gap | SDK p50 gap | SDK p99 gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Insert | 2,217 | 1,498 | +48.0% | +0.93% | −1.68% |
| Update | 2,178 | 1,459 | +49.4% | +0.11% | +0.31% |
| Two-row transaction | 5,024 | 3,115 | +61.2% | +1.26% | +4.29% |
| Optimistic update | 2,202 | 1,483 | +48.5% | +0.12% | +0.91% |

The remaining difference is about **719 B for one row** and **1,910 B for two rows in a transaction**. The [synchronous control](candidate/profile/summary.json) measured 320 B for typed state construction and 112 B for observation validation in separate loops. The next investigation should measure these costs inside the write and isolate the additional batch overhead. The isolated loops alone cannot explain the entire gap.

## Method and limits

Six matrices × three fresh Linux launches × nine operations × 12 paired rounds × 128 calls × two writers gave **497,664 checked operations**, including **221,184 writes**. Six warmup rounds preceded measurement. The [fixture](../../matrix/Program.cs) alternates writer order and rotates cases on .NET 10.0.13 and PostgreSQL 17.10. It uses one serial client, a one-connection pool and auto-prepare. The fixture checks persisted values, versions, returned tokens and atomic rollback with a stale second fence. All completed matrix trials are included. The first attempt to build the matched client through a linked SDK failed before timing. The final setup compiles against the archived client dependencies.

All nine original cases passed the cross-revision regression checks. With the original C# writer, candidate update p99 was −1.40% in the explicit matrix and +0.08% in the concise matrix. Insert p99 varied from −12.38% to +8.54%. Short batches make p99 sensitive to individual requests. These measurements support the allocation result. They do not establish a tail-latency improvement or predict savings under concurrent load, where overlapping operations may need more commands.

The [baseline](baseline/profile/summary.json) and [candidate](candidate/profile/summary.json) profiles each contain eight separate 16,384-call captures and a synchronous mapping control. Traced calls are excluded from the matrix totals.

## Reproduction

From the eval repository root, replay the matrices, input hashes, profiles, matched dependency check and regression budgets offline.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/order/test_prepared.py" -k write_commands
```

For collection, set `sdk` to a local Cohesive clone with all three SDK commits. Use Docker, .NET 10 and Python 3.13. Keep the original explicit build for the matched client.

```bash
set -eu
work=$(mktemp -d)
profile="$probe/profile_allocations.py"
for build in baseline forward candidate; do
    case "$build" in
        baseline) revision=f319796e3fe73943024d0c4be09309503eaf1a6a ;;
        forward) revision=ed3d6d2aa38d637cb1168ec9d93db17228f6bc6b ;;
        candidate) revision=45f9d476e848678c4d368b819ac77675770bd6b5 ;;
    esac
    dir="$work/$build"
    mkdir "$dir"
    python3.13 -B "$profile" "$sdk" --study matrix --revision "$revision" --work "$dir/explicit"
    if [ "$build" != forward ]; then
        python3.13 -B "$profile" "$sdk" --study writes --baseline "$dir/explicit/results" --work "$dir/profile"
        python3.13 -B "$profile" "$sdk" --study authoring --baseline "$dir/explicit/results" --work "$dir/concise"
    fi
done
dir="$work/candidate/explicit"
python3.13 -B "$profile" "$dir" --study write-reuse --baseline "$dir/results" --work "$work/matched"
```
