# Discovery screen 01

[Tracking #248](https://github.com/cohesivesystems/cohesive-evals/issues/248) ·
[SDK coordination](https://github.com/cohesivesystems/cohesive/issues/788) ·
[Integrated study](../../../order-fulfillment/campaigns/transfer-01/README.md)

## Early diagnostic from one complete block

In [Claude access repeat 2](access-diagnostic.json), all three submissions denied
the valid holder. The five negative cases passed. All sessions completed under
budget. This block was selected because the same failure recurred. It cannot
estimate a treatment effect or a native adoption rate.

The common implementation mistake was to require both Subject and Initiator on
an undelegated request. Both are optional in the
[pinned identity type](https://github.com/cohesivesystems/cohesive/blob/bb2f8e534d77407a2228d20f229f5f0193aaf1d6/src/Cohesive.Identity/IdentityContext.cs).
The baseline and guides submissions required both to be present and equal to Actor.
The combined submission explicitly rejected either null before checking the grants.
It had two completed learn and two lookup calls. These counts do not tell us what
the author understood. The [reference](../../domains/order-fulfillment/tasks/access/Reference.cs)
uses the built-in admission policy and leaves resource ownership to the later check.

A follow-up SDK candidate could demonstrate the actor-only admission path with
an explicit grant and show how to read its result. Keep the current SDK packages
and tasks fixed. Evaluate a candidate against all access repeats and models in
a new matched block. Retain submitted code and raw controller logs locally.

## Completed screen

All 108 sessions ran on the [qualified build](../../qualification.json) with six tasks,
three repeats, two controllers and three exposures. [Trial evidence](trials.csv)
includes the submitted source hash, a review rationale for each pass and nonblank
source lines. Raw traces and participant sources stay local.

| Exposure | Behavior | Correct native use | Median charged | Median gross | Median production LOC |
|---|---:|---:|---:|---:|---:|
| Baseline | 34/36 | 21/36 | 25,969 | 268,665 | 30.5 |
| Guides | 33/36 | 21/36 | 20,006.5 | 211,346.5 | 25 |
| Guides + CLI/MCP | 34/36 | 22/36 | 22,705.5 | 243,975 | 25 |

Each enhanced exposure cost fewer charged tokens than baseline in 21 of 36
model/task/repeat pairs. Median paired changes were −534.5 for guides and
−1,192.5 for combined. The larger differences between marginal medians
overstate the typical paired savings. Total charges were 954,271, 868,617
and 825,600 respectively. Two budget stops produced working native solutions.
All submitted test LOC counts were zero. The evaluation used separate hidden checks.

| Controller | Exposure | Behavior | Native | Median charged | Median paired change from baseline |
|---|---|---:|---:|---:|---:|
| Claude | Baseline | 16/18 | 6/18 | 11,142.5 | — |
| Claude | Guides | 15/18 | 6/18 | 9,012 | −811 |
| Claude | Combined | 16/18 | 7/18 | 5,734 | −156.5 |
| Codex | Baseline | 18/18 | 15/18 | 36,397.5 | — |
| Codex | Guides | 18/18 | 15/18 | 32,380 | +317 |
| Codex | Combined | 18/18 | 15/18 | 31,658 | −2,982.5 |

### Where adoption breaks down

- Both controllers used native execution for all 18 verification and all 18
  placement attempts, including lower-level interpreter implementations.
- Reservation, recovery and dispatch each had 18 behavioral passes. For each task
  Codex used native facilities in 9/9 attempts and Claude in 0/9. Direct arithmetic,
  HTTP reconciliation and LINQ grouping passed the respective behavior checks.
- Access produced all seven behavioral failures. Codex passed 9/9 by inspecting
  grants manually. Claude passed 2/9. Only one solution across all 18 used the
  native admission policy, in the combined exposure. All seven failed submissions
  required optional identity fields on the holder path.

The reviewer inspected source grouped by task and digest with controller and
exposure labels removed, following the [rubric](../../README.md#scoring).
Identical source received the same judgment. This was a single review, with
prior visibility into some diagnostics including access. The review was not
independently blinded. A behavioral failure earns zero native credit. No review
is pending. The largest adoption differences track controller and task. A
one-trial gain gives little evidence of a general catalog effect.

Test actor-only access first across both models. Separately test how to surface
native alternatives when a familiar implementation already satisfies the task.
Keep the same behavior checks, count manual passes separately, and compare
within each controller. This panel cannot isolate CLI from MCP or the announcement.
