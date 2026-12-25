# Ordinary pooling versus leased HTTP reads

**The pooled SDK reader delivered 3.2% lower paired throughput than conventional C# at 32 clients.** The leased reader delivered 7.6% more. Both Cohesive hosts used the same application, SDK, SQL, direct Linux route and eight-child Order Details endpoint.

| Reader | Median reads/s | Median batch p50 | Median batch p99 | Pooled p99 |
| --- | ---: | ---: | ---: | ---: |
| Conventional C# | 52,803 | 530 µs | 1.852 ms | 4.396 ms |
| Cohesive pooled | 49,113 | 573 µs | 1.893 ms | 2.477 ms |
| Cohesive leased | 56,993 | 500 µs | 1.609 ms | 3.171 ms |

| Within-round comparison | Throughput | p50 | p99 | Lower p99 |
| --- | ---: | ---: | ---: | ---: |
| Pooled vs C# | −3.2% | +3.3% | +6.5% | 15/36 |
| Leased vs C# | +7.6% | −5.6% | −10.6% | 26/36 |
| Leased vs pooled | +13.6% | −11.8% | −15.3% | 29/36 |

The [paired changes](native/summary.json) use medians of within-round ratios. Individual trials for pooled throughput against C# ranged from −13.2% to +10.9%. The [pooled tail](native/sensitivity.json) combines all durations per reader. It favors ordinary pooling over the lease, unlike typical paired p99. See the [long waits](native/bursts.json). An allocation counter decreased in pooled batch 36 of trial two. The harness preserved every timing and withheld all allocation ratios.

## Scope

The [principal builds](../allocation/principal/README.md#reproduction) hold the SDK graph fixed and include the final request-context changes through `02fa7e10`. They run on PostgreSQL 17.10. The [inputs](inputs.json) pin the same source revisions as that earlier study. Ordinary pooling uses the existing prepared keyed JSON projection and returns the connector after each lookup. The leased reader opens a bounded parallel session before the timed loop and retains a command per connector. Only the leased reader records session calls. The conventional reader also uses ordinary pooling. For a standard typed SDK query without the specialized JSON projection see the [native operations comparison](../matrix/README.md).

Three fresh trials rotated 12 rounds of 8,192 checked responses per service, totaling 884,736 timed requests. Warmup and plan verification are outside the timed section. Each trial checks the exact body, binary hashes, pool membership and prepared execution counts. Raw [first](native/first.json.gz), [second](native/second.json.gz) and [third](native/third.json.gz) trials use the same [load client](client.json).

## Reproduction

From the evaluation root, replay offline.

```sh
export PYTHONPATH="$PWD"
probe="$PWD/cross-layer/order-fulfillment/probes/order-details-http"
python3.13 -B "$probe/profile_allocations.py" "$probe/pooling" --study pooling
```

For a new collection, first [prepare the principal workspace](../allocation/principal/README.md#reproduction). Keep the same Docker images. This checks repeatability on the pinned builds. The [native matrix](../matrix/README.md#reproduction) also supports a new SDK commit.

```sh
python3.13 -B "$probe/profile_allocations.py" "$work/principal" --study pooling \
  --work "$work/pooling" --baseline "$probe/pooling"
```
