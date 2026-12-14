# Anonymous claims and ambient flow at 32 clients

**The allocation gap to C# narrowed from 7.2% to 3.4% in this rerun.** Deferring unused anonymous claims saved 2.5% against the scoped reader in 36 of 36 paired rounds. Keeping the built-in ambient token in the async frame saved another 0.9% against deferred claims alone in 29 of 36 rounds. Together they cut allocations 3.6% and won all 36 rounds.

## Tail latency at 32 clients

**The 51 ms stall did not recur in three fresh trials.** At 32 clients, pooled p99 was 1.216 ms for the scoped control and 1.130 ms for the final reader. Across all five earlier attempts, including two with invalid allocation counters, pooled p99 went the other way, from 2.918 to 3.502 ms. The tail is sensitive to bursts. The allocation result is more consistent. See the [counter exclusions, repeat and shared stalls](stalls/README.md).

## What the request pays for

A [current-thread diagnostic](diagnostic.md) measured 272 bytes for the first read of an absent HTTP user and zero on a second read. With one active tracing activity the built-in public push and dispose cost 160 bytes for an outer operation and 48 for a nested one. Those results guided two independent changes on top of [request-scoped binding](../scope/README.md).

1. [Deferred claims](https://github.com/cohesivesystems/cohesive/commit/5dd18acd9deec136ddb1db3208b1cf9999a8d4b6) share an anonymous snapshot between the operation and the HTTP authentication feature. This path requires a default HTTP context with no existing authentication feature, the built-in factory and a single fixed-identity enricher. First access creates a request-local principal with one empty identity. A later sign-in replaces the HTTP user and leaves the captured operation unchanged. A host with an existing authentication feature or a custom enrichment chain keeps eager capture. The GET here does not observe the anonymous user. An endpoint reading it still pays to materialize the claims.
2. [Ambient flow](https://github.com/cohesivesystems/cohesive/commit/02fa7e101f09b225831c0f3c2981f85d1b910620) keeps the built-in scope token in the middleware’s async state machine. Entering the scope still sets async state. Disposal still restores the previous operation after the handler completes or throws. Custom scope factories and public `Push` callers keep the disposable interface.

The [ASP.NET tests](https://github.com/cohesivesystems/cohesive/blob/02fa7e101f09b225831c0f3c2981f85d1b910620/src/Cohesive.Tests/Api/FixedRequestIdentityTests.cs) exercise concurrent access, record copies, sign-in, existing authentication, exception cleanup and custom scopes. [Core tests](https://github.com/cohesivesystems/cohesive/blob/02fa7e101f09b225831c0f3c2981f85d1b910620/src/Cohesive.Tests/Prelude/OperationContextTests.cs) cover deferred materialization and nested restoration. No mutable claims or request objects are shared between requests.

## Native comparison

Each of three untraced Linux trials rotated four services through 12 rounds of 8,192 requests each. The client checked the eight-child response body for **1,179,648 timed requests** at 32 closed-loop clients. All three SDK services used direct request-scope registration, the same application DLL, fixed identity, authorization, command reuse, SQL and PostgreSQL 17.10 fixture. The [registration patch](registration.patch) changes one service registration for all three.

| Host | Operation sources | B/read | Reads/s | p50 µs | p99 µs | Pooled p99 µs |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `conventional` | C# | 6,491 | 57,534 | 466 | 1,714 | 1,868 |
| `scoped` | d8af7db6 | 6,941 | 61,478 | 452 | 1,569 | 1,866 |
| `deferred` | 5dd18acd | 6,763 | 59,018 | 457 | 1,571 | 1,757 |
| `flow` | 02fa7e10 | 6,710 | 61,818 | 450 | 1,385 | 1,604 |

[Service metrics](native/summary.json) are medians across 36 batches per host. [Pooled p99](native/sensitivity.json) uses all 294,912 timed requests per host. The comparisons below take the median of within-round ratios. These can differ from ratios of medians. Wins count rounds with a lower value for allocations or latency and a higher value for throughput.

| Comparison | Metric | Paired change | Wins | Three trials |
| --- | --- | ---: | ---: | --- |
| Deferred vs scoped | B/read | -2.5% | 36/36 | -3.0% / -2.4% / -2.3% |
| Deferred vs scoped | Reads/s | -0.8% | 17/36 | +0.7% / -5.0% / +0.3% |
| Deferred vs scoped | p99 | -0.3% | 18/36 | +8.0% / +2.6% / -9.4% |
| Flow vs deferred | B/read | -0.9% | 29/36 | -1.2% / -1.1% / -0.6% |
| Flow vs deferred | Reads/s | +2.3% | 23/36 | -1.1% / +4.6% / +1.6% |
| Flow vs deferred | p99 | -8.5% | 20/36 | +0.3% / -18.4% / -4.5% |
| Flow vs scoped | B/read | -3.6% | 36/36 | -4.2% / -3.6% / -3.3% |
| Flow vs scoped | Reads/s | +1.8% | 20/36 | +6.0% / -2.3% / +2.6% |
| Flow vs scoped | p99 | -8.3% | 23/36 | +4.2% / -13.5% / -10.2% |
| Scoped vs C# | B/read | +7.2% | 0/36 | +7.4% / +6.7% / +7.8% |
| Scoped vs C# | Reads/s | +4.3% | 25/36 | -0.7% / +9.3% / +2.2% |
| Scoped vs C# | p99 | -9.7% | 23/36 | -18.9% / -5.1% / -10.5% |
| Flow vs C# | B/read | +3.4% | 0/36 | +2.8% / +2.8% / +3.9% |
| Flow vs C# | Reads/s | +10.3% | 26/36 | +8.1% / +10.7% / +10.6% |
| Flow vs C# | p99 | -13.5% | 30/36 | -8.8% / -12.4% / -24.6% |

Median allocations fell from 6,941 to 6,710 B/read, versus 6,491 for C#. Against the scoped reader, paired throughput rose 1.8% and p99 fell 8.3%. Both timing effects changed direction across trials. Against C#, the final reader delivered 10.3% higher paired throughput and 13.5% lower paired p99. The most consistent result is the allocation reduction. The earlier [scope comparison](../scope/README.md) measured 6.5% against its own C# control. The 7.2% baseline here comes from a fresh set of paired rounds. The individual medians of ratios need not add up to the combined effect.

The [first](native/first.json.gz), [replacement second](native/second.json.gz) and [third](native/third.json.gz) trials supply the timing results. See also [long waits](native/bursts.json). In the [first excluded attempt](rejected/second.json.gz), the scoped host’s cumulative allocation counter fell from 967,884,112 to 914,441,848 bytes within batch 46. In the [second excluded attempt](rejected/second-2.json.gz), C# fell from 707,572,296 to 693,220,360 in batch 30. Both reversals coincided with Gen 2 collections. The cause is unknown. We excluded each entire 48-batch attempt from all performance metrics and reran the second trial with unchanged binaries. The [regression test](../../order/test_prepared.py) reproduces both failures. Because these exclusions can bias the latency comparison, treat tail results as descriptive.

## Allocation stacks

A separate three-trial EventPipe collection checked 786,432 responses, with 65,536 per host per trial. The [allocation report](traces/allocations.json) uses the [first](traces/first-sites.json), [second](traces/second-sites.json) and [third](traces/third-sites.json) marked sample windows.

| Median sampled B/read | C# | Scoped | Deferred | Flow |
| --- | ---: | ---: | ---: | ---: |
| Principal getter | 0 | 311 | 0 | 0 |
| Claims types | 0 | 293 | 0 | 0 |
| Anonymous feature and snapshot | 0 | 0 | 46 | 63 |
| Async state under operation setup | 0 | 81 | 125 | 106 |
| Disposable scope token | 0 | 96 | 59 | 0 |
| Middleware async frame | 0 | 189 | 163 | 150 |

The deferred host still allocated a separate scope token. The final host had no matching token samples and still showed 106 sampled B/read for async state under operation setup. The zero in the final host’s `ambientPush` frame counter reflects attribution moving to the middleware.

The [analyzer](../../cpu/Stacks/AllocationStacks.cs) assigns about 100 KiB of traffic to the type that triggered each allocation tick. The [reducer](../../../../../../cohesive_evals/order_details/load.py) reports types independently of inlining. The claims row includes types containing `System.Security.Claims.`, including arrays and collections. The snapshot row includes `AnonymousFeature` and `AnonymousPrincipal`. The async state row counts execution contexts and async-local value maps attributed to the accessor or the middleware because entry can inline into the caller. Frame and type rows overlap. A zero means no matching samples. Use untraced process totals to estimate net savings.

## Reproduction

The [manifest](inputs.json) records the registration patch, sources, binary hashes and SDK pins. The [builder](../../../../../../cohesive_evals/order_details/build.py) uses the [command-reuse serial fixture](../rebind/serial/sdk.json) for PostgreSQL and the `d8af7db6` SDK graph for request handling. It substitutes the four listed operation source files from the two published commits, holding unrelated main-branch changes constant. Among the three SDK hosts only `Cohesive.dll` and `Cohesive.Adapters.AspNet.dll` differ. These measurements isolate the operation changes. They do not measure a full upgrade of all SDK assemblies.

From the evaluation repository root, replay the archive and check the excluded counter.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/principal" --study principal
python3.13 -B "$probe/order/test_prepared.py" -k principal
```

For fresh collection use the [Linux images](../../dispatch/README.md#replay-and-collection) and an [SDK checkout](../../README.md#published-sdk-inputs) containing all the pinned revisions. The recorded comparison reused a verified `--rebind` workspace. The [verifier](../../../../../../cohesive_evals/order_details/profiles.py) checks the client and host fingerprints, Linux routing, response hash, 64 warm connections per host, prepared lookup executions, session calls, schedule and counter deltas.

```sh
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --rebind
python3.13 -B "$probe/profile_allocations.py" "$work/serial" --study principal --sdk "$COHESIVE_SDK" --work "$work/principal"
```
