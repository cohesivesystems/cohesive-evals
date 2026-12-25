# Single-worker checkpoint reader comparison

The 3.5% one-lane loss in the [original sweeps](../README.md) did not recur when we alternated SDKs on adjacent orders. The bounded reader completed **0.4% more orders per active second** and took **0.4% less time per matched order**. Neither difference was consistent across all three trials. The strongest explanation for the original loss is unequal background CPU load. We kept the SDK unchanged.

| Trial | Mean competing CPU | Paired service rate change | Paired order time change | Paired load time change | Parent → bounded p99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [First](first.json.gz) | 9.5% | +1.1% | −1.1% | −1.6% | 603 → 659 ms |
| [Second](second.json.gz) | 7.6% | −1.6% | +1.2% | +0.5% | 511 → 527 ms |
| [Third](third.json.gz) | 1.1% | +1.3% | −1.5% | −1.5% | 490 → 482 ms |
| All 432 pairs | | +0.4% | −0.4% | −0.9% | 572 → 555 ms |

The bounded reader won 11 of 18 equal-work rounds and 233 of 432 matched orders. Comparing batch medians as in the original sweeps, whole-order latency fell 1.3% and cumulative load time fell 1.5%. Total worker CPU during measured orders went from 176.1 to 175.3 seconds. GC pause time went from 2.36 to 2.41 seconds.

**The p99 direction is unstable.** Pooled p99 is the fifth slowest observation per build. Holding out any one trial moves that rank to third and reverses the sign. Without trial one, p99 is 511 → 525 ms. Without either trial two or three, it is 589 → 626 ms. The two worst candidate orders took about 659 ms each. We cannot rule out a smaller tail cost or claim a tail improvement.

## Why the earlier run looked slower

In the [original sweeps](../README.md), the two SDK builds ran minutes apart. The quiet-host gate limits average competing CPU over an entire trial and a rolling six-sample window. A shorter burst can still cover most of a one-lane batch. In the slowest [candidate batch](../repeat/candidate/first.json.gz), sampled competing CPU reached **30.6% and 20.1%** of the Mac during the 13.36 seconds it took to finish 24 orders. The matching [parent batch](../repeat/baseline/first.json.gz) took 8.51 seconds with a 0.4% sample. All five candidate orders setting or exceeding the original p99 came from that batch.

The slowdown affected several parts of the order. Between the prior and slow one-lane batches in that candidate process, median cumulative load time rose from 78 to 126 ms, commit time from 113 to 180 ms and time outside the store and HTTP from 13 to 25 ms. Median HTTP time moved from 43 to 45 ms.

Across all 18 original pairs, the difference in sampled background CPU and the candidate/parent throughput ratio had a Pearson correlation of **−0.90**. The nine largest throughput drops coincided with the nine largest increases in background CPU. The reverse was visible too. In the second repeat trial’s middle round, the parent saw about eight percentage points more competition and the candidate was 11.6% faster. This retrospective association suggests host contention could explain much of the gap. It cannot identify the exact cause of a stall or establish causality.

The [replay](../../../../../../../cohesive_evals/order_recovery_serial.py) brackets each batch without assuming the Mac and Linux share a clock epoch. The worker restart follows a four-second wait after the initial host snapshot, and the last batch ends before the final snapshot. Assuming comparable elapsed clocks, these give an earliest possible end and a latest possible start for each batch. The analysis trims another 250 ms at either end and averages the one or two CPU observations inside both bounds, excluding the dedicated VM. These sparse samples are indicators of competing work. They do not measure time blocked on a CPU. [All 18 pairs](summary.json) remain in the analysis.

## Matched schedule

The [driver](serial.patch) launches two long-lived Linux workers from the [same pins](inputs.json) as the original comparison, parent `43706808` and candidate `9b186974`. The SDK sources are unchanged. Each worker reports its loaded adapter and client hashes. They share PostgreSQL 17.10 and the loopback HTTP ledger. Only one order is admitted at a time. The controller waits for a complete result before submitting the matching order with a distinct, equal-length ID. For each scenario, each build goes first four times per timed round.

Each fresh trial runs a candidate crash after payment and a recovery in a new process, six warmup pairs with terminal replay, then six rounds of 24 pairs. Each round has eight clean payments, eight lost replies and eight confirmed-absent retries. The original shipping checks verify exact effects and attempts, four model-bound activations, three consumed replies and terminal evidence. The replay additionally checks the cross-process monotonic order intervals, build identities, host eligibility and complete ledger. Three trials cover **864 timed orders, 36 warmups and three restarts**. Two [excluded attempts](excluded.json) at trial three exceeded the limits of 10% mean and 15% rolling competing CPU. Their [first](excluded/third-0.json.gz) and [second](excluded/third-1.json.gz) captures are checked separately. No individual latency was removed.

The paired order metric is the median of adjacent candidate/parent duration ratios. Batch latency uses ratios of 24-order medians to match the original analysis. The service rate uses the median of parent/candidate sums of timed durations per round. This excludes controller IPC and idle time between orders, so it measures active service capacity. The original sweep measures sustained batch throughput. Worker CPU and GC pause counters bracket each order outside its stopwatch. CPU can include multiple threads and neither counter is additive with the wall times. The three worker pairs are independent launches. Orders and rounds within one launch share state.

## Reproduction

Run from the eval repository root with Python 3.13.

```sh
probe=benchmarks/order-fulfillment/probes/order-recovery
python3 -m cohesive_evals.order_recovery_serial "$probe"
python3 -m unittest tests.test_order_placement -k order_recovery
```

To collect in the [dedicated guest](../../../../order-placement/README.md), append `--sdk /path/to/cohesive --work /new/scratch/shipping-serial` to the module command. The SDK checkout must contain both commits. The original host analysis uses the checked-in sweeps.
