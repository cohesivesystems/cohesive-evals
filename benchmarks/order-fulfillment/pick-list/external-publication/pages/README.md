# Publish complete pick-list pages to Elasticsearch

Both publishers store one document per location. The document ID is the location and its rows are the complete ordered page. Both readers use the same Elasticsearch document GET. A missing location yields an empty page. A target failure yields a failed request.

| Responsibility | EF Core | Cohesive |
|---|---|---|
| Compute the page | Execute the existing quarantine-aware LINQ query | Execute the existing typed PostgreSQL reader |
| Publish the initial snapshot | Select distinct locations and replace each document | Reuse the [per-input declaration](../PickListPublication.cs) and call its rebuild method with the Elasticsearch replacement callback |
| Serve reads | Shared [Elasticsearch page store and read handler](PageStore.cs) | Same |

The fixture is quiescent during initial publication. These observations cover the initial build and the external-read gates of the [protocol](../README.md). Live change capture, crash recovery, rebuilding during writes, generation promotion and timed freshness have separate gates. The public endpoint starts after initial publication.

## Qualification

The verifier seeds each source schema, runs its publisher to completion, stops PostgreSQL and starts a cold reader. It checks all 32 warehouse pages, the controls location and an unknown location against the original source-fact oracle. Elasticsearch's per-index document GET counter must advance exactly once per request. A second cold reader starts with both stores offline. A third starts with only PostgreSQL available and a valid source connection string, so a silent fallback would be observable.

The fixture uses the protocol's pinned arm64 Elasticsearch 9.0.3 image and the official .NET client 8.19.13. Reads use real-time document GET. [Per-trial observations](results.json)

## Reproduce

Build the [quarantine candidates](../../quarantine/README.md#reproduce) from this revision. Run the following from the repo root with a fresh output directory and the pilot Python environment.

```sh
p=cross-layer/order-fulfillment/pick-list/external-publication
PYTHONPATH=. /tmp/pick-venv/bin/python -B "$p/pages/verify.py" /tmp/quarantine-build /tmp/external-page-results
```
