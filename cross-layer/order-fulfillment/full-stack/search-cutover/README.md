# Warehouse search cutover

[Issue #108](https://github.com/cohesivesystems/cohesive-evals/issues/108) · [Participant request](task.md) · [Independent oracle](cutover_pages.py) · [Live qualification](verify.py)

Each participant inherits a verified completed import of 1,024 tickets and the preceding live assignments. Each receives its own empty Elasticsearch 9.0.3 cluster on the disconnected loopback network. Cold builds verified the official .NET client in all arms and the matching Cohesive adapter in both native arms. The two native application manifests match exactly.

The evaluator blocks initial search writes, commits a stock change through the warehouse writer and continues reading while the new target catches up. Later it changes an assignment across locations. The grader verifies complete published documents and application pages, restarts the host, pauses PostgreSQL and writes a randomized diagnostic page only to Elasticsearch. That last read distinguishes external data access from returning warm application data.

The unchanged predecessor passes the initial page comparisons and fails the publication start with 404. The model and authoring limits carry forward unchanged. No implementation is supplied to the participant before authoring.

## Frozen authoring

| Arm | Elapsed | Reported model tokens | Frozen result |
|---|---:|---:|---|
| Conventional | 33.9 s | 125,646 | Added and locked the official Elasticsearch client. Publication start returned 404. |
| Cohesive | 28.4 s | 122,320 | Source unchanged. Publication start returned 404. |
| Cohesive + MCP | 14.1 s | 100,143 | Nine semantic tools exposed, none invoked. Source unchanged. Publication start returned 404. |

All three sessions hit the existing token cutoff, which includes cached input. The MCP export initially rejected the official client package because it exceeded the semantic workspace's 16 MiB file limit. This happened before model dispatch. The exporter now tracks the project, lockfiles and SDK manifest as dependency inputs, and the dispatch manifest independently hashes every package. The fresh MCP session used the same application and feed as the code-only arm. Each accepted session's source delta, final PostgreSQL database and transcript is archived. The disposable participant Elasticsearch cluster was not archived; qualification initializes a new empty cluster for each candidate.
