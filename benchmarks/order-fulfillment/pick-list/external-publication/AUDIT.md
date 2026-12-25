# Publish the complete pick list per location

The endpoint and publication definition share `PickList.ByLocation`, a public `RelationQuery<string, Pick[]>`. The host prepares one typed PostgreSQL reader from that instance. The audit calls the same application method as the HTTP endpoint. [Application code](../replay/linq/PickList.cs) · [Published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f00e0028) · [SDK PR](https://github.com/cohesivesystems/cohesive/pull/610)

| Source | How the publisher selects the location |
|---|---|
| Order | Preparation infers the route from the required `o.Location == location.Value` filter on the order source. A move recomputes both locations. |
| Stock | The explicit typed route returns the stock image's location. |
| Reservation line | The typed route resolves the image's order ID to its location. The audit keeps parent locations stable during reparenting. A live publisher must provide lookups at the appropriate before/after cut. |

The audit rebuilt 33 keys on #79’s 100,000-order fixture, then exercised five committed changes. Each replacement used the actual typed PostgreSQL query. An independent oracle checked the exact keys written and complete ordered rows. Quarantine refilled eight positions at L00, release restored the page, order and reservation moves each refreshed L00 and L01, and the final control wrote an empty array. [Audit code](audit/Program.cs) · [Verifier](audit/verify.py) · [Observed page hashes](audit/result.json)

The routing audit uses an in-memory replacement target to isolate publication routing and query reuse. The [controlled indexing pilot](controlled/README.md) separately exercises PostgreSQL change capture, checkpointing, Elasticsearch reads and recovery under live stock changes. Rebuild uses host-supplied key enumeration; an external publisher must coordinate this with the source cut and catch-up. Aspire's order-rooted example demonstrates generation isolation and retained-feed catch-up. [Aspire example](https://github.com/cohesivesystems/cohesive/blob/08e7bc47/eng/examples/aspire-first/OrderMaterialization/README.md) · [Frozen protocol](README.md)

The original pin rejected this aggregate output through rooted inverse-impact preparation. The new per-input API uses the typed query directly. [Prior diagnostic](https://github.com/cohesivesystems/cohesive-evals/blob/fe41152/cross-layer/order-fulfillment/pick-list/external-publication/audit/result.json)

## Reproduce

Build the quarantine-aware host using the [quarantine build commands](../quarantine/README.md) in this revision. From the repo root and the pilot's Python environment:

```sh
p=cross-layer/order-fulfillment/pick-list
PYTHONPATH=. /tmp/pick-venv/bin/python -B "$p/external-publication/audit/verify.py" /tmp/quarantine-build/cohesive /tmp/per-input-audit
```

The verifier restores and builds the audit against the generated host, creates a fresh database, seeds the fixture, and compares the observed publications with independently computed pages. Use a fresh output directory.
