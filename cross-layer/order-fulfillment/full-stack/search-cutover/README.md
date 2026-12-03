# Warehouse search cutover

[Issue #108](https://github.com/cohesivesystems/cohesive-evals/issues/108) · [Participant request](task.md) · [Independent oracle](cutover_pages.py) · [Live qualification](verify.py)

Each participant inherits a verified completed import of 1,024 tickets and the preceding live assignments. Each receives its own empty Elasticsearch 9.0.3 cluster on the disconnected loopback network. Cold builds verified the official .NET client in all arms and the matching Cohesive adapter in both native arms. The two native application manifests match exactly.

The evaluator blocks initial search writes, commits a stock change through the warehouse writer and continues reading while the new target catches up. Later it changes an assignment across locations. The grader verifies complete published documents and application pages, restarts the host, pauses PostgreSQL and writes a randomized diagnostic page only to Elasticsearch. That last read distinguishes external data access from returning warm application data.

The unchanged predecessor passes the initial page comparisons and fails the publication start with 404. The model and authoring limits carry forward unchanged. No implementation is supplied to the participant before authoring.
