# Client placement and scheduling at 32 clients

## Capped client follow-up

**Linux at 24,000 requests/s reproduced the regression.** The final reader’s paired HTTP p99 was 4.6% worse than scoped at 23,972 versus 23,967 reads/s. The Mac often missed that cap. At 18,000/s both clients sustained the target within 2% in every batch. Final was 2.4% better on Linux and 0.8% worse on Mac. The fresh uncapped Linux result reversed the earlier regression, so throughput alone cannot explain it. See the [rate checks and stage timings](../paced/README.md).

## Earlier uncapped comparison

**At 32 clients, the final reader’s paired p99 was 3.8% worse than the scoped control on Linux loopback.** All 154 final-reader requests over 10 ms fell in two batches and overlapped gaps in an independent Linux sampler. Moving the client to macOS on the same machine reversed the paired result (5.5% better) but more than halved throughput. These instrumented runs show no reliable p99 improvement.

## What changed

The [same instrumented client](monitor.json) ran either on Linux loopback inside Docker Desktop or on macOS through a port forwarded to host loopback. The service and PostgreSQL 17.10 stayed in Linux with a direct database connection. Both placements share a physical Mac. Moving the client changes the runtime, transport and achieved load together. A separate load machine at matched throughput remains untested.

Each placement has three trials, each with 12 rotated rounds of 8,192 checked responses per service at 32 closed-loop clients. The order was Mac then Linux, Linux then Mac, Mac then Linux. All six trials and 1,769,472 responses are included. All allocation counters passed validation. Instrumentation adds work, so use the [uninstrumented repeat](../README.md) for comparison.

The [inputs](inputs.json) preserve the [principal study](../../README.md#reproduction) SDK graph. Scoped uses `d8af7db6`. Final (`flow`) uses the operation sources at `02fa7e10` for deferred claims and ambient flow. The rest of the graph stays fixed.

## How the tail changed

Paired changes are the median of final/control p99 ratios within each round. Lower is better. The trial columns compare final with scoped.

| Client | Trial 1 | Trial 2 | Trial 3 | All rounds vs scoped | Wins vs scoped | All rounds vs C# |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Linux](linux/summary.json) | +2.6% | +3.3% | +6.2% | +3.8% | 16/36 | −8.1% |
| [Mac](mac/summary.json) | −4.0% | −8.6% | +0.1% | −5.5% | 19/36 | −9.6% |

Pooling the raw requests gives a different answer on Linux. Final had lower pooled p99 than scoped, but its p99.99 nearly doubled. Median throughput and pooled percentiles below come from the [Linux](linux/latency.json) and [Mac](mac/latency.json) trials. The last three columns count requests over 10 ms that overlapped a sampler gap by at least 5 ms.

| Client | Service | Reads/s | p99 ms | p99.99 ms | Over 10 ms | Guest | Host | Both together |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Linux | C# | 53,856 | 1.888 | 14.095 | 67 | 65 | 34 | 32 |
| Linux | Scoped | 57,895 | 2.311 | 10.461 | 43 | 27 | 0 | 0 |
| Linux | Final | 56,277 | 2.096 | 20.715 | 154 | 154 | 82 | 82 |
| Mac | C# | 24,270 | 2.960 | 12.426 | 95 | 61 | 0 | 0 |
| Mac | Scoped | 24,786 | 2.858 | 10.201 | 35 | 22 | 3 | 3 |
| Mac | Final | 25,107 | 2.717 | 9.376 | 23 | 22 | 0 | 0 |

## What the samplers saw

- On [Linux](linux/scheduling.json), trial 2 round 1 accounted for 51 slow final requests and trial 3 round 2 for 103. In the latter batch, 32 requests spanned the same 7.384 ms gap in both samplers. The VM accumulated 55.981 ms of CPU time and 268.717 ms of runnable time over the enclosing 8.418 ms host interval. These are aggregate counters across threads. Linux CPU pressure rose by 8.050 ms over the enclosing 18.030 ms guest interval.
- With the [Mac client](mac/scheduling.json), 22 slow final requests overlapped a guest gap in trial 2 round 10. None of the 23 slow requests matched a host gap. Shifting the gaps by half a batch with wraparound yielded zero matches across all services and placements.
- The guest cgroup recorded no additional quota throttling. No slow final request recorded a GC pause of at least 1 ms on the client during the request or on the server from pipe observation to response start. Earlier server pauses are outside that window.

These observations are consistent with scheduling contention. The VM received CPU during the enclosing interval, but these counters cannot tell which thread waited or rule out a shorter VM pause. C# also saw bursts. The matches describe clustered outliers and cannot explain the entire paired p99 difference or establish the cause of the earlier 51 ms stall.

## Measurement and replay

The [host process](Host.c) samples CPU and runnable time for the Apple VM owning Docker.raw. The [guest process](Guest/Program.cs) samples Linux and cgroup CPU pressure and throttling independently of the client and Kestrel. Both sleep for 1 ms between observations. The [analysis](../../../../../../../../cohesive_evals/order_details/scheduler.py) excludes guest counter collection time and gaps with observer GC. It requires 5 ms of continuous overlap, counting each slow request once per column.

Clock probes bound a constant guest-minus-host offset between guest time minus host receipt and guest time minus host send. Mac HTTP timestamps further constrain it by requiring nonnegative transport times. Intersecting all bounds left intervals 151–219 microseconds wide. Stage attribution uses the midpoint. Cross-clock matches trim half the uncertainty width from both ends of each gap. Client durations use a single clock.

Replay the six compressed trials from the evaluation root and compare the regenerated reports with the saved JSON.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/principal/stalls/scheduler" --study placement
python3.13 -B "$probe/order/test_prepared.py" -k scheduler
```

For collection, first [build the stalls workspace](../README.md#reproduction). Use Docker Desktop on macOS with Apple Virtualization, a visible `~/Library/Containers/com.docker.docker/Data/vms/*/data/Docker.raw`, Linux cgroup v2 pressure counters, `cc`, `lsof`, `pgrep` and .NET 10. Keep the original binaries in place. The command records [sampler hashes](samplers.json) and creates fresh Linux and Mac reports.

```sh
python3.13 -B "$probe/profile_allocations.py" "$work/stalls" --study placement --work "$work/scheduler"
```
