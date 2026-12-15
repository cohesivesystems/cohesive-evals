# Order Details at 32 clients with direct and forwarded PostgreSQL

**Direct Linux access cut median batch p99 to 1.281 ms and lifted leased throughput to 66,302 requests/s.** With the same Linux applications using a published host port, p99 was 3.151 ms at 18,756 requests/s. The original Mac setup measured 2.272 ms at 28,690 requests/s.

The [independent probes](#independent-stall-probes) found simultaneous database delays on both routes through the host. They found none during the slowest 1% of direct leased reads. Some extreme HTTP waits remained even with the direct route. Use a direct database route for this local benchmark when the goal is to measure the application. Keep the host run for deployments that use forwarded ports.

[Native results](#native-comparison) · [Trial variability](#burst-sensitivity) · [Evidence](#evidence) · [Reproduce](#reproduce)

The [HTTP dispatch follow-up](../dispatch/README.md) traces the pre-middleware delay and tests Kestrel scheduling and server GC separately.

## Native comparison

The uninstrumented runs used [a4818ccf](https://github.com/cohesivesystems/cohesive/commit/a4818ccf6653b967c600a9fcd5bf0a18ae036994) from [Cohesive #686](https://github.com/cohesivesystems/cohesive/pull/686). The conventional reader pools connections. The SDK reader uses the existing unrestricted parallel lease. Both use the same Npgsql version and execute the prepared lookup once per request.

Throughput and the first three percentiles below are medians of 36 batch measurements. Combined p99 is the nearest-rank percentile of all 294,912 durations for that row. No batches were dropped.

| Route | Reader | Requests/s | p50 ms | p95 ms | Batch p99 ms | Combined p99 ms | Over 10 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Host | C# | 27,019 | 1.098 | 1.739 | 2.538 | 6.199 | 1,685 |
| Host | Leased | 28,690 | 1.038 | 1.648 | 2.272 | 10.065 | 3,033 |
| Direct | C# | 63,966 | 0.444 | 0.872 | 1.281 | 1.634 | 216 |
| Direct | Leased | 66,302 | 0.433 | 0.864 | 1.281 | 1.885 | 96 |
| Forwarded | C# | 17,297 | 1.771 | 2.543 | 3.439 | 3.489 | 75 |
| Forwarded | Leased | 18,756 | 1.631 | 2.403 | 3.151 | 3.189 | 1 |

On Linux, direct access delivered **3.53× the leased throughput** of the forwarded route and cut median batch p99 by **59%**. Against the Mac host it delivered **2.31× throughput** and cut median batch p99 by **43.6%**. These compare separately collected treatment medians. A different deployment may have different costs.

### C# comparison

On the direct route, the median of paired leased-to-C# ratios gave **5.6% higher throughput** and **7.1% lower p99**. The leased reader won 22 of 36 p99 comparisons. Both readers had nearly identical median batch p99. The paired statistic compares two adjacent batches before taking the median, so it can differ from the ratio of those medians.

Combining all requests reversed the p99 comparison on the direct route. The lease was **15.3% higher** than C#. The lease also allocated 29.4% more application bytes per request by paired median. The data do not establish that either implementation has a consistently better tail.

### Burst sensitivity

| Leased reader | Trial 1 p99 ms | Trial 2 p99 ms | Trial 3 p99 ms | Over 10 ms by trial |
| --- | ---: | ---: | ---: | --- |
| Host | 2.033 | 2.148 | 12.742 | 0 / 0 / 3,033 |
| Direct | 5.015 | 1.505 | 1.256 | 96 / 0 / 0 |
| Forwarded | 3.151 | 3.171 | 3.250 | 0 / 0 / 1 |

In the [third host trial](native/host/bursts.json) two consecutive leased batches had 707 and 2,296 responses over 10 ms. The next C# batch had 1,591. Those two leased batches alone put over 1% of all leased requests above 10 ms. On [direct Linux](native/direct/bursts.json), 90 of 96 long leased responses came from one batch. The next C# batch had 146. The [forwarded route](native/forwarded/bursts.json) had the highest typical latency and the fewest extreme leased requests. These bursts are clustered, and three trials give little information about their long-run rate.

## Independent stall probes

**The shared stalls followed the published-port route.** Keeping the applications in Linux and changing only the database route brought back simultaneous delays on two otherwise idle databases. On the direct route those overlaps disappeared for both the leased reader and C#. This implicates infrastructure on the forwarding path. The experiment cannot distinguish time in the forwarder, host networking or scheduling along that path.

We reused the [instrumented build](inputs.json) of [7319d238](https://github.com/cohesivesystems/cohesive/commit/7319d23869a4feb7fe058b4ba6a6c6a76c3b6059) and the [earlier diagnostic protocol](../burst/README.md#what-caused-the-bursts). Each of three applications runs synchronous prepared `SELECT 1` probes on a separate thread and connector to its own PostgreSQL instance. One application serves the HTTP workload at a time. The third reader, labelled `limited`, is the earlier 16-handler diagnostic control. Timing headers and probe traffic change the workload. The numbers below describe separate runs and cannot explain individual uninstrumented requests retrospectively.

A match requires at least 1 ms of reader wait overlapping **both** idle queries, each taking at least 2 ms without a recorded process GC pause. The shifted control moves the joint signal by half a batch with wraparound. A group consists of overlapping HTTP requests above 10 ms within one batch. The means are computed only on those requests.

| Reader and route | Over 10 ms | Groups | Mean HTTP | Mean reader wait | Both idle | Shifted |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Leased, host | 501 | 14 | 13.11 ms | 9.74 ms | 415 | 1 |
| Leased, direct | 37 | 3 | 12.36 ms | 0.53 ms | 0 | 0 |
| Leased, forwarded | 458 | 22 | 15.91 ms | 12.25 ms | 296 | 95 |
| C#, host | 569 | 15 | 17.45 ms | 13.82 ms | 433 | 41 |
| C#, direct | 84 | 5 | 16.41 ms | 8.21 ms | 0 | 0 |
| C#, forwarded | 555 | 28 | 14.70 ms | 11.75 ms | 418 | 241 |

The shifted count on forwarded Linux is substantial. Some long waits would overlap slow idle probes by chance. Looking at the entire leased tail at or above each route's p99, the matches were **1,925 of 2,950** on the host (58 shifted), **zero of 2,951** direct (zero shifted) and **1,430 of 2,950** forwarded (333 shifted). Ties at the cutoff are included. A fixed 2 ms threshold is less sensitive to short delays on the faster direct route.

On the [direct route](profile/direct/stages.json), the 37 long leased requests spent a mean **6.63 ms before application middleware**. That includes client scheduling, HTTP and Kestrel dispatch. These requests came from only three groups. The reader wait was a small part of them. The evidence supports keeping the existing SDK policy and measuring the HTTP path next if these bursts matter. It gives no basis for a new SDK scheduling change.

### Rejected diagnostic trial

The [original third direct trial](rejected/third.json.gz) failed the existing allocation check. In batch 30 the `limited` service reported 1,061,735,152 allocated bytes before the batch and 1,024,719,376 afterward. The same PID reported a decrease, which makes that delta unusable. The [test](../order/test_prepared.py) verifies that this is the only failed batch in that sample.

We excluded that entire diagnostic trial and ran a [fresh replacement](profile/direct/third.json.gz) after the rotation, with the same client, applications and workload. The original three direct trials also gave **zero** joint idle matches among the leased tail (0 of 2,950 at p99 and 0 of 5 above 10 ms). The count of long waits changed, illustrating how sensitive that small count is. No performance trial was repeated. The 294,912 requests in the rejected trial are excluded from all reported totals.

## How the comparison works

Each entry uses the same eight-child Order Details request at **32 closed-loop HTTP clients**. A worker waits for a complete response before starting its next request. HTTP stays on loopback in every treatment. Each application has its own fresh native PostgreSQL 17.10 container, the same shuffled fixture and 64 prepared connections.

| Treatment | HTTP client and applications | Application to PostgreSQL |
| --- | --- | --- |
| Host | macOS | Docker Desktop port published on host loopback |
| Direct | One Linux container | Database address on a private Docker bridge |
| Forwarded | Same Linux image and process layout | `host.docker.internal` and the published database port |

Direct versus forwarded keeps the client, application OS, runtime, HTTP path and container layout fixed. Forwarded adds a round trip through the host port. Its difference from direct estimates the cost of **that route**. It cannot be subtracted from the Mac result to price a single forwarding step. Moving the Mac applications to Linux also changes socket handling, CPU scheduling and competition with PostgreSQL inside the VM.

The Mac runs the seeder and independent response checks before measurement. It uses loopback ports for setup, including the first 3,000 warmup requests per application. The [load client](../allocation/Client/Program.cs) then warms the pools and sessions on the measured route. It checks status and exact response bytes on every request. The [verifier](../../../../../cohesive_evals/order_details/load.py) reconciles every timed lookup with the prepared execution counters on the same backend PIDs. No queue limit is active in the performance comparison.

We ran three trials per treatment, rotating their order from direct → forwarded → host to forwarded → host → direct and then host → direct → forwarded. Each trial rotated readers for 12 rounds of 8,192 requests each. Each reader contributed **294,912 requests per treatment**. The six reader/treatment combinations in the performance comparison account for 1,769,472 requests. The diagnostic comparison adds 2,654,208. Each comparison uses a single client DLL across all its trials. All service DLL hashes are checked against the corresponding export.

The [Linux runner](../../../../../cohesive_evals/order_details/placement.py) checks the peer address in `pg_stat_activity` after timing. All 64 connections per database came from the Linux runner's bridge address on direct runs. Zero did on forwarded runs. The instrumented runs include one additional unpooled probe connection per database. The archived samples contain the counts, runtime versions and image digest for each Linux trial.

Host hardware was an 18-core Apple M5 Max with 128 GiB RAM, macOS 27.2.1, arm64. Docker Desktop used Engine 29.9.2 with 18 CPUs and about 7.75 GiB of VM memory. Both environments used .NET SDK 10.0.402 and .NET / ASP.NET Core 10.0.13 on arm64. PostgreSQL used `postgres:17.10-alpine3.24`. The results describe this setup and a fixed number of clients. They do not predict the tail under an independent arrival rate.

## Evidence

[Performance SDK pin](../burst/serial/sdk.json) · [Verified serial builds](../burst/serial/first/prepared.json) · [Instrumented SDK, patches and DLLs](inputs.json) · [Collection and replay](../profile_bursts.py)

| Route | Performance | Diagnostic |
| --- | --- | --- |
| host | [Raw trials](native/host) · [Paired results](native/host/summary.json) · [Combined p99](native/host/sensitivity.json) · [Long waits](native/host/bursts.json) | [Raw trials](profile/host) · [Intervals and groups](profile/host/stages.json) · [Paired results](profile/host/summary.json) |
| direct | [Raw trials](native/direct) · [Paired results](native/direct/summary.json) · [Combined p99](native/direct/sensitivity.json) · [Long waits](native/direct/bursts.json) | [Raw trials](profile/direct) · [Intervals and groups](profile/direct/stages.json) · [Paired results](profile/direct/summary.json) |
| forwarded | [Raw trials](native/forwarded) · [Paired results](native/forwarded/summary.json) · [Combined p99](native/forwarded/sensitivity.json) · [Long waits](native/forwarded/bursts.json) | [Raw trials](profile/forwarded) · [Intervals and groups](profile/forwarded/stages.json) · [Paired results](profile/forwarded/summary.json) |

## Reproduce

From the repository root, replay all saved trials without Docker.

```sh
set -e
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_bursts.py" "$probe/linux" --routes
python3.13 -B "$probe/order/test_prepared.py"
```

For a fresh comparison, use Docker Desktop with `host.docker.internal` access to ports published on host loopback. Set `COHESIVE_SDK` as in [published SDK inputs](../README.md#published-sdk-inputs). This run reused the verified exports from the [burst study](../burst/README.md). The following rebuilds both exports.

```sh
docker pull postgres:17.10-alpine3.24
docker pull mcr.microsoft.com/dotnet/sdk@sha256:747cbade5bfd918a175ac32f8f1d931edec2c7d0d5397a3de72eaef1ac1f66d2
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --queued
python3.13 -B "$probe/profile_bursts.py" "$work/routes" --routes --sdk "$COHESIVE_SDK" --prepared "$work/serial"
```

The runner writes `inputs.json` and reports under `$work/routes/{native,profile}/{host,direct,forwarded}`. Only the reports, manifest and compressed samples are archived. Trial directories, application builds, temporary configuration and logs stay local.
