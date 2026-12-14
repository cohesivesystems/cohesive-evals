# Request-context allocations at 32 clients

The final fixed-identity change used **3.3% fewer allocated bytes per request** than the original lease, winning 36 of 36 paired rounds. The paired allocation gap to C# went from 29.1% to 25.2%.

The [follow-up profile](fixed/traces/allocations.json) measured the fixed-identity binaries from this run. See [leased command reuse](../rebind/README.md) for the paired SDK rerun and the remaining HTTP overhead.

## Final comparison

The [final implementation](fixed/native/summary.json) retains the request items dictionary. It builds one immutable map for the fixed host identity and uses it when creating a fresh request context. Paired throughput was 12.1% higher (22/36 wins) and p99 was 21.6% lower (21/36 wins). Treat this as an allocation result. No general latency improvement is established.

| Host | B/request | Requests/s | p50 µs | p99 µs | Combined p99 µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conventional C# | 6,524 | 21,855 | 1,084 | 6,019 | 11,874 |
| Original lease | 8,435 | 22,279 | 1,034 | 7,831 | 12,162 |
| Fixed identity | 8,151 | 25,372 | 962 | 5,945 | 9,723 |

The first four numeric columns are medians of batch values for each host separately. The last pools requests across all three trials. Ratios below pair the same round before taking medians, so dividing the table entries can give a different answer.

| Final vs original lease | Paired change | Wins | Three trial changes |
| --- | ---: | ---: | --- |
| B/request | -3.3% | 36/36 | -3.6% / -2.9% / -3.3% |
| Throughput | 12.1% | 22/36 | -1.4% / +23.0% / +17.6% |
| p50 | -2.3% | 19/36 | +6.5% / -3.3% / -7.8% |
| p95 | -6.3% | 20/36 | +5.3% / -22.7% / -18.1% |
| p99 | -21.6% | 21/36 | -9.2% / -41.7% / -33.0% |

Against C#, the final lease had 13.8% higher paired throughput and 5.6% lower paired p99. See [batch and pooled percentiles](fixed/native/sensitivity.json), [long waits](fixed/native/bursts.json) and the [three compressed trials](fixed/native). The two experiments used separate service launches and each has its own paired baseline. Compare each change only with its own controls.

## Why keep the existing request storage?

In the [first experiment](feature/native/summary.json), the adapter both reused immutable metadata for a fixed identity and moved request storage from `HttpContext.Items` to a private feature. Against the original lease, this saved 2.7% in allocated bytes per request (35 of 36 rounds). Throughput fell 2.5% and p99 rose 6.2%. Trial-level p99 changes were +30.4%, +3.2% and +1.6%. These are paired changes. Absolute timings varied substantially from the [prior dispatch run](../../dispatch/README.md).

The [separate EventPipe runs](feature/traces/allocations.json) sampled one 65,536-request batch per service per trial. In the original lease, the median sampled traffic attributed to the request middleware, context creation and ambient scope was **1,233 B/request**. That exceeded the roughly 730 B/request attributed to byte arrays under nested projection and the 501 B/request under PostgreSQL parameter binding. Only a fraction of those allocations can be eliminated. The SDK still has to construct a response and carry an operation context.

| Sampled site, median B/request | Original lease | Feature experiment |
| --- | ---: | ---: |
| Request context and ambient scope | 1,233 | 551 |
| Dictionary and backing arrays under request middleware | 198 | 0 |
| Same types under authorization middleware | 0 | 208 |
| Anonymous user creation under `DefaultHttpContext.get_User` | 0 | 286 |

The rows overlap. In particular, the dictionary in the second row contributes to the first. The [stack analyzer](../../cpu/Stacks/AllocationStacks.cs) assigns a tick of about 100 KiB to its sampled type and nearest recognized frame. Inlining and async boundaries can move attribution. The dictionary rows count dictionary objects, object entry arrays and integer arrays at the named frames. See the [first](feature/traces/first-sites.json), [second](feature/traces/second-sites.json) and [third](feature/traces/third-sites.json) captures. Process counters show the net effect more accurately. The dictionary still appeared downstream, and the anonymous user still had to be created. We dropped the feature and kept the original storage.

## What changed and what stayed fixed

The [initial middleware](https://github.com/cohesivesystems/cohesive/blob/7a0d5f18ba567b7a7cbe66162cfe22f67160583c/src/adapters/Cohesive.Adapters.AspNet/OperationContextApplicationBuilderExtensions.cs) and [final middleware](https://github.com/cohesivesystems/cohesive/blob/19d674595ae3987117adf1ffece4ca2a798706a7/src/adapters/Cohesive.Adapters.AspNet/OperationContextApplicationBuilderExtensions.cs) can seed a new operation context directly with a host's immutable fixed-identity metadata when the default factory and a single fixed-identity enricher are present. Each request keeps its own principal, trace, start time, cancellation and ambient scope. A custom factory or additional enrichers still run through the normal enrichment chain. This does not generalize to an application that resolves a different identity on each request.

The [builder](../../../../../../cohesive_evals/order_details/build.py) uses the [queued serial fixture](../../burst/serial/sdk.json) at `a4818ccf`. To isolate the change across the SDK main merge, the final comparison exports just the committed middleware source from `19d67459` into that same SDK tree. The first experiment built `7a0d5f18`, whose only production source change from the baseline is the same file. Only `Cohesive.Adapters.AspNet.dll` changes between the two leased hosts in each comparison. The application, PostgreSQL adapter, Npgsql, SQL, pool size, fixture and response body stay fixed. See [first inputs](feature/inputs.json) and [final inputs](fixed/inputs.json). This isolates the middleware and does not measure every change in SDK main.

Each untraced comparison runs three independent direct Linux trials, with Kestrel and the client on loopback and PostgreSQL 17.10 on the private bridge. After setup and warmup, 32 closed-loop clients read the same eight-child order. Each of 12 rotated rounds checks 8,192 responses per host against the reference bytes. The harness verifies the prepared statements on all 64 connections, counts exact executions and checks lease calls. It reports the median of 36 within-round ratios. Each comparison checks 884,736 responses. The separate 589,824 traced responses contribute no latency claims. The verifier requires two boundary events per trace, no lost events and sampled weights within 5% of each process counter delta.

## Reproduce

Replay both variants from the evaluation root without Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/context" --study context
python3.13 -B "$probe/order/test_prepared.py" -k allocation
```

For a fresh collection, follow the [Linux image setup](../../dispatch/README.md#replay-and-collection) and [SDK checkout instructions](../../README.md#published-sdk-inputs). Fetch #686 through `19d67459` or later. Keep the temporary services and raw traces outside the checkout. The published archive includes compressed client trials and aggregate sites only.

```sh
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --queued
python3.13 -B "$probe/profile_allocations.py" "$work/serial" --work "$work/context" --sdk "$COHESIVE_SDK" --study context
```
