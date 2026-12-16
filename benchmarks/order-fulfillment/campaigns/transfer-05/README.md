# Cancellation after the SDK changes

[Plan](../../../../experiments/fulfillment-transfer-v5.json) · [Prior study](../transfer-04/findings.md) · [SDK PR #888](https://github.com/cohesivesystems/cohesive/pull/888) · [Tracking issue](https://github.com/cohesivesystems/cohesive-evals/issues/270)

The regular compact workspace now includes the runnable verification fixture.
This experiment retains two explicit controls without it. Each of baseline,
map only, fixture only and both gets three new Codex cancellation attempts.
The scheduler filters the original 24-slot schedule down to its 12 cancellation
slots. Each has an isolated root and inherits the same reference application
and database as its transfer-04 counterpart. All four configurations use
the same verification instructions and 60,000 charged token threshold.

The only input changes from the prior cancellation study are SDK packages,
version references and lock files. The [release manifest](dependency-manifest.json)
pins 28 packages from 776c4a4d, stacked directly on 5e0d8be7. The original fixture
uses Decision.IsAccepted so the study does not explicitly prompt either new API.
The earlier cohort ran at a different time. This comparison cannot isolate
the effect of any single API, diagnostic or example.

## Qualification

- The new and prior package samples compiled and ran. The PostgreSQL guide
  also ran against a disposable database. All 91 selected SDK tests passed.
- We replayed the transfer-03 compact cancellation solutions from repeats
  1 and 3 against the new packages. Each used the existing registration
  in place of its second binding and replaced PrepareTransition with
  PrepareStateOnlyTransition. Both passed the five independent scenarios
  and their original tests. These developer adaptations do not count toward
  fresh model results.
- The default fixture passed on both pre-change databases. Author trial
  inputs contain no evaluator solutions for cancellation.

## Replay

Use an unused root and the original private transfer-03 qualification inputs.
Set feed to the exact local NuGet release directory and qualified to the
qualification root. Fresh package builds can have different hashes.
The preparation command verifies all inputs, relocks offline and writes the
standard workspace to dotnet/cohesive-compact under the root. Only the
controller command consumes quota. Keep one controller per output root.

```sh
export PYTHONPATH="$PWD"
driver=benchmarks/order-fulfillment/tasks/driver
root="$PWD/.benchmark-runs/transfer-05"
cp benchmarks/order-fulfillment/campaigns/transfer-05/dependency-manifest.json "$feed/"
python3.13 "$driver/command_inputs.py" "$root" "$qualified" --feed "$feed"
python3.13 "$driver/transfer.py" "$root" "$root" "$exec_server" codex --cancellation
python3.13 "$driver/transfer_report.py" "$root" --cancellation
```

## Results

[Verified measurements by slot](results.json) · [Prior measurements](../transfer-04/results.json)

All 12 sessions ran. The new SDK removed the observed receipt-registration
failure. Total charged usage fell by 3,094 tokens (0.44%). Fewer submissions
passed the independent evaluator, while more passed their own tests.

| Metric | Previous SDK | SDK 776c4a4d |
|---|---:|---:|
| Independent pass | 11/12 | 9/12 |
| Participant test command passed | 7/12 | 9/12 |
| Token budget reached | 10/12 | 10/12 |
| Receipt attachment startup error | 11/12 | 0/12 |
| Local transaction implementations | 11/12 | 9/12 |
| Total charged tokens | 710,008 | 706,914 |
| Mean gross tokens | 1,005,132 | 894,867 |

Each row below has three new trials. Token and net LOC columns are means.
Charged usage counts uncached input plus output, including the last event
when a threshold is exceeded. LOC counts nonblank source lines including
comments and excludes the supplied fixture from the change.

| Configuration | Independent | Tests | Budget stops | Prior charge | New charge | Production Δ | Test Δ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 3/3 | 3/3 | 3 | 60,899 | 61,712 | +105 | +365 |
| Map | 2/3 | 2/3 | 3 | 61,761 | 61,298 | +98 | +222 |
| Fixture (default) | 2/3 | 2/3 | 2 | 58,472 | 56,304 | +91 | +213 |
| Both | 2/3 | 2/3 | 2 | 55,537 | 56,324 | +99 | +211 |

### Adoption and limitations

Patch review found calls to PrepareStateOnlyTransition for both operations in
nine submissions. Each of these sessions contained a command output mentioning
the new method and no receipt-registration startup exception. All nine reached
the budget. Six passed independently. The remaining three submissions
(baseline 1, both 1 and fixture 3) used SQL and all passed. Two of those SQL
sessions were the only normal completions. Implementation choice was not
assigned. This makes the lower observed means in the fixture cells hard to
interpret. The ceiling also obscures the cost of finishing incomplete work.

Six submissions used direct offline IsAccepted checks in added tests.
Verification package lookup commands fell from 23 without the fixture to
6 with it in this cohort. These counts use the same shell heuristic as
transfer-04. Only map repeat 2 left the placeholder unchanged. The full
comparison is small and the SDK revisions ran in separate time periods.

### Unscored failure replays

The two behavioral failures and one application build failure all occurred
in repeat 2. Each replay rebuilt a private copy of the saved submission on
its original warehouse. Diagnostic results leave all 12 original grades intact.

| Cell | Original result | Only change made | Replay |
|---|---|---|---|
| Map | Cancel returned 409 instead of 200 | Swap partition and ID in the two ApplyAsync calls | All five schedules passed. The placeholder test runner still failed. |
| Fixture | Cancel returned 500 and the offline test threw JsonException | Annotate RemainderCancellationOutcome with JsonStringEnumConverter of that enum | Five schedules and submitted tests passed |
| Both | Application build CS0266 | Return TransitionSequenceBuilder instead of TransitionBuilder from BeginSubmission | Five schedules and submitted tests passed |

The swapped strings also occurred in the previous cohort. SDK follow-ups
cover [partition and key ordering](https://github.com/cohesivesystems/cohesive/issues/903)
and [enum outcome decoding](https://github.com/cohesivesystems/cohesive/issues/904).
