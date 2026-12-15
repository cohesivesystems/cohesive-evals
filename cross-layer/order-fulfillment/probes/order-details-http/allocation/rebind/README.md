# Reuse the Npgsql command on a leased Order Details read

Reusing the command cut allocated bytes per request by **11.1%** in the paired comparison and used fewer bytes in 36 of 36 rounds. The allocation gap to C# fell from **24.9% to 11.2%** in this rerun.

The [follow-up comparison](../scope/README.md) separates the cost of ambient HTTP access from creating and binding the operation context.

## Where the bytes went

The [prior comparison](../context/README.md) measured a 25.2% allocation gap to conventional C# after fixed-identity setup was simplified. Three [new allocation captures of those binaries](../context/fixed/traces/allocations.json) showed that both readers allocated short-lived Npgsql objects. Each read created a command, its batch and two typed parameters on a connection already held exclusively for one prepared statement. The three profiles checked another 589,824 responses.

| Median sampled B/request | Fixed identity | C# |
| --- | ---: | ---: |
| Commands, parameters and backing storage | 794 | 613 |
| Of which parameters and their storage | 519 | 340 |
| All byte arrays | 779 | 667 |
| All strings | 1,047 | 1,181 |
| ASP.NET Core frames | 2,415 | 1,573 |
| Cohesive request context and ambient scope | 701 | 0 |

The largest difference by stack frame was in HTTP handling. Across ASP.NET Core and the Cohesive request context we saw 3,116 versus 1,573 sampled B/request. The SDK host registers request context, fixed identity and authorization. The conventional endpoint has a different middleware chain. This is a difference between whole services. Removing principal creation or ambient context would change the service being measured. Frame attribution also moves with inlining. The rows by type and by frame overlap.

The largest group we could eliminate while keeping the same service was command construction. The **181 B/request difference** between command totals explains only part of the gap. Both services build commands. The lease makes it possible to avoid most of that cost on the Cohesive side. The C# control allocated more string bytes. Byte arrays include the owned response. Reusing them after return would require changing ownership. The [earlier experiment](../context/README.md#why-keep-the-existing-request-storage) also showed that changing request storage can move some of the work to downstream middleware.

## Change under test

The [previous SDK](https://github.com/cohesivesystems/cohesive/commit/19d674595ae3987117adf1ffece4ca2a798706a7) and [command reuse SDK](https://github.com/cohesivesystems/cohesive/commit/d5321f3541d78002f1ee310830c09af0447666d9) are successive commits. Both include fixed identity. This comparison uses full SDK exports. The [serial manifest](serial/sdk.json) and [adapter digests](serial/readers.json) identify the inputs. The two leased hosts have the same application, Npgsql, ASP.NET middleware, SQL and parameter types. Only `Cohesive.Adapters.Postgres.dll` differs. Compare within this run because the earlier fixed-identity study combined the middleware file with an older SDK tree.

Each slot owns one [command and connection](https://github.com/cohesivesystems/cohesive/blob/d5321f3541d78002f1ee310830c09af0447666d9/src/adapters/Cohesive.Adapters.Postgres/PostgresWebJsonSession.cs). The [binder](https://github.com/cohesivesystems/cohesive/blob/d5321f3541d78002f1ee310830c09af0447666d9/src/adapters/Cohesive.Adapters.Postgres/PostgresNpgsqlExecution.cs) checks the positional shape and replaces all values. The session clears them after the reader closes, including on cancellation or failure. Concurrent callers never share a live command. One command and its typed parameter storage stay resident per leased connection until disposal. Each read still executes SQL and gets a fresh snapshot, row and byte limits, and an owned response.

For example, reading two different order IDs on one slot now updates the key while keeping the same parameter objects. The [SDK tests](https://github.com/cohesivesystems/cohesive/blob/d5321f3541d78002f1ee310830c09af0447666d9/src/Cohesive.Tests/Postgres/PostgresSingletonProjectionTests.cs) cover changed and null values, a server error on an already prepared statement, cancellation and overlapping callers. A separate [Npgsql 10.0.3 control](provider.md) reproduced a failure when a server error coincided with the first auto-prepare, with both new and reused commands.

## Native results at 32 clients

The [untraced trials](native/summary.json) checked **884,736 responses**. Paired throughput was 2.2% lower (16/36 wins) and p99 was 6.3% lower (23/36 wins) against fresh commands. Compared with C#, the new lease had 5.9% higher paired throughput and 11.0% lower paired p99. The allocation saving held in every round. The latency distribution changed unevenly. The median request took 3.5% longer by paired comparison. Gen 0 collections increased despite lower allocation volume. These observations do not establish a general speedup or a reduction in GC pauses.

| Host | B/request | Requests/s | p50 µs | p99 µs | Pooled p99 µs | Gen 0 collections | Reads over 10 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Conventional C# | 6,520 | 48,371 | 523 | 2,048 | 2,298 | 280 | 42 |
| Fresh command per call | 8,133 | 55,607 | 470 | 2,017 | 2,262 | 288 | 78 |
| One command per slot | 7,231 | 55,613 | 491 | 1,806 | 2,106 | 324 | 71 |

The first four numeric columns are medians of 36 batch values for each host. [Pooled p99](native/sensitivity.json) uses all 294,912 timed requests per host. Collections and [waits over 10 ms](native/bursts.json) are totals. Compute the ratios below within the same round before taking the median. Dividing separate host medians can give a different result.

| Per slot vs per call | Median change | Wins | Trial changes |
| --- | ---: | ---: | --- |
| Allocated bytes | -11.1% | 36/36 | -12.0% / -10.8% / -11.0% |
| Throughput | -2.2% | 16/36 | -7.2% / 2.5% / -5.4% |
| p50 | 3.5% | 14/36 | 3.6% / 0.4% / 8.5% |
| p95 | 1.1% | 15/36 | 7.0% / -3.6% / 1.4% |
| p99 | -6.3% | 23/36 | -3.8% / -8.6% / -2.4% |

Each of three fresh trials rotated host order over 12 rounds of 8,192 reads per host. A batch has 32 closed-loop clients fetching the same eight-child order, with the client and Kestrel on Linux loopback and PostgreSQL 17.10 on the private Docker bridge. The [client](../Client/Program.cs) verifies response bytes and rejects errors. Setup and warmup are outside the timer. The [verifier](../../../../../../cohesive_evals/order_details/load.py) checks all 64 prepared connections, exact execution and session counts, the schedule, body hash and process counters. [First](native/first.json.gz), [second](native/second.json.gz) and [third](native/third.json.gz) include the individual timings.

## Allocation stacks

The [instrumented rerun](traces/allocations.json) checked 589,824 additional responses in three trials of 65,536 reads per service. Sampled command and parameter storage fell from 817 to 0 B/request. ASP.NET Core frames accounted for 2,352 sampled B/request on the new lease versus 1,682 on C#. The SDK request context and ambient scope accounted for another 720 B/request. These differences exceed the net gap because other parts of the leased reader allocate less than C#.

| Median sampled B/request | Commands | Parameters | Combined | Byte arrays | Strings |
| --- | ---: | ---: | ---: | ---: | ---: |
| Conventional C# | 270 | 307 | 582 | 667 | 1,174 |
| Fresh command per call | 272 | 556 | 817 | 769 | 1,041 |
| One command per slot | 0 | 0 | 0 | 743 | 1,013 |

The [analyzer](../../cpu/Stacks/AllocationStacks.cs) attributes a tick of about 100 KiB to one sampled object type and the nearest recognized stack frame. The [type groups](../../../../../../cohesive_evals/order_details/load.py) include Npgsql's commands, batch commands, parameters, collections and backing arrays. They exclude provider async state machines and SDK argument arrays. The combined column sums the weights within a trial before taking medians. These are estimates, and a zero means no matching ticks. Frame and type totals overlap. The untraced process counters determine the net saving. The verifier requires the sampled traffic to be within 5% of the process counter delta. See the [first](traces/first-sites.json), [second](traces/second-sites.json) and [third](traces/third-sites.json) captures.

## Serial checks

A separate [single-client run](serial/summary.json) checked 97,200 responses across small, wide and random fixtures. The [guard](serial/guard/checked.json) and [boundaries](serial/boundaries/checked.json) check projection use, limits and transaction behavior. Both leased services used the same primary-key index in the [first](serial/first/plans.json), [second](serial/second/plans.json) and [third](serial/third/plans.json) trials.

| Fixture | Latency vs fresh command | Faster rounds | Latency vs C# |
| --- | ---: | ---: | ---: |
| small | -2.3% | 21/36 | -5.1% |
| wide | 1.7% | 16/36 | -7.7% |
| random | -1.6% | 19/36 | -8.9% |

## Reproduce

Replay the compressed samples, manifests, plan checks and allocation summaries from the evaluation root without Docker.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/context" --study context
python3.13 -B "$probe/profile_allocations.py" "$probe/allocation/rebind" --study rebind
python3.13 -B "$probe/order/test_prepared.py" -k allocation
```

For a fresh collection, follow the [image setup](../../dispatch/README.md#replay-and-collection) and [SDK checkout instructions](../../README.md#published-sdk-inputs). Fetch #686 through `d5321f35`. The [earlier recipe](../context/README.md#reproduce) also collects the original fixed-identity profile. Run the following commands for the new comparison.

```sh
work="$(mktemp -d)"
python3.13 -B "$probe/order/run_native.py" --sdk "$COHESIVE_SDK" --work "$work/serial" --rebind
python3.13 -B "$probe/profile_allocations.py" "$work/serial" --work "$work/pair" --study rebind
```

The serial output is in `$work/serial/results`. The client trials, reports, analyzer outputs and [source hashes](inputs.json) are in `$work/pair`. Keep the scratch hosts, raw EventPipe files, per-service logs and connection information outside the repository.
