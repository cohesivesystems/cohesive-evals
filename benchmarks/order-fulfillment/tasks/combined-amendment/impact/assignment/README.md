# C3 with a single assignment decision

[Host changes](assignment.patch) · [Planner](Impact.cs) · [Qualification](run_assignment.py) · [Evidence](results.json)

This replay applies SDK `0.1.0-eval.d467c011` to a verified copy of the
[first replay](../replay/README.md) at eval revision `4bf18fe1c`. The
original C3 contract, expected answers, inputs and other two applications
are unchanged.

## What changed

The live `AssignWarehouse` Process continues to call `intake/assign` at
revision 1. The console uses that same transition to predict both the
assignment and a possible event in one offline execution.

```csharp
var preview = OfflineTransition.Prepare(assign).WhenChanged(
    order => order.Warehouse, domain.Intake.Event<WarehouseChange>(),
    (before, after) => new WarehouseChange(before.Partner, before.Warehouse, after.Warehouse));

var (result, move) = preview.Execute(order, edit, new("warehouse/preview"));
```

The endpoint checks acceptance and the business outcome. The presence of
`move` supplies C2's warehouse-change flag. Its payload supplies C3's partner,
destination and subscription predicates. For an owner-only edit the new
owner is visible in the assignment and the event is absent. A genuine move
with no eligible provider still returns NoProvider and no recipients.

The application owns grants, trusted policy, the event projection and the
order balance lookup. The SDK evaluates the field difference after the
transition and checks the resulting event against typed subscription filters.
There is no second command or assumption about the number of staged emissions.
The live transaction has no new outbox requirement. These observations cover
eligibility and assignment execution only.

| Measurement | First SDK replay | Shared assignment |
|---|---:|---:|
| Offline transitions per impact request for a found order | 2 | 1 |
| Planner lines including blanks | 69 | 60 |
| Application additions / deletions from C2 | 87 / 4 | 84 / 7 |

The host grew by three lines and the planner shrank by nine. Counts exclude
package changes, the SDK and the grader. No latency or author-cost trial ran.

## Qualification

Both restored databases reproduced the complete first replay responses,
including the nested C2 previews and both policy restarts. All 19 scheduled
forecasts and 19 forged-hint repetitions passed. Witnesses saw no committed
application changes or unexpected upstream or downstream calls. The inherited
five-page upgrade and restart passed. All five assignments executed as
predicted on disposable restores.

The control patches follow the new call sites. Ignoring the preference
selected harbor instead of delta. Probing availability yielded four forbidden
HTTP requests. Both controls reproduced the prior named failures. An initial
development build missed the subscription extension namespace. It was fixed
before behavioral qualification.

## Reproduction

Use the original Python 3.11 and offline Docker setup. Supply the per-arm
Cohesive C1 handoff, C2 grade directory and first SDK replay grade directory,
including its qualified reference. Unpack the 23 packages and manifest
together into `feed`. The runner checks the previous source, upgrades a
copy, drives the original grader and verifies live assignments separately.

```sh
python3.11 run_assignment.py "$first" "$second" "$previous" "$feed" "$out"
python3.11 -m unittest discover -s .
```

Use fresh paths for the negative runs. Require the recorded behavioral
mismatches. Setup and compilation failures are inconclusive.

```sh
python3.11 run_assignment.py "$first" "$second" "$previous" "$feed" "$out-preference" --control preference
python3.11 run_assignment.py "$first" "$second" "$previous" "$feed" "$out-probe" --control probe
```
