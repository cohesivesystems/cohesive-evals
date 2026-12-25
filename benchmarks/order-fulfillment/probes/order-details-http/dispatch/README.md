# HTTP dispatch and server pauses at 32 clients

**Server garbage collection contributed to slow HTTP entry on direct Linux.** Keeping collections outside timed batches reduced requests taking at least 2 ms to reach middleware from 193 to 29 and lowered paired p99 by 16.1% in a diagnostic control. Removing Kestrel's I/O queues gave no reliable latency benefit in the uninstrumented comparison and cost 3.9% throughput.

Keep the default Kestrel scheduling policy. The GC control moved work outside the timer and reserved a large allocation budget. It cannot be used to claim a production improvement. The next SDK question is which allocations contribute to collections during sustained traffic. The uninstrumented lease allocated 28.8% more bytes per request than C# in this run, but this experiment cannot tell us how much of the pause burden came from that difference.

[Diagnostic intervals](#where-requests-waited) · [GC control](#server-gc-control) · [Native comparison](#kestrel-scheduling-without-timing-hooks) · [Evidence](#evidence) · [Reproduction](#replay-and-collection)

## Where requests waited

The [earlier direct Linux run](../linux/README.md#independent-stall-probes) had three groups of leased requests over 10 ms. The new default lease profile had **none** over 10 ms. We cannot assign a cause retrospectively to the old groups. We can study the same pre-middleware interval in the new runs.

In the [traced scheduling comparison](profile/stages.json), 78 of 294,912 default leased requests took at least 2 ms to reach middleware. For those requests, the average interval broke down as follows.

| Before middleware | Mean time |
| --- | ---: |
| Client start to stream write | 0.033 ms |
| Write to Kestrel input pipe read | 3.845 ms |
| Kernel timing probe | 0.001 ms |
| Pipe sample to first middleware | 0.595 ms |

All 78 writes completed synchronously before the pipe read. The mean remaining interval after the write returned was 3.837 ms. Linux reported the most recently received bytes were already at least 2 ms old in 66 of 78 cases. The delay was predominantly **after arrival, before Kestrel processed the input**. The tap cannot distinguish the socket event loop, worker scheduling and process suspension on its own.

Of those 78 slow entries, 76 occurred in the six batches with a generation 2 collection. **76 also overlapped another request reporting a server GC pause**, compared with zero after shifting the same intervals. C# had 76 of 83 such overlaps (12 shifted). The direct thread-pool control had 44 of 46 (three shifted).

These rare delays explain only part of p99. Across the full 2,950-request leased tail, mean HTTP time was 1.912 ms. Client preparation averaged 0.017 ms, write to pipe 0.526 ms, probe and dispatch 0.094 ms, service 0.716 ms and response delivery 0.558 ms.

## Server GC control

We repeated the traced comparison with **16 Kestrel I/O queues on all three hosts**. One leased host used [a temporary no-GC region](pause.patch) around each batch of 8,192 requests, with a 512 MiB allocation budget. Its otherwise identical peer used normal GC. Each start and end was outside the timed window. All 36 control batches reported zero collections and no server pause deltas. The ordinary lease recorded 318 generation 0, eight generation 1 and six generation 2 collections.

| Leased reader | Slow entries by trial | Total | Overlapping witness | Shifted | Combined HTTP p99 |
| --- | --- | ---: | ---: | ---: | ---: |
| Default | 59 / 92 / 42 | 193 | 105 | 0 | 1.804 ms |
| GC suppressed during timing | 29 / 0 / 0 | 29 | 0 | 0 | 1.506 ms |

The control won 33 of 36 [paired p99 comparisons](pause/summary.json). The three trial medians fell 17.8%, 17.7% and 12.5%. The difference in slow entry counts, 85.0%, is descriptive. Bursts involve multiple requests at once, and the two services were timed in separate batches.

**GC explains part of the delay.** In this repeat, 105 of 193 ordinary slow entries matched another request's server pause interval. The other 88 lacked that signal. The 32 ordinary leased requests above 10 ms had zero recorded server pause time between the socket sample and response start. Suppressing collections still left 29 slow entries. A contribution from other scheduling delays is plausible and remains unmeasured.

The intervention can trigger collection before the timer, changes memory pressure and does not suppress client GC. It is a diagnostic experiment on an instrumented application. Moving collections out of a short timed window cannot eliminate their cost for a long-lived service. No change to [Cohesive #686](https://github.com/cohesivesystems/cohesive/pull/686) is included.

## Kestrel scheduling without timing hooks

We kept both SDK readers on the same parallel lease and changed only Kestrel's I/O queue configuration. The [startup logs](native/queues.json) confirmed 16 queues on both default hosts and zero on the control, which schedules transport work directly on the thread pool. The [configuration change](queue.patch) is confined to disposable benchmark applications.

| Reader | Median requests/s | Batch p50 | Batch p99 | Combined p99 | Over 10 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| C# | 63,266 | 0.456 ms | 1.296 ms | 1.430 ms | 32 |
| Cohesive, default | 69,240 | 0.418 ms | 1.212 ms | 1.403 ms | 32 |
| Cohesive, direct thread pool | 66,997 | 0.432 ms | 1.181 ms | 1.462 ms | 56 |

The table shows medians across 36 batches per reader. Combined p99 uses all 294,912 individual times for each row. The [paired ratios](native/summary.json) compare readers within a round before taking the median, so they can differ from the ratio of table medians.

- Bypassing Kestrel's I/O queues **reduced throughput by 3.9%** and **increased paired p99 by 1.0%**. It won 18 of 36 p99 comparisons. Combined p99 rose 4.2%. The instrumented comparison had suggested a small 2.2% paired p99 improvement that did not survive removal of the timing probes.
- In this rerun the default lease delivered 8.5% more throughput and 7.8% lower paired p99 than C#, winning 24 of 36 p99 comparisons. It allocated 28.8% more application bytes per request. The [previous direct comparison](../linux/README.md#c-comparison) had the opposite combined p99 ordering. The tails varied substantially across trials.

## Evidence

Each comparison includes 884,736 checked responses across three accepted trials. The total is **2,654,208**, including 884,736 without HTTP timing hooks. The reader labels are `conventional` (C#), `leased` (ordinary parallel lease), `threadpool` (Kestrel with zero I/O queues) and `nogc` (temporary server GC suppression).

| Study | Inputs and raw trials | Results |
| --- | --- | --- |
| Traced scheduling | [Manifest](profile/inputs.json) · [Queues](profile/queues.json) · [Trials](profile) | [Stage means and overlap counts](profile/stages.json) · [Paired results](profile/summary.json) |
| Uninstrumented scheduling | [Manifest](native/inputs.json) · [Queues](native/queues.json) · [Trials](native) | [Paired results](native/summary.json) · [Pooled tail](native/sensitivity.json) · [Long requests](native/bursts.json) |
| Traced GC control | [Manifest](pause/inputs.json) · [Queues](pause/queues.json) · [Trials](pause) | [Stages](pause/stages.json) · [Paired results](pause/summary.json) · [Pooled tail](pause/sensitivity.json) |

### Rejected trials and sensitivity

The first native attempt and the second GC-control attempt failed the existing monotonic allocation check on the C# host in batch 35. The same process reported a drop from 920,158,048 to 889,721,464 bytes in the [native sample](excluded/native.json.gz) and from 982,814,672 to 910,787,488 in the [GC sample](excluded/pause.json.gz). The cause of the decreases is unknown. We kept the raw client files, excluded both complete attempts and repeated each on its original binaries. The [regression test](../order/test_prepared.py) reproduces both failures. An earlier client compilation error and missing fixture helper during setup occurred before measurement.

For sensitivity only, substitute the original client durations for their replacements, ignoring the unusable allocation deltas. Compute nearest-rank p99 per batch, divide by the corresponding leased p99 and take the median of 36 rounds. The zero-queue result changes from 1.0% higher to 2.4% lower. Combined p99 stays higher (1.466 vs 1.459 ms). The GC control retains a 13.8% paired p99 reduction, with 44 slow entries against 139. This supports the GC finding and leaves the scheduling result inconclusive.

## What the clocks measure

This follows the [Linux routing comparison](../linux/README.md) on the same Mac and Docker Desktop VM. The HTTP client and Kestrel run together on Linux loopback. Native PostgreSQL 17.10 runs on the private bridge. We used the same shuffled eight-child request, 32 closed-loop clients, 64 prepared connections per service and the [verified SDK export](../burst/serial/sdk.json) at [a4818ccf](https://github.com/cohesivesystems/cohesive/commit/a4818ccf6653b967c600a9fcd5bf0a18ae036994). Startup, fixture expansion, correctness checks, warmup, session setup and counter requests are outside the timed batches.

Each comparison uses three fresh trials of 12 rotated rounds, each with 8,192 requests per reader. Conventional C# pools connections. Both SDK hosts use unrestricted parallel leases with the same DLLs. Only the application entry assembly changes from the serial export. All three hosts have separate databases. The harness checks HTTP status and exact body bytes, SQL execution deltas across stable PostgreSQL backend PIDs, lease call counts, runtime routing and Kestrel configuration.

The archived [client](https://github.com/cohesivesystems/cohesive-evals/blob/bd8ef8e2d66e55c5732e47bc21095b4b8f590097/cross-layer/order-fulfillment/probes/order-details-http/dispatch/client.patch) records the start of each request and the first write to the HTTP/1.1 plaintext stream. Each request must issue exactly one write. The [server tap](https://github.com/cohesivesystems/cohesive-evals/blob/bd8ef8e2d66e55c5732e47bc21095b4b8f590097/cross-layer/order-fulfillment/probes/order-details-http/dispatch/Ingress.cs.in) records the nonempty pipe read visible to Kestrel, completion of the socket query, middleware entry and response start. The client times the entire response. All processes share the Linux monotonic clock. The intervals include any time the corresponding thread spent descheduled.

| Interval | Interpretation |
| --- | --- |
| Client | Before the stream write, including HttpClient and connection acquisition |
| Write to pipe | Socket write, loopback transport and scheduling until Kestrel receives a nonempty input buffer |
| Probe | Sampling the socket clock |
| Dispatch | Pipe sample through HTTP parsing and dispatch to the first middleware, including probe bookkeeping |
| Service | First middleware through response start, including the SDK and database call |
| Delivery | Response start through buffering the complete body on the client |

Two additional clocks help interpret the write-to-pipe interval. We record when a synchronously completed write returned. A server read can occur first, so write duration is never added to the interval. The kernel reports the age of the most recent received data on that connection through [Linux TCP_INFO](https://github.com/torvalds/linux/blob/master/include/uapi/linux/tcp.h). It is [quantized in kernel ticks and reported in milliseconds](https://github.com/torvalds/linux/blob/master/net/ipv4/tcp.c). These are small, non-pipelined GETs. The kernel age corroborates arrival before server processing. It is too coarse to separate every scheduling step.

For each reader, the combined tail includes all requests at or above its own pooled nearest-rank p99. A slow entry means at least 2 ms from client start to middleware, independent of total response time. This threshold focuses on the interval under investigation and was chosen during analysis. We also retain every response over 10 ms. Times are means on those subsets. Requests delayed by a shared pause are correlated.

The GC check uses the change in server-wide pause duration from after the socket sample to response start. A matching slow entry must overlap at least 1 ms of **another** request's measured server interval that recorded at least 1 ms of pause time. The control shifts these witness intervals by half a batch with wraparound. We know their endpoints and cumulative pause deltas, not the exact instant each pause began. The control cannot assign a particular collection to an individual request.

## Replay and collection

The [registry](../../../../../cohesive_evals/order_details/experiments.py) attaches each concurrent comparison to its pinned serial experiment. The [shared collector](../../../../../cohesive_evals/order_details/profiles.py) runs the route and dispatch recipes and decompresses each accepted trial once per replay.

The published samples used the original array layout. Offline replay checks the two superseded files against [SHA-256 digests from the original commit](source-pins.json) and hashes the remaining sources from this checkout. New collections record version 2 in the manifest. The [service](Ingress.cs.in) and [client](client.patch) exchange named JSON fields in the diagnostic header, and the client saves named timing rows. Header serialization and parsing can affect the traced workload. Compare results within a capture protocol. For the original collection code, use [bd8ef8e2](https://github.com/cohesivesystems/cohesive-evals/commit/bd8ef8e2d66e55c5732e47bc21095b4b8f590097).

The raw samples use the same index in `ticks` and `stages`. Each traced row stores request start relative to batch start, the first five intervals in the table, kernel age in ms, pending work items, server and client GC deltas in 100 ns units and synchronous write duration (−1 for pending writes). Other times use the trial's stopwatch frequency. Delivery is the remaining HTTP duration. The [verifier](../../../../../cohesive_evals/order_details/dispatch.py) checks per-worker ordering, stage nesting, operation counts, input hashes and the GC and queue controls.

Replay from the evaluation root without Docker.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_dispatch.py" "$probe/dispatch"
python3.13 -B "$probe/order/test_prepared.py"
```

For a fresh collection, use the [same Docker images](../linux/README.md#reproduce) on Linux arm64 via Docker Desktop and set [COHESIVE_SDK](../README.md#published-sdk-inputs). The published run reused the earlier serial workspace. To rebuild it and run all three comparisons, use

```sh
docker pull postgres:17.10-alpine3.24
docker pull mcr.microsoft.com/dotnet/sdk@sha256:747cbade5bfd918a175ac32f8f1d931edec2c7d0d5397a3de72eaef1ac1f66d2
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --queued
python3.13 -B "$probe/profile_dispatch.py" "$work/dispatch" --prepared "$work/serial"
```

Results are under `$work/dispatch/{profile,native,pause}/results`. Keep the reports, manifests and compressed samples separate from scratch applications, logs and connection settings.

To test only the instrumented launch after preparing the serial services, run the following command. It rebuilds disposable services, checks their observed DLL hashes and named timing rows across three short trials, and verifies the original service binaries are unchanged. The test discards its temporary outputs and makes no performance comparison.

```sh
ORDER_DETAILS_PREPARED="$work/serial" python3.13 -B "$probe/order/test_prepared.py" -k test_dispatch_launches_instrumented_copy
```
