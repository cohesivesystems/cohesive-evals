# Investigating simultaneous stalls at 32 clients

## Capped client follow-up

**Linux at 24,000 requests/s reproduced the regression.** The final reader’s paired HTTP p99 was 4.6% worse than scoped at 23,972 versus 23,967 reads/s. The Mac often missed that cap. At 18,000/s both clients sustained the target within 2% in every batch. Final was 2.4% better on Linux and 0.8% worse on Mac. The fresh uncapped Linux result reversed the earlier regression, so throughput alone cannot explain it. See the [rate checks and stage timings](paced/README.md).

## Client placement and scheduling

**At 32 clients, the final reader’s paired p99 was 3.8% worse than the scoped control on Linux loopback.** All 154 final-reader requests over 10 ms fell in two batches and overlapped gaps in an independent Linux sampler. Moving the client to macOS on the same machine reversed the paired result (5.5% better) but more than halved throughput. These instrumented runs show no reliable p99 improvement. See the [six trials and scheduling evidence](scheduler/README.md).

## Earlier repeat

**The 51 ms stall did not recur in three fresh trials.** At 32 clients, pooled p99 was 1.216 ms for the scoped control and 1.130 ms for the final reader. Across all five earlier attempts, including two with invalid allocation counters, pooled p99 went the other way, from 2.918 to 3.502 ms. The tail is sensitive to bursts. The allocation result is more consistent.

## What changed in the comparison

The [original comparison](../README.md) excluded two complete attempts because one cumulative allocation counter went backwards in each. I previously highlighted the 8.3% reduction in paired p99 without giving enough weight to how sensitive pooled latency was to those exclusions.

| Trials | Scoped pooled p99 | Final pooled p99 | Paired p99 change | Requests over 10 ms, scoped / final |
| --- | ---: | ---: | ---: | ---: |
| Original three | 1.866 ms | 1.604 ms | −8.3% | 113 / 211 |
| All five earlier attempts | 2.918 ms | 3.502 ms | −4.9% | 451 / 600 |
| Three fresh trials | 1.216 ms | 1.130 ms | −6.1% | 0 / 1 |

[Pooled p99](latency.json) ranks all individual durations. [Paired p99](summary.json) takes a median of ratios between p99s within the same round. A few bad rounds affect the pooled result more. The [historical sensitivity check](historical.json) includes both [scoped](../rejected/second.json.gz) and [C#](../rejected/second-2.json.gz) counter failures. Those two files contain client observations, pool snapshots and session counts. They lack the launcher’s binary, body and route attestations. The five-attempt result is supplementary and carries less provenance than the fresh comparison.

The [shared harness](../../../../../../../cohesive_evals/order_details/load.py) now preserves native measurements and launcher metadata when an allocation counter fails. Timing, body, process identity, execution counts, schedule and route checks still apply. It flags the offending trial, batch and host and withholds byte comparisons at that concurrency for every host. Allocation traces still require a valid counter to verify coverage. No latency samples are removed for GC, outliers or heartbeat gaps.

## Fresh uninstrumented run

The [first](repeat/first.json.gz), [second](repeat/second.json.gz) and [third](repeat/third.json.gz) trials ran once each, with no exclusions or replacements. All four hosts used the same binaries as the original comparison, including the original load client. Each ran 12 rotated batches of 8,192 checked responses per trial, for 294,912 per host and 1,179,648 total.

| Host | Pooled p99 | p99.9 | p99.99 | Over 10 ms |
| --- | ---: | ---: | ---: | ---: |
| C# | 1.351 ms | 2.060 ms | 4.001 ms | 0 |
| Scoped | 1.216 ms | 1.827 ms | 5.877 ms | 0 |
| Deferred claims | 1.160 ms | 1.850 ms | 5.578 ms | 0 |
| Final | 1.130 ms | 1.763 ms | 5.192 ms | 1 |

The final reader had lower p99 than the scoped host in 28 of 36 rounds. Paired allocations fell 3.9% in this run, winning 35 of 36 rounds. The original p99.99 regression from 16.38 ms to 50.89 ms did not reproduce. One 32-request pause can determine p99.99 in a sample of this size. These data cannot establish a reliable improvement in rare stalls.

## What happened during the bursts

In the [original third trial](../native/third.json.gz), round 3, each final-reader worker recorded a request lasting 50.79–51.16 ms. The [client](../../Client/Program.cs) stores durations in strided slots, one sequential stream per worker. For each worker the latest possible start of its longest call is the batch end minus that call and all later durations. The earliest possible finish is the sum of durations through that call. Across all 32 workers those bounds give at least **44.69 ms of simultaneous waiting**. A generation 2 collection occurred during the batch. Its timing and duration are unknown.

In a separate instrumented run, 1,186 of 1,742 final-reader requests over 10 ms overlapped a gap of at least 5 ms in both client and server timing threads with no recorded GC pause in either gap. Moving the gaps by half a batch gave 164 matches. All 32 workers waited together during such gaps on C#, scoped and final hosts. This points to shared scheduling delays. The original run lacks the timestamps needed to assign that specific stall to GC, host scheduling or a VM pause.

| Instrumented host | Over 10 ms | Overlap both | Shifted match | Longest shared gap with all 32 waiting |
| --- | ---: | ---: | ---: | ---: |
| C# | 1,265 | 1,010 | 447 | 12.01 ms |
| Scoped | 723 | 576 | 141 | 11.84 ms |
| Final | 1,742 | 1,186 | 164 | 5.94 ms |

The [per-batch report](heartbeat.json) uses the [first](ingress/first.json.gz), [second](ingress/second.json.gz) and [third](ingress/third.json.gz) instrumented trials, totaling 884,736 checked requests. Each process samples a common Linux monotonic clock and its GC pause counter on a [dedicated thread](Heartbeat.cs.in) sleeping for 1 ms between samples. The [client](client.patch) records batch origin and per-request stages. The [server](server.patch) returns samples outside the timed loop. The [analysis](../../../../../../../cohesive_evals/order_details/tails.py) intersects adjacent sampling gaps where neither pause counter advanced. A match requires at least 5 ms of a single shared gap inside the request. The control shifts the same windows by half the batch, wrapping at the boundary. The all-worker column requires 32 requests longer than 10 ms to span the entire shared gap.

The [instrumented summary](ingress-summary.json) flags batch 19 of the second trial. The final reader’s allocation counter fell from 748,077,272 to 724,850,976 bytes. All timing records remain in the report and allocation ratios are withheld. The three fresh uninstrumented trials had valid counters throughout.

The 5 ms threshold was chosen during investigation. Timing hooks add work and allocations. Slow requests cluster, so individual matches are correlated. The last two instrumented trials were especially noisy, and these timings are excluded from the clean performance comparison. Delayed independent threads suggest a disturbance affecting multiple processes. They cannot separate VM scheduling, CPU contention and timer delays. The follow-up above samples both systems. An independent load machine remains untested.

## Reproduction

[Monitor hashes](monitor.json) and [principal inputs](inputs.json) pin the diagnostic sources, executable hashes and request-context revisions. From the evaluation root, replay the evidence offline.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/principal/stalls" --study stalls
python3.13 -B "$probe/order/test_prepared.py" -k stall -k heartbeat -k worker_overlap -k latency_survives
```

For a fresh collection, first build the [principal workspace](../README.md#reproduction). Keep that workspace and its SDK tree in place. Use the same Linux and PostgreSQL images. The following command instruments separate copies of the services and then runs the unmodified client and hosts from the principal workspace.

```sh
python3.13 -B "$probe/profile_allocations.py" "$work/principal" --study stalls --work "$work/stalls"
```
