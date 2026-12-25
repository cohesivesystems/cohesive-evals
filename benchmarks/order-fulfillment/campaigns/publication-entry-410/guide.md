## Publication development quick start

Use the local Cohesive CLI or equivalent MCP tools. Before building a probe, check the available read-only views.

- `cohesive database` lists the starting schema and any configured fixture overview. Use `--relation NAME` for triggers, indexes and constraints or `--fixture NAME` for a named sample. These are static exports.
- `cohesive publication` shows live generation, queues and sources. Add `--source TABLE --key KEY` to explain a capture route. `cohesive performance --relation TABLE` shows cumulative scan counters. Live tools require host configuration.
- `cohesive snippet NAME` gives a focused example. Start with CaptureContext for source settings, ExecuteTaggedAsync for transactions, PublicationOutbox for delivery or ElasticPublicationFixture for retry and scan assertions. Use `cohesive lookup SYMBOL` for missing signatures.

Use a custom query only for information these views lack, such as current joined rows.
