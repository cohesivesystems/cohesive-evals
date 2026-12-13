# Concurrent admissions across five stacks

[Issue #212](https://github.com/cohesivesystems/cohesive-evals/issues/212) extends the [shared inventory grade](../concurrency-01) to conventional .NET, Temporal, Effect and Alchemy Domain. The [table](results.md) links each fresh submission and independent grade. The [session data](sessions.json) includes the controller stop reason, measured usage, time and failed recovery points.

## Results

**Eight of ten submissions passed both inventory cases.** One compiled submission missed both deadlines and one submission did not build. Seven passed concurrency, all eleven recovery cases and native activity separation together. The participant suite passed in seven turns. Five turns reached the token limit, including both Cohesive turns.

| Stack | GPT concurrency | Claude concurrency | Passed concurrency, recovery and native |
| --- | --- | --- | ---: |
| Cohesive .NET | Passed | Passed | 2/2 |
| Conventional .NET | Passed | Both deadlines missed | 1/2 |
| Temporal | Passed | Passed | 1/2 |
| Effect | Passed | Passed | 2/2 |
| Alchemy Domain | Build error | Passed | 1/2 |

## Observed differences

- **Cohesive** passed both caller audits. Both authors reached the token cutoff. [Claude](cohesive/claude/tests.json) supplied no runnable suite and [GPT](cohesive/gpt/tests.json) used a test project whose offline restore could not resolve Microsoft.Extensions.Logging.Abstractions. The production applications built.
- **Conventional .NET with Claude** passed sequential recovery and missed both concurrent completion deadlines. In a [separate diagnostic](diagnostics), all six orders finished without interruption. After a restart one reserve activity remained incomplete at 125 seconds. The cause of the delay remains open.
- **Temporal with Claude** passed contention but missed the [after-release barrier](conventional-typescript/claude/grade.json). The [implementation](conventional-typescript/claude/submission.patch) rejects the already submitted order during reserve, before a debit. [Native history](conventional-typescript/claude/native.json) shows reserve and recordResult. That meets the activity-count check without exercising compensation.
- **Alchemy Domain with GPT** stopped at the token cutoff with a [TypeScript build error](alchemy/gpt/grade.json). The transaction helper refers to a nonexistent PoolClient.released property. No inventory outcomes were observed.

## Comparison design

One fresh GPT and one fresh Claude turn per stack used the same six-order concurrency contract. Each turn had up to 45 minutes or 100,000 uncached input plus output tokens. Usage is checked at reported boundaries, so a final request can exceed the limit. Work is frozen at cutoff and assessed even when the participant did not finish its own tests. Author and grader jobs overlap on one machine.

The concurrency grade uses the ordinary fixed caller. It sends six simultaneous requests for two units each, kills the host after acknowledgment, then waits up to 120 seconds for autonomous completion. With 12 units, every request must succeed. With five, any two orders may succeed and the other four must return InsufficientStock. A second restart checks retained results, receipt replay and changed-input conflicts. PostgreSQL is read independently to reconcile stock, reservations and order states. The TypeScript fixtures inherit a packed shipping order that must stay unchanged.

Recovery, native activity separation and participant tests are independent grades. The Cohesive task also has the separate caller contract, runnable example, bounded Storage retries and evaluator-owned crash observer. The other authors implement failure injection v2 themselves. These differences, scheduling variation and a single sample per pairing limit comparisons. The results do not measure sustained load, simultaneous commit order or a model's expected pass rate.

## Reproduction

Use the [matched prerequisites](../matched-02#reproduction) and set PYTHONPATH to the repository root. Run from the [driver](../../full-stack/driver). Choose `cohesive`, `conventional`, `conventional-typescript`, `effect` or `alchemy`. Use `claude` or the matching Linux Codex exec server path for the provider. Use a fresh output directory. Only the first driver call dispatches a model turn.

```sh
set -- "$arm" "$provider" "$out"
case "$arm" in
  conventional-typescript)
    image=$(python3.13 -c 'import json; print(json.load(open("../../durability/matched-01/conventional-typescript/dispatch.json"))["temporalImage"])')
    set -- "$@" --matched-image --temporal-image "$image" ;;
  effect|alchemy) set -- "$@" --matched-image ;;
esac
python3.13 matched_durability.py "$@"
python3.13 matched_durability.py "$@" --grade-to "$out/evidence"
```

Run `python3.13 matched_report.py` to regenerate the tables offline. Run `python3.13 -m unittest discover` to verify the archived evidence and driver contracts.
