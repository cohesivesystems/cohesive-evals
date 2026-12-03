# External-store publication of the warehouse pick list

**Frozen starting point.** Evals `f54873ed4ee703b05582bed7d80a614a119b4fc6` (merged #79), EF Core and Cohesive candidates built with the quarantine overlays. PostgreSQL owns the source facts. Elasticsearch serves the existing location GET. Compare reuse of eligibility logic separately from change detection, checkpointing, publication, read binding and rebuild. [Capability audit](AUDIT.md)

**Common environment.** Use the #76 PostgreSQL image, schema, logical fixtures, application and DB limits. Run one PostgreSQL, one application/publisher budget (combined 2 vCPU and 2 GiB), and one external single-node Elasticsearch per trial (2 vCPU, 2 GiB, 1 GiB JVM heap). Use Aspire's Elasticsearch 9.0.3 image pinned to `docker.elastic.co/elasticsearch/elasticsearch@sha256:b21843a4a2efafcb0475ead137ce0a669fca412739694de833a2697f121a87b9` on arm64. Freeze and report actual platform, disk, refresh settings, SDK/client versions, and storage settings before timing. Either arm can use idiomatic libraries, one page document per location, or another representation. Publish whole committed pages atomically to readers.

| Gate | Independent observation |
|---|---|
| Initial build | Fresh 100k and 1M snapshots. Verify every location, the existing mixed-SKU/duplicate controls and unknown location using the original wire hashes. |
| Quarantine and refill | Run all #79 steps. Quarantining L00/shared removes eight orders, admits eight replacements and preserves rank and ID order. L01 stays unchanged. Clearance restores the original page. Check every ordered row. |
| External-store reads | After convergence, disconnect PostgreSQL from both API and publisher. Start a cold API reader without its old cache and read all pages. Correlate real GETs with Elasticsearch requests. With both stores unreachable, the cold reader must not return a successful page. Restore source connectivity before the next phase. |
| Publisher recovery | Stop only the publisher. Commit quarantine on A and B and clear A while offline. Keep reading last-published complete pages. Restart with its retained state; require exact latest A, B and unaffected locations within 30 s after restart. Record checkpoint/replay and elapsed time. |
| Rebuild | Rebuild into an empty external generation while the old one serves. Commit a quarantine after baseline capture and before promotion. Require exact pages at the final committed cut, successful promotion and no partial/empty intermediate pages for populated locations. Bound completion at 10 min and report actual time. |
| Timed freshness | Reuse 32 GET/s, 10 writes/s, 60 s warm-up, 600 s measurement, three fresh trials per arm per scale with alternating arm order. Toggle shared-SKU quarantine using the [frozen trace](publication_trace.py). Poll on acknowledgment then every 100 ms. Count superseded/unseen writes as infinite. Require GET p99 ≤250 ms, commit-to-visible p99 ≤2 s, exact final pages within 2 s, all writes/reads accounted for, zero errors. During convergence accept only a complete committed page for that location. Exclude planned outages and rebuild from timed trials. |

Record raw observations, target request evidence, generation/checkpoint history, component CPU/RSS and index write counts. Distinguish build/setup and unsupported capabilities from behavioral failures. Qualification should detect a publisher that evicts the eight ineligible orders without refilling the page, and an API that silently falls back to PostgreSQL. The PostgreSQL 50/58 check stays with the source-query pilot. For this task the external read evidence and ordered page hashes establish which store served the result.

**Freeze verification.** Run `python3.13 -B publication_trace.py` from this directory. The 6,000 write/expected-hash pairs are derived from #76’s independent source-fact oracle. Reuse [#79's controls](../quarantine/golden.json) for untimed behavior. The 30 s recovery and 10 min rebuild deadlines are pilot criteria for these fixed outages, separate from the steady-state latency targets.

[Initial Elasticsearch publication and cold-read qualification](pages/README.md) exercises the initial-build and external-store read gates in both conditions.

[Freshness during controlled backfill](controlled/README.md) adds a live foreground workload during rebuild, with independently adjustable backfill pacing, restart and promotion checks.

The [independent-consumer pilot](independent-consumers/README.md) retains the PostgreSQL writer and Elasticsearch reader and adds a separately recoverable fulfillment-review subscriber.
