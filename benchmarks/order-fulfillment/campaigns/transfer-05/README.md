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
