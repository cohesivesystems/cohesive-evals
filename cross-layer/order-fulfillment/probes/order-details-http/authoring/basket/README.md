# Basket p50 with matched readers

**The +22.65% alert did not follow the concise API.** With all three SDK readers in one process, concise p50 differed from the mean of the explicit controls by +0.13% in batches and +0.02% when interleaved. The results support run-to-run variation in the SDK/C# ratio as the explanation for the original alert. We kept [SDK 9d946c1b](https://github.com/cohesivesystems/cohesive/commit/9d946c1b3da236e5c9169c131f31640f816b48d5) unchanged.

The [standalone lookup follow-up](lookup/README.md) isolates the shared gap to C# and repeats this schedule on SDK `2e143580`. The earlier measurements below remain pinned to `9d946c1b`.

The [allocation follow-up](allocation/README.md) measures command reuse on SDK `97a8021f` against the indexed lookup and repeats the same latency comparison.

The [buffered row follow-up](rows/README.md) compares SDK `c053f6c3` with the command-reuse build, including two repeats of the prior binary.

The [integer decoding follow-up](integer/README.md) compares SDK `771ec2ad` with the buffered row build. The concise reader used 12.6% fewer bytes per basket than C# while the p99 gap widened against both controls.

The [matched p99 follow-up](tail/README.md) alternates both builds and compares their adapters directly in one process. The earlier p99 regression did not reproduce.

The [typed nested reader](typed/README.md) keeps integer quantities typed and reuses Boolean values. It allocates about 26% less than hand-written C# for the eight-line basket. The [first implementation](boxing/README.md) and its p99 cost remain available for comparison.

The [latency study](latency/README.md) separates the generated command from reader work on the same typed SDK. With SQL held constant, reading rows took about 1.7 µs longer in both schedules. Shorter SQL improved p50 but showed no p99 gain.

The [asynchronous decoder follow-up](async/README.md) measured 1,890 bytes per basket, 33.7% less than C#. It reduced the extra time spent reading rows by about 0.4 µs. Same-process p50 changed by less than 0.3%, with mixed p99 results.

The [p99 repeat and position swap](variability/README.md) found no reproducible slowdown from the asynchronous decoder. The original short-matrix p99 increase reversed on the same binaries. At 18,432 calls per reader, the candidate's p99 changed by −0.27% batched and −0.56% interleaved.

The [statement study](statement/README.md) separates SQL execution from decoding, then measures shorter intermediate aliases with both SDK builds in the same process.

The [parameter study](parameters/README.md) verifies the compiler and SQL renderer together. Sharing the tenant operand and emitting a fixed join witness reduced interleaved p50 by 0.45% across six reversed pairs. Batched p50 was inconclusive.

The [bounded decoder study](decoder/README.md) locates the main row cost in scalar transfers. The read gap narrowed by 0.19–0.25 µs in separate profiles. Matched p50 and p99 changes stayed within the variation between identical readers.

The [execution study](execute/README.md) isolates task submission, completion and prepared SQL costs. Folding lookup joins while preserving nullable markers reduced interleaved p50 by 0.69% and batched p50 by 0.33%. The p99 changes were smaller than the variation between identical readers.

The [wire projection study](wire/README.md) compares `f553d5ca` with `6340387b`. A direct overflow limit and a narrower result cut matched interleaved p50 by 0.90% and batched p50 by 0.70%. The reader still charges every restored key against the byte limit.

## Reconstructing the alert

| Original capture | SDK median p50 | C# median p50 | Median paired SDK/C# |
| --- | ---: | ---: | ---: |
| [Explicit](../reverse/explicit/summary.json) | 106.70 µs | 88.99 µs | 1.190 |
| [Matched concise](../exact/summary.json) | 76.55 µs | 51.64 µs | 1.460 |

The original gate compares each trial's median within-round SDK/C# ratio with 115% of the explicit control ratio. All three candidate trials exceeded that threshold. The ratio increased 22.65%, although absolute SDK p50 decreased 28.25%. C# p50 decreased 41.98% between these processes. These absolute times are medians of the individual batch p50s. The paired ratios are calculated before aggregation, so dividing the displayed medians gives a different estimate.

The [explicit](../reverse/explicit/definitions.json) and [concise](../exact/definitions.json) readers produce the same query fingerprint, PostgreSQL artifact fingerprint and SQL. Both paths prepare once and then call the same [BasketById](../../matrix/Reads.cs) method. The original alert and both captures are preserved. The timing data cannot identify which host, database or scheduling event caused the baseline to shift.

## Same-process comparison

The [probe](compare.patch) varies only the basket declaration. It prepares two independent explicit readers and one concise reader using the same mappings. It compares their artifacts before measuring and verifies them against the archived explicit basket during replay. The hand-written reader, connection resets, one-connector pool, normal auto-prepare behavior and `o1` basket with eight ordered children are shared. Timing covers the awaited read. The harness checks every result outside the timer.

Six fresh Linux processes cover all six SDK preparation orders. In each process, two warm-up blocks precede 12 measured blocks alternating between contiguous runs of 128 calls per reader and calls interleaved one at a time. Each block uses every permutation of the four readers once with 128 calls per reader per permutation. That gives 3,072 samples per reader per block and **884,736 timed reads**. The initial permutation rotates across processes and blocks.

| Median of within-block p50 ratios | Batched | Interleaved |
| --- | ---: | ---: |
| Concise vs mean of explicit controls | +0.13% | +0.02% |
| Concise vs first explicit | +0.56% | +0.18% |
| Concise vs second explicit | −0.03% | −0.01% |
| Second vs first explicit | 0.00% | +0.17% |
| Concise vs hand-written C# | +27.96% | +35.01% |
| Mean of explicit controls vs C# | +26.96% | +35.35% |

[Raw timings and summary](shared/summary.json) cover 36 balanced blocks per schedule. Blocks in each process are correlated. Across the six processes, the median concise change within each process ranged from −1.27% to +0.87% batched and −0.05% to +0.20% interleaved. These results are specific to serial basket reads on Linux in Docker on macOS, .NET 10.0.13 and PostgreSQL 17.10. They do not prove exact equality. Both declarations still have a basket p50 gap to C# in this fixture. That gap is a separate optimization target.

## Native matrix repeats

We reused the original compiled clients with all 21 managed assembly hashes checked against each arm's archived build. Each capture runs three new clients with fresh databases. We ran concise then explicit, then explicit then concise. The 12 trials cover all nine operations and add **331,776 timed operations**. The matrix uses the original alternating 128-call batches and independent result and rollback checks.

| Capture in time order | SDK p50 (µs) | C# p50 (µs) | Paired p50 ratio | SDK bytes per basket |
| --- | ---: | ---: | ---: | ---: |
| [First concise](first/concise/summary.json) | 101.98 | 74.85 | 1.356 | 5,446.8 |
| [First explicit](first/explicit/summary.json) | 140.11 | 106.65 | 1.300 | 5,447.5 |
| [Second explicit](second/explicit/summary.json) | 136.84 | 112.56 | 1.178 | 5,447.2 |
| [Second concise](second/concise/summary.json) | 115.61 | 90.21 | 1.278 | 5,447.5 |

Both pairs cleared the unchanged regression checks across all nine cases, as did each repeat against its own original build. Relative to the matching explicit run, the basket p50 ratio rose 4.32% in the first pair and 8.49% in the second. In both pairs the concise SDK's absolute p50 was lower and the C# median fell further. Repeating a single binary also moved the ratio. The explicit build changed +9.17% and −1.04% from its archived value. The concise build changed −7.14% and −12.47%. Variation between separate processes is large relative to the within-process differences.

## Replay and collection

From the eval checkout with Python 3.13, verify all archives, the original alert and the order checks.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
root="$probe/authoring"
python3.13 -B "$probe/order/test_prepared.py" -k basket
python3.13 -B "$probe/order/test_prepared.py" -k authoring
python3.13 -B "$probe/profile_allocations.py" "$root/basket/shared" --study basket-p50 --baseline "$root/reverse/explicit"
```

For new runs supply Docker, .NET 10 and a Cohesive checkout in `sdk` containing the published SDK. The shared probe uses the existing pinned reference definition. To repeat the full matrix, first keep the [original collection](../README.md#replay) work directory in `work`. Reuse those freshly built clients and their own result manifests because rebuilds can have different DLL digests.

```sh
out=$(mktemp -d)
python3.13 -B "$probe/profile_allocations.py" "$sdk" --study basket-p50 --baseline "$root/reverse/explicit" --work "$out/shared"
for run in first-concise first-explicit second-explicit second-concise; do
    case "$run" in
        *explicit) build="$work/reference" ;;
        *concise) build="$work/exact" ;;
    esac
    python3.13 -B "$probe/profile_allocations.py" "$build" --study matrix-repeat \
        --baseline "$build/results" --work "$out/$run"
done
```

The repeat command verifies binary identity and fresh trial data. The basket replay tests also run the existing regression checks on each pair and on each repeat against its original build. A diagnostic launch that took the ordinary matrix path before the mode selector was corrected is excluded from these counts.
