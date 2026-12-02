# Freshness during controlled backfill

Start at #84 (25e1864). Use the same PostgreSQL source, Elasticsearch target, ranked page contract, resource budgets and 32 live warehouse locations. Seed 1,024 additional locations B0000 through B1023 with one packed, released order per location (id equals location, priority 1, one unit of SKU bulk matched by one unit of stock). Preserve the original order count at each scale by reducing historical padding. Every extra page must contain its own order.

Use one application/container for both reader and indexing work. Initialize an active generation, then start an empty replacement. During the operational phases send 32 GET/s and 10 direct committed stock changes/s on the 32 warehouse locations. Toggle shared-SKU quarantine in the frozen order. Grade complete ordered pages with the existing oracle. Record read and commit-to-visible p99 and completed distinct baseline pages/s for each interval. Require GET p99 ≤250 ms, visibility p99 ≤2 s, all observations accounted for, zero bad pages, and a strictly higher backfill rate after raising the budget. Each setting caps baseline pages/s. Allow one in-flight page at a phase boundary.

| Operating point | Observation window |
|---|---|
| 16 pages/s | 6 s |
| 4 pages/s | 6 s |
| Paused | 6 s, no cursor movement after acknowledgment |
| 32 pages/s | 6 s |

Kill and restart the worker while paused. Verify the retained generation and cursor and an additional offline commit. Resume, drain and promote within 10 min. Verify all pages, including changes committed after baseline started, the controls location and unknown location, using a cold reader. Observe the Elasticsearch read alias before and after promotion. Keep the earlier quiescent snapshot and 600-second steady-state gates separate. These short operating windows qualify scheduling behavior and do not estimate production capacity.

## What this measures

This is a controlled operating experiment. EF executes the existing LINQ query and Cohesive executes the existing prepared relation. Both use the same [worker](IndexWorker.cs), transactionally maintained [dirty-location queue](state.sql), Elasticsearch client and control endpoints. The direct writes in this workload are changes to stock. The reference worker observes that table. Order and reservation writes are outside this worker’s capture scope.

During a transaction the worker claims at most one dirty location and one due backfill location. Dirty locations refresh the active and candidate generations. Backfill replaces one candidate document and commits its checkpoint only after Elasticsearch acknowledges it. Pausing takes the same control-row lock as publishing. A worker crash leaves unacknowledged work available for an idempotent retry. Promotion takes a stock-write fence, checks the queue again, and swaps the Elasticsearch alias in one request.

The SDK already has rebuild and realtime workload bindings, safe-point controls, and generation lifecycle operations. Its per-input API supplies typed reading and routing. On the tested pin it has no hosted bridge between these capabilities, and the index-sync compiler admits concurrency and batch bounds while rejecting item-rate control. The scheduler measured here belongs to the application in both runs. [SDK work and acceptance criteria](https://github.com/cohesivesystems/cohesive/issues/611)

## Reproduce

Build both quarantine hosts following [the fixture instructions](../../quarantine/README.md#reproduce). From the repository root, set the two directories below to absolute, physical paths. The host source path used by MSBuild must resolve consistently through project references.

```sh
p=cross-layer/order-fulfillment/pick-list/external-publication
hosts=/private/tmp/quarantine-build
binaries=/private/tmp/controlled-binaries
for arm in ef cohesive; do
  dotnet publish "$p/pages/$arm/Pages.csproj" -c Release \
    -p:HostSource="$hosts/$arm/src/Fulfillment.Application" \
    --configfile "$hosts/$arm/NuGet.config" -o "$binaries/$arm" || exit 1
done
PYTHONPATH=. /tmp/pick-venv/bin/python -B "$p/controlled/verify.py" \
  "$hosts" "$binaries" /tmp/new-controlled-observations
```

Each trial writes the observed page digest, operating windows, checkpoint and promotion status, and a compressed series of scheduled-read, scheduled-commit and commit-to-visible latencies. Visibility polling runs every 100 ms and adds traffic beyond the scheduled 32 GET/s. Planned restarts are outside measured windows. Throughput counts completed baseline pages; incremental replacements are separate. Effective throughput can be below the configured ceiling because the worker waits between completed pages. Compare the short intervals as functional evidence of control.

## Observed results

| Source orders | Query | 16 pages/s cap | 4 cap | Paused | 32 cap | Worst window GET p99 | Worst window visibility p99 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 100k | EF | 13.00 | 3.83 | 0 | 23.83 | 29.4 ms | 334.1 ms |
| 100k | Cohesive | 13.83 | 4.00 | 0 | 23.99 | 16.3 ms | 130.7 ms |
| 1M | Cohesive | 13.66 | 3.83 | 0 | 23.66 | 28.8 ms | 131.0 ms |
| 1M | EF | 13.33 | 4.00 | 0 | 23.66 | 26.4 ms | 340.3 ms |

Throughput columns are observed pages/s. Latencies round up to the next tenth of a millisecond and include the two-second drain windows when work continued through promotion. Each run accounted for 600 scheduled writes and 1,920 scheduled GETs, plus the visibility polls. All four preserved the paused generation and checkpoint, caught the offline writes, promoted exactly one alias and served all 1,058 final location checks from a cold reader. These are single runs per condition and scale. The common worker and short windows limit attribution of timing differences to the query implementation. [Results and raw windows](evidence/)

The first development trial caught a real promotion defect. The Elastic client received two operations on a single action descriptor and retained both indexes behind the alias. Passing two action descriptors produced one atomic replacement. The verifier queries Elasticsearch for the alias membership independently of the worker's status.
