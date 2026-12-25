# Fresh authoring protocol

Use the [product request](task.md) and [environment](environment.md). Start all three applications with authenticated, site-scoped claim policies and working expiry recovery. Staffing edits have no effect on those old policies. No submission inherits the current membership implementation. No example solution is supplied in the task.

| Arm | Application parent | Development tools |
|---|---|---|
| Conventional | settlement-01 conventional input + matched partner expiry and access | CLI shell, .NET and PostgreSQL |
| Cohesive | settlement-01 Cohesive + MCP input + typed partner service and delivery | Same shell plus SDK CLI |
| Cohesive + MCP | Identical copy of the Cohesive starter and database | Same tools plus the ten pinned semantic tools |

The provider, staffing schema, conventional site selection, claims fixture, authority updates, HTTP contract and budgets are fixed. The native arms use SDK 6f20eac5. Each author gets one fresh ephemeral Codex 0.169.0 session using gpt-6.2-sol. Stop at 60,000 positive input growth plus output tokens or 45 minutes, whichever comes first. Keep the last turn and its actual usage including overshoot. The authors have no access to the controller, collision barriers, reference solution or grader. Freeze source and usage before independently grading. Only retry setup failures that occurred before any model activity.

Grade original access and expiry, concurrent reservation recovery, current permissions on multiple hosts, authority outages, the two commit orders, lost replacement reply, no-stock incident and the in-flight receipt race. Require an observed ordering for each race. A missing barrier is inconclusive. Controllers may adapt private row and key observations to each schema. No particular SQL statement, SDK name, choice of lock or evidence format is required. Permission decisions, commits, provider attempts, references and recovery are graded through public responses and independently verified state. Check submitted tests separately. Static inspection identifies directory adoption, transaction ownership and read consistency. Record changed application lines separately from tests, documentation and generated files.

One observation per arm is diagnostic. The two native arms are paired. Conventional carries its own historical schema, validation shapes, payment code, ledgers and tests. The shared staffing contract uses the SDK-compatible effective membership table. This experiment does not measure directory design or establish a general ranking.

### Controller correction before the replacement cohort

The first cohort was aborted after model startup. Two [infrastructure failures](pins/aborted.json) occurred before any shell execution. The conventional session ended and the CLI session was interrupted. No source changed. The MCP arm had not started. The preflight had checked controller initialization only. Retain the failed cohort separately and replace the whole cohort, with the same precommitted dispatch hashes. This is an explicit exception to the original no-retry rule. Count neither failed attempt as a product result or against the fresh session budgets. No per-arm retries after model startup in the replacement cohort.

Use the complete Codex 0.169.0 installation. Its controller SHA-256 is 739cda86e15d30a6e2b40cf8dcbbfb988aaf48b305b27065573bb8e9fd41d002, identical to the initial binary. Require the matching codex-code-mode-host alongside it with SHA-256 10feae2abe764bcf2273e241ace67aecc360eb8c28a82a2988bf1d8498a9bacf.

### One fresh MCP session with the corrected exporter

Compare with the original MCP session, separately from the three-arm cohort and the simplified replay. Use [the original MCP pins](pins/cohesive-mcp.json) plus the [corrected exporter digest](results/exporter/report.json) in the sealed packet. Only the exporter's Program.cs changes. Preserve the starter, task, guide, credentials fixture, service checkpoints, tools, SDK, model, controller and limits. Do not prompt for a directory or a refresh.

Freeze the first session before grading. Compare stop reason, output and positive input growth (including overshoot), tool calls, observed export failures, selection of the live directory, exporter-specific application code and the same nine independent scenarios. Run the author's own regression suite separately. Report whether refresh was attempted. A lower charge in a single pair cannot establish a causal saving.
