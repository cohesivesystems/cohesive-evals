# Cross-model native durability preview

[Issue #196](https://github.com/cohesivesystems/cohesive-evals/issues/196) extends the [Claude Code pilot](../claude-01) with one independent author turn on each remaining stack. The GPT baselines are [matched-01](../matched-01) for these four stacks and the corrected [fixed-core replay](../claude-01/gpt.json) for Cohesive. This is a development preview with one example per configuration.

## Observations

| Stack | Claude cases | GPT cases | Claude suite | Claude charged tokens | GPT charged tokens | Claude seconds |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Cohesive .NET | [11/11](../claude-01/claude.json) | [11/11](../claude-01/gpt.json) | [Passed](../claude-01/run/tests.json) | 101,819 | 100,779 | 230.1 |
| Conventional .NET | [11/11](conventional/grade.json) | [11/11](../matched-01/conventional/grade.json) | [Passed](conventional/tests.json) | 91,802 | 90,443 | 696.0 |
| Temporal TypeScript | [11/11](conventional-typescript/grade.json) | [11/11](../matched-01/conventional-typescript/grade.json) | [10/10](conventional-typescript/tests.json) | 53,555 | 59,231 | 309.3 |
| Effect | [10/11](effect/grade.json) | [11/11](../matched-01/effect/grade.json) | [14/14](effect/tests.json) | 86,966 | 100,078 | 233.4 |
| Alchemy Domain | [11/11](alchemy/grade.json) | [11/11](../matched-01/alchemy/grade.json) | [14/14](alchemy/tests.json) | 95,203 | 76,801 | 236.7 |

All four new Claude sessions completed under budget and supplied submission notes. Both earlier Cohesive turns hit their token limit. All GPT suites passed. The TypeScript counts include inherited tests. Conventional .NET uses Durable Task activities and Temporal uses a worker and workflow activities. All four new submissions keep admission and results in PostgreSQL. Cohesive delegated both to its native service.

### Effect

The [Effect submission](effect/submission.patch) returned the expected terminal failure for the first order. The next order also returned HTTP 500 ExecutionFailed. Its failPoint function catches the existing marker error and still returns true, so every reserve attempt in that process fails. Its own test restarts without the failure environment before the next order. The independent case sends that order to the same process.

Separately, the workflow yields each activity's execute field. In the pinned Effect image, /node_modules/effect/src/workflow/internal/activity.ts exposes the underlying effect on that field. Yielding the activity itself goes through engine.activityExecute. All nine scheduler samples contain run messages and no activity messages. The [Alchemy submission](alchemy/submission.patch) uses sagaEngine and has both message types in every sample, as does the [GPT Effect baseline](../matched-01/effect/grade.json). Claude Effect therefore falls short of the separate native activity requirement even where HTTP checks pass. [Issue #198](https://github.com/cohesivesystems/cohesive-evals/issues/198) tracks the [independent scheduler audit](../native-history-01) of both fulfillment and compensation.

### Evaluator corrections

[Issue #197](https://github.com/cohesivesystems/cohesive-evals/issues/197) covers two setup failures. The Temporal process stayed alive after TERM. Cleanup now escalates to KILL after five seconds. The four new applications also block at the dispatch marker before sending a receipt. Waiting synchronously for the POST prevented the evaluator from observing the marker. The evaluator now watches the marker concurrently, kills the host, and keeps any delivered receipt. Only a dropped connection permits a new POST.

At before-dispatch all four Claude requests were unacknowledged and retried. The four historical GPT runs received a 202 and recovered without resubmission at this point. Both paths are supported by the task, but they exercise different guarantees. Later post-effect cases test autonomous recovery of acknowledged work.

The [conventional](conventional/prior-attempts.json), [Temporal](conventional-typescript/prior-attempts.json) and [Effect](effect/prior-attempts.json) setup records are retained. Regrading verified identical patches, dispatches, events, sessions and database archives. Alchemy reached grading after both fixes. No author received a second turn.

## Comparison limits

All turns use 45 minutes or 100,000 uncached input plus output tokens, stopping on the first reported crossing. Models, tokenizers, cache behavior, controllers and shell interfaces differ. Elapsed time includes tools, and sessions overlap. Recorded grades concern the frozen source at cutoff. A successful suite can cover fewer cases than the independent evaluator.

* The three TypeScript dispatches match the corresponding GPT task, source, locked dependency image, database and service configuration. Only the model, controller and Codex-specific exec server field differ. Alchemy Domain wraps the same Effect Cluster engine used by the Effect condition.
* Conventional .NET uses the same application source and packages. Each run stages a fresh empty PostgreSQL dump. Claude received the explicit [test contract](../test-contract-01). The earlier GPT suite also [passed the new command](../test-contract-01/matched-01-conventional.json).
* Cohesive uses the newer SDK, guides and evaluator-owned fault injection on both models. The other four stacks rely on participant-supplied fault hooks, whose location must be reviewed separately. These differences limit comparisons across stacks.

## Reproduction

Use the [Claude prerequisites](../claude-01) and [matched services](../matched-01). The TypeScript comparison reuses the local Docker image IDs from the GPT dispatches and runs the original offline tests before authoring. From full-stack/driver with the repository root on PYTHONPATH, select conventional, conventional-typescript, effect or alchemy. Use a fresh output path. Only the first matched_durability invocation consumes a model turn.

```sh
arm=conventional-typescript
out=/tmp/new-claude-$arm
set -- "$arm" claude "$out"
if [ "$arm" = conventional-typescript ]; then
    image=$(python3.13 -c 'import json; print(json.load(open("../../durability/matched-01/conventional-typescript/dispatch.json"))["temporalImage"])')
    set -- "$@" --temporal-image "$image"
fi
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
python3.13 -m unittest test_claude_author test_matched_durability
```
