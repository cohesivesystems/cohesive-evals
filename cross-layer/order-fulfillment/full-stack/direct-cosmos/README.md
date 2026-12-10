# Retire PostgreSQL from warehouse publication

This is an extracted warehouse service experiment starting from the quiescent #143 upgrade checkpoint. The organization owns the relay. The service consumes its existing topic and group cursors. The writer sends stock changes in the same partition as the affected assignments. A stock correction during downtime is visible on startup. The operator can request a rebuild after a subsequent correction. Search publishes through the existing alias. Review history starts with IDs 3, 4, 5, 7, 8 and 9. Other fulfillment endpoints are outside this service.

Use the three source checkpoints, Kafka records and Elasticsearch snapshots from #143. Add two units of x at A and B and one archive unit at H. Compare every ordered row with the independent page oracle. Move P020-0 to P001, reverse it and move again. Pause each consumer separately. Replay older delivery IDs at new offsets, crash and resume, and check H's version. Drop stock below demand and restore it. Rebuild from the authoritative documents. Require the same five-second active delivery bound. Keep the existing logical query for a portability check. Record local processing separately from database pushdown.

Conventional, Cohesive and Cohesive with semantic MCP use the same product contract. Report frozen author output separately from development references.

## Outcome

The three fresh sessions reached the 100,000-token first-report threshold before editing. Conventional used 101,777 total tokens, Cohesive 112,775 and Cohesive with MCP 108,238. Cached inputs count toward the limit. MCP completed a workspace call. Each unchanged submission returned 404 for the review endpoint. This run cannot establish relative authoring efficacy.

The three post-session references passed. Six review identities survived retirement and three distinct moves added 101, 105 and 107. Both groups reached offset 31 after 12 historical redeliveries, with no duplicate effects. H stayed at version 1. All three recovered the corrected B stock after process death. An additional post-session check deleted B's indexed document, confirmed its absence and required reconstruction of the entire ordered page on refresh. The [grader](grade.py) checks both HTTP and Elasticsearch.

[Conventional](reference/Conventional.cs) uses a LINQ lookup and local aggregation. [Cohesive](reference/Cohesive.cs) reuses the [existing eligibility definition](starter/cohesive/PickList.cs) with the published [typed local evaluator](https://github.com/cohesivesystems/cohesive/pull/633). Both implementations read a complete bounded partition, assemble tickets from order and assignment documents, then evaluate eligibility locally. The row bound applies to inputs and returned rows. Intermediate joins can cost more. No join pushdown or throughput comparison was measured. The static location assignment and serial source workload do not exercise concurrent repartitioning or snapshot isolation across feed pages.

The [page checker](check_pages.py) compares 64 seeded snapshots of 98 orders per arm with an independent oracle. Both native arms ran the [Assurance and Simulation model](PublicationSimulation.cs) over 64 schedules of 32 actions. The bounded model covers nine states and 45 edges. A premature offset commit after publishing A alone violates the two-page claim. The model assumes idempotent single-page replacement. The real integration run kills the service after the redelivery fence.

## Reproduce

Run from this directory with Python 3.13 and the existing offline dependency cache. Download the [SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-3bfaf6d0) to a fresh feed directory. The cutover export is checked in. To re-extract it from the archived PostgreSQL dumps, run `python3.13 export.py` before preparing the service. The three runtime environments have no PostgreSQL container.

```sh
dotnet publish ../cosmos-source/fixture -o /tmp/warehouse-fixture
python3.13 prepare.py /tmp/warehouse-arms /tmp/warehouse-feed
for arm in conventional cohesive cohesive-mcp; do
    work="/tmp/warehouse-references/$arm"
    python3.13 reference/build.py "/tmp/warehouse-arms/$arm/work" "$work" "$arm"
    python3.13 grade.py "$work" "evidence/$arm" /tmp/warehouse-fixture "/tmp/$arm-grade.json"
    python3.13 check_pages.py "$work" "/tmp/$arm-fuzz.json"
done
```

The [author driver](../driver/author_session.py) takes the prepared roots, matching Linux execution server, a fresh output path, the generated template and host-only MCP manifest. Supply this directory via `--stage`, plus `--warehouse-search --cosmos-tool /tmp/warehouse-fixture`. Use [the simulation runner](../remainder/simulation.py) with `--model PublicationSimulation.cs` on each native reference.
