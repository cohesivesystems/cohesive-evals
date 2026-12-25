# Refund delivery on the upgraded SDK

The MCP author used typed requests, local transactions and Assurance. **All three authors still wrote a polling worker.** Neither Cohesive submission used `RequestEffect` or `DeliverFrom`. The [maintainer replay](../settlement-01/refund-replay/RECOVERY.md) had shown that this worker can be removed.

[MCP discovery repeat](#mcp-discovery-repeat)

## Fresh sessions

| Arm and frozen patch | [Prior charge](../settlement-01/README.md) | Input growth | Output | New charge | Change | App lines +/− |
|---|---:|---:|---:|---:|---:|---:|
| [Conventional](conventional/submission.patch) | 24,891 | 23,495 | 11,061 | 34,556 | +9,665 | 200 / 1 |
| [Cohesive](cohesive/submission.patch) | 27,815 | 15,962 | 10,342 | 26,304 | −1,511 | 281 / 0 |
| [Cohesive + MCP](cohesive-mcp/submission.patch) | 50,328 | 45,928 | 11,431 | 57,359 | +7,031 | 331 / 16 |

Each author continued its own [payment checkpoint](../settlement-01/settlement), with the same [task](../../../settlement/task.md), model (`gpt-6.2-sol`), controller (0.169.0), 60,000 growth budget and 45-minute limit. We changed only SDK packages, project versions and locks for Cohesive, plus the matching MCP server. The conventional input was byte-identical. Application lines count C# and SQL under `src/` using `git apply --numstat`. One session per arm on different inherited codebases cannot establish a ranking or isolate an SDK effect.

- **Conventional** persisted a key on each admission, selected pending rows in order and ran up to eight HTTP reconciliations at once.
- **Cohesive** followed the existing authorization worker. It claimed up to 16 rows with `SKIP LOCKED`, leased them for a second and used HttpClient. Its settlement checks exercised two application processes.
- **Cohesive + MCP** declared the processor requests with `BindIdempotentJson`. It applied the refund and receipt transitions in local transactions and tested them with generated inputs. The store still chose pending operations in SQL. The worker dispatched up to 16 in parallel.

## Where discovery stopped

The [MCP trace](cohesive-mcp/events.jsonl.gz) records 14 tool calls. The first asked for `provider-requests`. That guide assigns scheduling to the host. The three symbol lookups were for `BindIdempotentJson`, `PostgresLocalTransition.ApplyAsync` and `PostgresPersistenceRegistration.InTransactionAsync`. Neither Cohesive trace contains `RequestEffect` or `DeliverFrom`.

In a [separate lookup check](discovery.json) after the submissions froze, the original MCP snapshot returned one match for `RequestEffect` and zero for `DeliverFrom`. The adapter was present in the offline feed. [MCP builds its index from lockfiles](https://github.com/cohesivesystems/cohesive/blob/6d792c0b53435a2b5538c430aad07b51f07002a7/src/adapters/Cohesive.Adapters.Mcp.Development/SdkLookup.cs). Adding only the adapter reference in a disposable copy and refreshing locks raised the indexed package count from 22 to 23. `DeliverFrom` then returned one match. The author never asked for that symbol. The control shows what the server could return by name. The reason for the author's choice remains unknown.

## Checks

All three submissions passed the two-crash check, the three-crash check with four retries during the outage, and 64 seeded replays across four restarts. In each crash run, the processor recorded one POST per operation and two committed movements. This does not establish exactly-once transport. All three passed their submitted checks, the retained payment case and 3,452 offline lifecycle observations each.

All submissions were frozen before grading. We used fresh restores of the original stores, independent of author scratch data. One [excluded conventional launch](environment.json) lacked the code-mode host, ran zero shell commands and made zero edits. We restored the full 0.169.0 distribution and started a new session from the same input. The excluded attempt charged 301 tokens.

[Report](report.json) · [Reproduction](../../../settlement/README.md#delivery-repeat) · [Published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-delivery-isolation-6d792c0b)

## MCP discovery repeat

**The author found entity delivery and kept a custom worker.** We changed only the [MCP server](https://github.com/cohesivesystems/cohesive/pull/748). The [dispatch](mcp-repeat/dispatch.json) is byte-identical to the first MCP run, including the 60k budget, 45-minute limit and application SDK. Both sessions started from the same payment checkpoint.

| MCP run | Input growth | Output | Charged | MCP / shell calls | App lines +/− |
|---|---:|---:|---:|---:|---:|
| [Original](cohesive-mcp/submission.patch) | 45,928 | 11,431 | 57,359 | 14 / 22 | 331 / 16 |
| [Updated tool](mcp-repeat/submission.patch) | 40,707 | 13,703 | 54,410 | 11 / 24 | 362 / 3 |

- **Availability.** On the same snapshot, the [separate preflight](mcp-repeat/discovery.json) indexed 28 libraries instead of 22. It found `DeliverFrom` in the optional PostgreSQL integrations package without changing any project or lock.
- **Discovery.** The [author](mcp-repeat/events.jsonl.gz) opened `entity-delivery` on its first MCP call and read the adapter README and XML docs. It made zero `lookup` calls. This session cannot tell us whether broader lookup results change adoption.
- **Execution.** The [two effect declarations](mcp-repeat/submission.patch#L179-L185) validate the mappings and discard the returned handles. The [store](mcp-repeat/submission.patch#L360-L405) chooses work in SQL and reschedules unresolved attempts after 250 ms. The [worker](mcp-repeat/submission.patch#L419-L474) calls the keyed HTTP bindings directly. Neither handle reaches `DeliverFrom`. The author gave no reason for that choice.

Both runs passed the two- and three-crash checks, 64 seeded replays, submitted tests, retained payment and 3,452 offline observations. The processor saw one POST per operation in each crash run.

**Control after freezing.** We [removed only the two calls](mcp-repeat/control/without-effects.patch) in a separate copy. The [three-crash check](mcp-repeat/control/pending.json) still passed with 20 racing requests, four retries and one committed capture and refund. The application owned recovery in this scenario.

The repeat used 2,949 fewer charged tokens (5.1%) and took 321 seconds versus 274. One pair cannot establish a cost improvement.

[Report](mcp-repeat/report.json) · [Reproduce](../../../settlement/README.md#mcp-discovery-repeat) · [Published MCP tool](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-delivery-6f24314b)
