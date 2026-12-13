# Repeated concurrent admissions

[Issue #213](https://github.com/cohesivesystems/cohesive-evals/issues/213) follows the [ten-turn preview](../concurrency-02). The [results](results.md) link the 30 submissions to their grades. [Machine-readable rows](sessions.json) include verified charges, stop reasons, shell summaries and grade classifications.

## Findings

**26 of 30 submissions passed concurrency, recovery and native effects together.** Recovery passed in 28, concurrency in 27 and native effects in 28. The previous activity-count rule applied to these same histories would have passed 29. Participant suites passed in 24 turns. Three suites failed to build and three were absent.

| Stack | Claude joint | GPT joint | Participant suite |
| --- | ---: | ---: | ---: |
| Cohesive .NET | 3/3 | 3/3 | 2/6 |
| Conventional .NET | 1/3 | 3/3 | 5/6 |
| Temporal | 2/3 | 3/3 | 6/6 |
| Effect | 3/3 | 3/3 | 6/6 |
| Alchemy Domain | 3/3 | 2/3 | 5/6 |

- Cohesive passed all six independent caller audits as well. All six authors reached the token limit. The [budget investigation](diagnostics) separates missing projects, an unfinished harness and a reproducible offline restore failure. Adding one framework reference allowed the original GPT suite to pass in isolation. Its original grade is unchanged.
- Conventional .NET Claude missed the ample inventory deadline in [turn one](../concurrency-02/conventional/claude/concurrency.json) and [turn two](conventional/claude2/concurrency.json). Only turn one missed the scarce inventory deadline. All six conventional submissions passed sequential recovery.
- Temporal Claude's first turn missed the release checkpoint and showed no committed compensation. Its other two turns passed. Alchemy GPT's [first turn](../concurrency-02/alchemy/gpt/grade.json) did not compile. Both repeats passed.

## Design

Each of five stacks has three GPT and three Claude turns. Turn one retains the preview's submission and grades, with a new native probe in this directory. Turns two and three are fresh independent author sessions. The author packet, package inputs, pinned services and limits stayed fixed within each pairing. Each conventional .NET stage exports a fresh blank database with a timestamped digest. Authors and graders shared one machine and ran concurrently.

Two Claude attempts stopped without a valid completion. A subsequent retry confirmed a provider limit. The [interruption log](diagnostics/interrupted.json) lists these excluded attempts. The replacement Temporal and Alchemy sessions started after the reset with clean workspaces and the same verified dispatches. Participant budget cutoffs remain in the comparison, including all 16 token-limited turns.

The joint measure requires passing the [two inventory bursts](../concurrency-01), all eleven recovery cases and both native probes on the same submission. It excludes the participant's own tests and the Cohesive-only caller check. A build failure does not give an observed inventory or native failure. Each table denominator includes all three turns. Inspect the individual rows for missing measurements. Three turns per pairing support development comparisons only.

## Native effects

The [evaluator](../../full-stack/driver/native_history.py) starts with an empty scheduler and a fresh database per path. After seeding, an evaluator-owned PostgreSQL trigger records every change to the stock quantity within the writer's transaction. Rollbacks disappear with their writes. The ordered triples are units before, units after and an anonymized transaction identifier. Only equality of identifiers matters.

- Fulfillment of a draft order must debit three units once, from five to two, and produce the expected submitted order and reservation.
- When the order is already submitted, the compensation exercise requires a five-to-two debit and then a two-to-five refund in another transaction. The terminal result must be OrderRejected with no reservation.

Both paths still require multiple distinct completed activity requests in a completed workflow. Activity names are insufficient evidence of effects, especially with a shared handler. The check establishes what committed and which activities completed. It does not pair a particular activity with a transaction. The extra trigger is confined to native probes. The HTTP, caller, concurrency and participant grades run independently.

The [Temporal Claude control](conventional-typescript/claude1.json) had reserve and recordResult activities but no quantity change. It fails the new compensation check. The [prior grade](../concurrency-02/conventional-typescript/claude/native.json) remains intact. The stronger verdict evaluates the benchmark's explicit compensation exercise. Rejecting before a debit can be a reasonable business implementation outside this exercise.

## Reproduction

Follow the [preview commands](../concurrency-02#reproduction) with distinct output directories for each new turn. Use the same SDK and controller versions. To rerun only the native checks, apply the archived patch through the verified restore helper and call the native probe. The first-turn conventional .NET replays here used the original staged dumps. The [report generator](../../full-stack/driver/matched_report.py) checks source and packet parity, usage streams, patch and dispatch hashes, final database archives, native history and effect verdicts offline.

From the repository root run

```sh
export PYTHONPATH="$PWD"
cd cross-layer/order-fulfillment/full-stack/driver
python3.13 matched_report.py
python3.13 -m unittest discover
```
