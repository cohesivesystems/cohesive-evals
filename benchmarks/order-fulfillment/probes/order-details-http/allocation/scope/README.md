# OperationContext at 32 clients

**Direct request-scope binding cut allocations 3.2%** against the previous leased reader, winning 34 of 36 paired rounds. The allocation gap to C# narrowed from 9.9% to 6.5% in this run. Throughput rose 3.9%. Paired p99 was essentially flat (+0.4%, 18 of 36 wins).

The [follow-up comparison](../principal/README.md) isolates anonymous user creation and ambient flow against a fresh scoped control.

## What changed

The [previous reader](../rebind/README.md) reused Npgsql commands and measured an 11.2% allocation gap. Its [allocation stacks](../rebind/traces/allocations.json) pointed to HTTP request handling. The previous SDK was rerun alongside each treatment here. The C# control runs a different middleware chain, so its gap alone cannot tell us what the accessor costs.

The existing `AddRequestOperationContext()` registers `IHttpContextAccessor` and looks up the request value through that accessor. [Cohesive d8af7db6](https://github.com/cohesivesystems/cohesive/blob/d8af7db6378d1f466500226b82cc7f814557af73/src/adapters/Cohesive.Adapters.AspNet/OperationContextApplicationBuilderExtensions.cs) adds an opt-in mode for hosts whose consumers resolve the context from request services.

```csharp
builder.Services.AddRequestOperationContext(registerHttpContextAccessor: false);
```

The middleware still captures the request principal, activity, time and cancellation, runs enrichers, and pushes the enriched operation across awaits. A request-scoped binding stores that operation for DI. For example, an endpoint can push a nested operation before its first scoped resolution. Ambient access sees the nested operation and request DI still returns the original enriched value. An unrelated service scope cannot resolve it. Use the default if consumers need ambient HTTP access or need to resolve the request context from another scope. Opting out does not remove a separately registered accessor.

The Order Details GET exercises the middleware and ambient push. It does not inject `OperationContext` in the handler. The SDK [isolation tests](https://github.com/cohesivesystems/cohesive/blob/d8af7db6378d1f466500226b82cc7f814557af73/src/Cohesive.Tests/Api/FixedRequestIdentityTests.cs) and [live typed endpoint tests](https://github.com/cohesivesystems/cohesive/blob/d8af7db6378d1f466500226b82cc7f814557af73/src/Cohesive.Tests/Api/TypedEntityApiBindingsTests.cs) separately check scoped resolution, nested operations, request isolation and error handling. An endpoint already resolving other scoped services may have a different allocation profile.

## Native comparisons

Three untraced Linux trials checked **1,179,648 responses**. Each trial rotated four hosts through 12 rounds of 8,192 reads. Each batch used 32 closed-loop clients requesting the same eight-child order. The [client](../Client/Program.cs) checks the response bytes and records service process counters around the batch. Startup, fixture expansion, pool preparation and warmup are outside the measured batches.

| Host | SDK and registration | B/request | Reads/s | p50 µs | p99 µs | Pooled p99 µs |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `conventional` | C# | 6,519 | 46,571 | 567 | 2,134 | 3,153 |
| `rebound` | d5321f35, default | 7,175 | 50,339 | 508 | 1,964 | 2,378 |
| `accessor` | d8af7db6, scoped plus explicit HTTP accessor | 7,411 | 50,082 | 534 | 1,878 | 2,619 |
| `scoped` | d8af7db6, scoped only | 6,939 | 53,627 | 494 | 1,883 | 2,264 |

[Batch measurements](native/summary.json) are per-host medians. [Pooled p99](native/sensitivity.json) uses 294,912 timed requests per host. Each percentage below is the median of 36 ratios computed within the same round. Dividing host medians can give a different result. See [first](native/first.json.gz), [second](native/second.json.gz) and [third](native/third.json.gz) for raw samples and [long waits](native/bursts.json) for counts over 10 ms.

| Scoped vs previous SDK | Paired change | Wins | Three trial changes |
| --- | ---: | ---: | --- |
| Allocated bytes | −3.2% | 34/36 | −2.6% / −3.1% / −3.3% |
| Throughput | +3.9% | 25/36 | +5.3% / +3.0% / +3.2% |
| p50 | −2.8% | 21/36 | −8.9% / −0.5% / +5.0% |
| p95 | −4.1% | 22/36 | −8.4% / −8.3% / +0.0% |
| p99 | +0.4% | 18/36 | −1.8% / −2.0% / +3.7% |

Compared with C#, scoped mode delivered 13.2% higher paired throughput and 11.5% lower paired p99. The paired and pooled comparisons with the previous SDK disagree on the direction of p99. There is no reliable tail improvement here.

## Isolating the HTTP accessor

The [registration patch](registration.patch) compiles one executable for both new hosts. Both use direct request-scope binding, the same fixed identity and authorization. Only `accessor` calls `AddHttpContextAccessor()` explicitly. The application checks the expected registration at startup. The two hosts have byte-identical assemblies, dependency manifests and runtime configurations. Against that control, scoped mode used **6.3% fewer bytes in the paired comparison and won 36/36 rounds**.

The [EventPipe profiles](traces/allocations.json) cover a separate 786,432 checked responses in three trials of 65,536 reads per host. Adding the HTTP accessor back brought back the HTTP context, request and response allocations. The scoped variant still paid for the binding and the request service cache. That cost offsets part of the benefit. If another component already registers the accessor, this mode alone cannot remove those HTTP allocations.

| Median sampled B/request | C# | Previous | Scoped + accessor | Scoped only |
| --- | ---: | ---: | ---: | ---: |
| HTTP context, request and response objects | 0 | 355 | 356 | 0 |
| HTTP accessor setter | 0 | 129 | 112 | 0 |
| OperationContext object | 0 | 117 | 104 | 88 |
| Binding and DI cache entries | 0 | 0 | 169 | 166 |
| Principal getter | 0 | 263 | 283 | 306 |
| Ambient push | 0 | 177 | 239 | 197 |
| Request services and middleware activation | 158 | 137 | 137 | 93 |
| Other operation middleware | 0 | 423 | 400 | 512 |

The [analyzer](../../cpu/Stacks/AllocationStacks.cs) attributes allocation ticks of about 100 KiB to types and the nearest recognized frame. The [grouping code](../../../../../../cohesive_evals/order_details/load.py) counts each selected tick once. The binding row includes the scoped binding and service-cache entry arrays attributed to the operation middleware. Other DI allocations may land on different frames. A zero means no matching samples. The table covers selected request setup costs and cannot be summed to recover the process totals. The untraced process counters establish the net effect. See the [first](traces/first-sites.json), [second](traces/second-sites.json) and [third](traces/third-sites.json) captures.

## Reproduction

The [input manifest](inputs.json) pins the SDK revisions, changed binaries, client, analyzer and host patch. The [builder](../../../../../../cohesive_evals/order_details/build.py) uses the [previous serial fixture](../rebind/serial/sdk.json) and replaces only the ASP.NET adapter and application entry point for the two new hosts. All three SDK hosts use the same leased PostgreSQL adapter and SQL. Client and Kestrel communicate on Linux loopback with PostgreSQL 17.10 on a private bridge. The [verifier](../../../../../../cohesive_evals/order_details/profiles.py) checks service fingerprints, direct routing, response hash, warm pools, exact lookup executions across 64 connections, session counts, allocation counters and the schedule.

Replay offline from the evaluation root.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/scope" --study scope
python3.13 -B "$probe/order/test_prepared.py" -k allocation
```

For a fresh run use the [Linux images](../../dispatch/README.md#replay-and-collection) and an [SDK checkout](../../README.md#published-sdk-inputs) containing `d8af7db6`. The recorded run reused the verified `--rebind` workspace. Keep scratch binaries, traces and connection settings outside the checkout.

```sh
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --rebind
python3.13 -B "$probe/profile_allocations.py" "$work/serial" --study scope --sdk "$COHESIVE_SDK" --work "$work/scope"
```
