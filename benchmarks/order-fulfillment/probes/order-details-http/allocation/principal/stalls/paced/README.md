# Capping the Order Details client at 32 workers

**Linux at 24,000 requests/s reproduced the regression.** The final reader’s paired HTTP p99 was 4.6% worse than scoped at 23,972 versus 23,967 reads/s. The Mac often missed that cap. At 18,000/s both clients sustained the target within 2% in every batch. Final was 2.4% better on Linux and 0.8% worse on Mac. The fresh uncapped Linux result reversed the earlier regression, so throughput alone cannot explain it.

## Paired HTTP latency

Slashed values show **scoped / final**. Throughput is the median batch rate. Each comparison uses the median of within-round ratios of batch p99, with lower latency winning. Trial columns and wins compare final with scoped. The last column compares final with conventional C#.

| Client | Achieved reads/s | Trial 1 | Trial 2 | Trial 3 | Paired p99 | Wins | vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [Linux uncapped](linux/summary.json) | 56,738 / 56,662 | −6.0% | −1.6% | −5.2% | −4.4% | 22/36 | −12.1% |
| [Mac uncapped](mac/summary.json) | 23,775 / 23,506 | +9.9% | −4.4% | −8.9% | −2.6% | 19/36 | −12.7% |
| [Linux 24k](linux-capped/summary.json) | 23,967 / 23,972 | +4.3% | −1.7% | +13.5% | +4.6% | 15/36 | −16.0% |
| [Mac 24k](mac-capped/summary.json) | 23,256 / 23,140 | +3.6% | +11.5% | +16.7% | +12.3% | 14/36 | −4.7% |
| [Linux 18k](linux-18k/summary.json) | 17,992 / 17,993 | −4.8% | −0.3% | −5.4% | −2.4% | 22/36 | −15.4% |
| [Mac 18k](mac-18k/summary.json) | 17,933 / 17,930 | +7.4% | −5.2% | −7.9% | +0.8% | 17/36 | −7.2% |

The [previous uncapped Linux result](../scheduler/README.md) was +3.8% versus scoped. This repeat measured −4.4% at similar throughput and with the same services. The 24k cap increased the relative gap, even as the final reader’s own median batch p99 fell from 1.461 to 1.418 ms. Scoped fell further, from 1.629 to 1.360 ms. These are instrumented comparisons with three trials each. The cap changes arrival timing and client CPU demand along with throughput.

## Did the clients keep up?

Each service has 36 batches. The second column counts batches within 2% of target for each reader. In-flight counts and start delays are medians of batch statistics. The final column compares scheduled-to-completion p99 including start delays.

| Client | Batches within 2% | Mean in flight | Start delay p99, ms | Scheduled p99 change |
| --- | ---: | ---: | ---: | ---: |
| [Linux 24k](linux-capped/pacing.json) | 35 / 36 | 8.3 / 8.8 | 0.369 / 0.446 | +8.9% |
| [Mac 24k](mac-capped/pacing.json) | 14 / 8 | 30.7 / 31.0 | 11.024 / 13.414 | +31.2% |
| [Linux 18k](linux-18k/pacing.json) | 36 / 36 | 5.0 / 4.9 | 0.109 / 0.125 | −3.3% |
| [Mac 18k](mac-18k/pacing.json) | 36 / 36 | 18.9 / 18.8 | 3.608 / 3.218 | −16.2% |

At 24k, both readers were within 2% in 35 Linux rounds. Restricting to those rounds gives +5.2% paired HTTP p99. Only three Mac rounds met the same condition for both readers, so 24k is a poor cross-platform match. The primary comparisons retain every round. Achieved throughput depends on the outcome, and filtering on it can bias a result.

At 18k all 216 batches, including C#, hit the tolerance. The Mac still had nearly four times as many HTTP requests in flight. Client placement changes the runtime and adds Docker port forwarding. These local measurements do not isolate a change in the SDK.

## Where the Linux gap showed up

For an exploratory [stage comparison at 24k](linux-capped/near-p99.json), rank each batch by total HTTP time. Take the 82 requests between the 98.5th and 99.5th percentiles and average each stage over those same requests. Then take the median of the 36 paired differences in each mean.

- The final reader spent 28 µs longer from the client write to Kestrel’s pipe observation and 46 µs longer from response start to client completion. That last interval includes response writing, transport and client scheduling.
- Middleware entry to response start changed by −0.8 µs. The near-p99 total changed by +45 µs. Medians of individual stage differences do not add to the median total.
- In the [18k comparison](linux-18k/near-p99.json) the write-to-pipe difference reversed to −34 µs. The counters cannot isolate the cause of a wait within these stages. The service interval provides little evidence of an SDK slowdown at 24k.

## Pooled latency and rare stalls

Pooling answers how long individual requests waited across all trials. It can move in the opposite direction from the paired estimate. At 24k on Linux, the final reader had worse p99 but fewer requests over 10 ms. In the [scheduler samples](linux-capped/scheduling.json) none of its 32 long requests matched a guest gap of at least 5 ms, compared with 110 of 112 for scoped. These rare stalls are a separate signal from the regression near p99.

| Client | Pooled p99, ms | Pooled p99.99, ms | Over 10 ms |
| --- | ---: | ---: | ---: |
| [Linux uncapped](linux/latency.json) | 1.700 / 1.630 | 14.973 / 6.766 | 64 / 0 |
| [Mac uncapped](mac/latency.json) | 3.435 / 3.380 | 85.161 / 24.028 | 427 / 453 |
| [Linux 24k](linux-capped/latency.json) | 1.649 / 1.684 | 47.727 / 20.833 | 112 / 32 |
| [Mac 24k](mac-capped/latency.json) | 3.179 / 4.626 | 34.266 / 31.840 | 285 / 618 |
| [Linux 18k](linux-18k/latency.json) | 0.997 / 1.027 | 2.702 / 3.085 | 0 / 0 |
| [Mac 18k](mac-18k/latency.json) | 2.631 / 2.580 | 8.149 / 8.231 | 0 / 0 |

## How to read the comparison

The [earlier Mac medians](../scheduler/README.md) were 24,270–25,107 responses/s. I chose 24,000/s before collection. The first capped Mac trial missed that target in most batches. I added a second block at 18,000/s to leave headroom on both routes. All trials count, including missed targets. The host also ran local development and verification tasks during collection, so it was not isolated from background work. The lower rate is a follow-up chosen after seeing the first block start.

One [client build](samplers.json) ran on Linux loopback and on macOS through a Docker loopback port. Both routes share a physical Mac. The same [instrumented services](monitor.json) and PostgreSQL 17.10 stayed in Linux. The [SDK inputs](inputs.json) vary only the operation sources on the [fixed graph](../../README.md#reproduction). Scoped uses `d8af7db6`, final (`flow`) uses `02fa7e10` and conventional C# supplies a separate reference.

The first block alternated Linux capped, Mac capped, Mac unrestricted and Linux unrestricted. The second alternated Linux and Mac at the lower rate. Each block ran three times, reversing order for the middle trial. Each trial rotated the three services for 12 rounds with 8,192 checked responses per service per round. The 18 trials cover 5,308,416 timed responses. Pool setup, full-concurrency warmup and verification are outside timing.

The [pacing change](client.patch) keeps 32 workers. Each waits for its previous response and then for a slot from a single dedicated thread. Slot `i` becomes eligible at the batch origin plus `i / rate` seconds. The thread spins between deadlines to avoid millisecond timer rounding. Late slots queue and can be issued close together when workers recover. This caps cumulative arrivals from the batch origin and allows short catch-up bursts. The extra thread consumes CPU. Unrestricted controls use the same executable with pacing disabled.

HTTP p99 runs from the start of the client call to receipt of the full response. Scheduled p99 starts at the slot deadline, including late starts and queueing. The [replay](../../../../../../../../cohesive_evals/order_details/scheduler.py) checks that each slot was used once, with no early starts. It measures achieved throughput over the entire batch, including pacing and drain time. Mean requests in flight equals the sum of HTTP durations divided by batch duration. A rate match does not equalize concurrent work, packet timing or transport cost.

## Reproduction

From the evaluation root, replay the compressed trials and check all reports.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/principal/stalls/paced" --study paced
python3.13 -B "$probe/order/test_prepared.py" -k paced
```

For new measurements use the [same Docker Desktop setup and samplers](../scheduler/README.md#measurement-and-replay). First [prepare the heartbeat workspace](../README.md#reproduction). Leave its services in place.

```sh
python3.13 -B "$probe/profile_allocations.py" "$work/stalls" --study paced --work "$work/paced"
```
