# Revocable warehouse membership

All three authors preserved accepted work and enforced current access. Both Cohesive authors found the directory API. MCP used more of the budget without improving the observed outcome.

| Frozen submission | Checks | App +/− | Tests +/− | Input growth | Output | Charged |
|---|---:|---:|---:|---:|---:|---:|
| [Conventional](results/conventional/submission.patch) | [9/9](results/conventional/checks.json) | 151/32 | 297/14 | 19,602 | 14,247 | 33,849 |
| [Cohesive](results/cohesive/submission.patch) | [9/9](results/cohesive/checks.json) | 6/4 | 277/7 | 35,242 | 12,619 | 47,861 |
| [Cohesive + MCP](results/cohesive-mcp/submission.patch) | [9/9](results/cohesive-mcp/checks.json) | 14/3 | 242/6 | 49,958 | 12,434 | 62,392 |

All three submitted suites passed separately. Counts exclude documentation. One session per arm, with a 60k growth budget and 45 minutes. Conventional and Cohesive completed. MCP reached the limit on its last usage update, overshooting by 2,392 tokens. Keep the overshoot in the comparison.

## What changed

- Conventional added endpoint capability metadata and middleware. A shared PostgreSQL lock on the staffing row protects the request through the application decision and transaction commit.
- Both Cohesive apps supplied `PostgresMembershipDirectory` to the existing service authorization policy. The SDK protects command admission and checks the membership revision around reads. Neither author changed the processes, delivery worker or staffing schema.
- The Cohesive author with CLI access read package documentation and XML directly. The MCP author used 18 calls, including ten symbol lookups. The `identity` topic failed, then `caller-authorization` worked. The [offline exporter](Development/Program.cs) could not construct the new dependency. The author added a second constructor and a directory that refuses lookups during offline use. Refresh then worked.

MCP consumed 14,716 more input-growth tokens and produced 185 fewer output tokens than Cohesive alone. The extra application code addressed tooling. The full token difference cannot be attributed to one tool or to the exporter.

## After the sessions

The [offline exporter](Development/Program.cs) now supplies its own membership dependency. A lookup during export aborts the refresh and preserves the previous snapshot. The live host still uses PostgreSQL.

Removing the [nine workaround lines](results/exporter/remove-fallback.patch) from a copy of the MCP submission brought its application change to **+5/−3**. The [MCP checks](results/exporter/report.json) found the same operations, required permissions and service fingerprint on the starter, both submissions and the simplified copy. The starter uses stale grants, so this fingerprint alone cannot establish live authorization. The simplified copy also passed [all nine behavioral checks and its own tests](results/exporter/checks.json).

This replay used frozen code. The original table keeps the observed code and charges. Future MCP runs seal the exporter hash alongside the SDK and tool pins.

## Fresh MCP session

The [new author](results/exporter/fresh/submission.patch) wired `PostgresMembershipDirectory` directly. The [service snapshot](results/exporter/fresh/service.json) refreshed on the first attempt. No fallback constructor or directory was needed.

| MCP session | App +/− | Tests +/− | Input growth | Output | Charged | MCP calls | Failed refreshes |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Original](results/cohesive-mcp/public.json) | 14/3 | 242/6 | 49,958 | 12,434 | 62,392 | 18 | 2 |
| [Corrected exporter](results/exporter/fresh/public.json) | 4/3 | 214/6 | 37,600 | 10,565 | 48,165 | 6 | 0 |

The second author finished within budget, using 14,227 fewer charged tokens (22.8%). The [last usage updates before the first application edit](results/exporter/fresh/comparison.json) already differed by 11,261. The original author used ten symbol lookups and a reflection probe. The new author found the type in package XML and edited the app before using MCP. One `resolve` call omitted the snapshot ID. The author then used `workspace`, `inspect` and `check` successfully. The pair shows that the exporter workaround went away. It cannot isolate how much the fix saved.

Both runs used the same dispatch hash. Only the exporter source changed in the template. The new author checkpoint was saved successfully. [All nine independent checks](results/exporter/fresh/checks.json) passed. The submitted test first stopped at a setup guard because our runner selected the default database. It passed unchanged on the disposable clone specified in the submission.

## Qualification

The same credential survived staffing changes across hosts. In the receipt race, conventional held off removal until the protected read completed (200). In both Cohesive apps removal committed first and the waiting read returned 403. Every subsequent read by the removed caller returned 403. All three recovered the original committed intent without depending on a caller retry.

The [unchanged starter](results/stale.json) accepted a removed writer twice across two controls and returned a newly recorded reference in the read race. The [SDK reference](results/reference.patch) passed [all nine checks](results/reference.json) as a separate development control. It includes an idempotent schema setup call against the preinstalled directory and was never given to authors.

The two early [controller failures](PILOT.md) are separate from this cohort. After authoring finished, the final Elasticsearch snapshots failed for conventional and MCP. Their source, usage and traces survived. Those two scratch checkpoints cannot be resumed. Every grade used a byte-verified source replay and fresh fixtures from the original checkpoint. The two native starters match exactly. Conventional inherited a different codebase and test suite. These are development observations from one task.

[Product request](task.md) · [Decision rules](PROTOCOL.md) · [Protocol and pins](PILOT.md) · [Reproduction](REPRODUCE.md)
