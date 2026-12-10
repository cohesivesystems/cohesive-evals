# Predict carrier cutoff risk

[Issue #118](https://github.com/cohesivesystems/cohesive-evals/issues/118) · [Product contract](task.md) · [Independent forecast service](predictor.py) · [Held-out oracle](verify_scores.py)

Applications fork after ranked picking. Each starts with its own 120-order warehouse cohort, ranked pages, prior order lifecycle and inventory. The supplied writer adds immutable revisioned carrier snapshots. The identical native SDK feeds include the published Integrations package. The isolated service retains every feature vector, disposition and actual returned score outside the application. The application cannot access its delay controls or ledger.

The grader holds a request for revision 1 open, commits revision 3 and checks its score before releasing revision 1. An older arrival cannot overwrite it. Another update tests an outage and cold restart while retaining score age and version. A final revision closes the order. The oracle checks point-in-time feature values and the score actually returned by the provider. The fresh three-arm protocol and token budget carry forward unchanged.

## Frozen sessions

The conventional and Cohesive code-only submissions both passed the delayed response, outage, restart, provenance and closure checks. Both wrote their own PostgreSQL and HTTP integration. The code-only app supplies an explicit --migrate-cutoff-risk entry point. The initial grade omitted it and returned 500; its qualified-grade.json records the unchanged submission running with that migration. The MCP participant returned 404 with no source changes. The host-only exporter needed a pre-dispatch correction because the ranked milestone predates the public PickList.Eligible member. The nine semantic tools were available after that correction.

## SDK replay and retained evidence

[The published SDK change](https://github.com/cohesivesystems/cohesive/pull/626) binds a declared typed Request to a deterministic JSON computation over immutable versioned input. It sends one POST and accepts a completed typed result. It has no provider receipt lookup. The application still selects eligible revisions, tracks in-flight predictions and rejects stale writes in PostgreSQL. The SDK's 142 focused Integrations tests passed.

Both native replays reused the code-only author's store, scheduling and migration and passed the original recovery grade. The actual external scores were 5206, 4248 and 4236 basis points for revisions 3, 4 and 5 in all passing conditions. An additional 48-snapshot workload over six orders checked 24 latest scores, all recorded feature vectors and four restart groups. Both native arms checked the bounded revision model and ran 64 deterministic schedules of 32 steps. A deliberately missing revision fence allowed the delayed revision-1 reply to replace revision 2 and failed the named invariant.
