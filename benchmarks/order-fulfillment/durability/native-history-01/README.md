# Native workflow and activity history

[Issue #198](https://github.com/cohesivesystems/cohesive-evals/issues/198) follows the [cross-stack preview](../claude-02). The audit rebuilt its ten frozen submissions without author turns or source edits. It leaves their HTTP recovery scores unchanged.

**Nine submissions recorded multiple completed activity requests in both scenarios.** Claude's Effect submission finished the workflow in each case with no recorded activities. All twenty cases returned the expected HTTP result and committed the expected inventory, order and reservation state.

Each pair below counts completed activity requests for fulfillment and compensation, in that order. Counts include work such as reading eligibility or publishing results. More calls do not imply better performance or greater correctness.

| Application | Claude Sonnet 5.5 | GPT-6.2 Sol |
| --- | ---: | ---: |
| Cohesive .NET | [6 / 6](claude/cohesive.json) | [6 / 6](gpt/cohesive.json) |
| Conventional .NET | [5 / 5](claude/conventional.json) | [5 / 5](gpt/conventional.json) |
| Temporal TypeScript | [5 / 5](claude/conventional-typescript.json) | [5 / 5](gpt/conventional-typescript.json) |
| Effect | [0 / 0](claude/effect.json) | [4 / 4](gpt/effect.json) |
| Alchemy Domain | [5 / 5](claude/alchemy.json) | [4 / 4](gpt/alchemy.json) |

The [standard grader](../../full-stack/driver/README.md#matched-durability-outputs) now includes this audit. See the [paired Effect repeats](../effect-repeat-01) for new trials.

## Controls and interpretation

Each case starts a new database and scheduler and checks for empty workflow history after the ordinary application starts. The evaluator sends one POST for three units from a stock of five, then polls its receipt. An order in Draft must finish submitted with two units left and exactly one reservation. An already submitted order must return OrderRejected with all five units and no reservation. There are no candidate crash hooks or evaluator host decorations in these runs.

The [Claude Effect patch](../claude-02/effect/submission.patch) invokes the underlying execute field on Activity objects. This is the negative control for separate activity scheduling. The [GPT Effect patch](../matched-01/effect/submission.patch) uses the same pinned engine with four recorded activities. Both Alchemy applications use Effect Cluster too. The missing activity history is independent of the Claude Effect failure-injection bug.

The [driver](../../full-stack/driver/native_history.py) records the submission and dispatch hashes, business observations and scheduler evidence separately for each case.

* **Durable Task** uses an [independent .NET client](reader/Program.cs) on the private scheduler network. It queries non-entity instances and joins TaskCompleted events to TaskScheduled IDs. Cohesive's separate admission orchestration has no activities. The process invokes the same HostOperation handler six times with distinct IDs.
* **Temporal** uses the scheduler CLI to retrieve history by workflow and run IDs, joining completed activities to their scheduled event IDs.
* **Effect Cluster** uses an independent PostgreSQL connection. It groups workflow and activity messages by entity type and execution ID and joins the final reply by both reply and request ID. An RPC acknowledgment alone is insufficient. The embedded workflow result must be complete with a successful exit.

The diagnostic requires a completed workflow with at least two distinct completed activity IDs in that workflow. It keeps single activities, missing workflows, workflow-only executions, incomplete histories and ambiguous multiple activity-bearing workflows separate. It never sums activity counts across workflows. Build, setup and business failures are separate outcomes. Publication can precede the final scheduler acknowledgment, so the evaluator polls incomplete or empty histories for up to 20 seconds between checks.

A recorded activity proves a scheduler boundary. Names and counts alone cannot prove which mutation occurred inside the boundary, whether every retry is safe or whether a particular wrapper library was used. These probes complement the crash tests. They cover two paths in each frozen application and do not estimate a model success rate.

## Reproduction

Use the pinned local images and offline feeds from [the preview](../claude-02). Start at the repository root. The two audit commands use fresh Docker services and write to separate output directories. The final command checks committed evidence offline.

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
set -- conventional cohesive effect alchemy conventional-typescript
python3.13 native_history.py claude /tmp/history/claude "$@"
python3.13 native_history.py gpt /tmp/history/gpt "$@"
python3.13 -m unittest test_native_history
```
