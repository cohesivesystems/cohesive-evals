# I7.5 · Roll out a source preference

[Issue #506](https://github.com/cohesivesystems/cohesive-evals/issues/506) · [Product request](task.md) · [I7.4](../partner-freshness/README.md) · [Independent checks](rollout_checks.py)

Development references only. No model sessions, performance comparison or change to v1 scores.

## What changed

North now prefers a partner date over a fresh planning date. Operator
promises still take precedence. Keep the existing eligibility rules and
the note policy. The application records the rule ID with the order so a
later explanation can use the policy in force at that revision.

The fixed population is five classified North orders and a South control.
The [fixture](prepare_rollout.py) uses each arm's I7.4 host to create the
cases through its public endpoints. Two pairs share an external number
across partners. The old host supplies the order IDs. The roster is
trusted configuration, separate from the request. This exercise covers
the listed orders only. It does not set a default for future arrivals.

| Order | Before rollout | After interruption | After retry |
|---|---|---|---|
| North, first | Planning Feb 16 | Partner Feb 14 | Partner Feb 14 |
| North, protected | Operator Feb 25 | Operator Feb 25 | Same promise and ID |
| North, live | Planning Feb 27, partner Feb 12 | Planning Feb 27, partner Feb 13 | Partner Feb 13 |
| North, expired | Partner Feb 15 | Partner Feb 15 | Planning remains excluded |
| North, equal | Planning Feb 16 | Planning Feb 16 | Partner Feb 16 |
| South | Planning Feb 26 | Planning Feb 26 | Planning Feb 26 |

All dates are in 2027. The application clock is fixed at Unix second
1,800,260,000. The expiry case is exactly 24 hours old. Five orders
record a new decision, three change winner and two change displayed date.
The live order advances from explanation 20 to 21 on partner revision 13
and to 22 on the policy change. The planner's revision 909 remains an
alternative. Every order retains its note and the identity of its sources.

## Implementation comparison

| Responsibility | [Conventional](conventional/binding.patch) | [Cohesive](cohesive/binding.patch) |
|---|---|---|
| Order proposals | Select a priority in the date helper after evaluating eligibility | Call `Reprioritize` on the existing guarded rule |
| Resolve versions | Supply the policy column to the date helper from both queries | Bind `VersionedBy` and `LegacyWhen` once, use `Resolve` and `Explain` |
| Capture history | Extend the view, history table and trigger column lists | Extend audit capture using the previous declaration and an empty default |
| Commit once | [Guard a single UPDATE and read on retry](conventional/Rollout.cs) | [Bind an authorized atomic Process](cohesive/Rollout.cs) that reads the marker and sets it through a transition |

Both applications own authorization, roster traversal, persistence of
the marker and a SQL column migration. Each order commits independently.
The retry scans the roster again and skips completed entries. There is no
separate batch checkpoint. The application keeps the earlier rule
definitions available. An empty marker uses service class to distinguish
the inherited `date/v1` and `date/v2` cohorts. The explicit marker is
`date/v3`. A revision selects the facts and policy, while the evaluation
instant controls eligibility.

The SDK validates priority permutations and version identities, reuses
the existing source bindings, and captures the marker and rule dependencies.
The Cohesive application also declares a cursor migration from the previous
admission command. Schema upgrade uses a drained I7.4 writer. Live changes
overlap the policy rollout on the upgraded host. Mixed binary versions,
unbounded populations and distributed job scheduling are outside this test.

## Qualification

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

The grader refuses unauthorized callers, blocks the second commit, checks
the first visible change, and releases a gated amendment to the third
order. It kills the application and aborts the blocked transaction. The
restarted host must show the committed prefix, the rolled-back second
order and the latest live proposal. After completion, repeat the request
twice, once after another restart. Compare ordinary reads, precise
historical explanations, missing next revisions, earlier answers, and
physical row versions. The provider must see a single nonempty page
and only idle polls at the correct cursor on either side.

| Deliberate defect in each condition | First required failure |
|---|---|
| Keep planning ahead of the partner | `partial/first` |
| Include the unapproved warehouse | `final/other` |
| Ignore the recorded version on historical reads | `history/first/3` |

Only the named behavioral failure qualifies a control. A build, setup
or transport failure cannot satisfy it. The first development run passed
a Python set into a JSON comparator at the last trace check. After
converting the observations to ordered lists, both references and all
controls ran on fresh restores. The retained schedules run separately on
their original inputs with the same new application sources.

## Reproduce

Prepare [I7.4](../partner-freshness/README.md#reproduce) with the corresponding
earlier artifacts. Use fresh output directories. The runner checks the
manifest and packages of the [SDK prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-f3817269).

```sh
gh release download eval-sdk-f3817269 --repo cohesivesystems/cohesive --dir "$scratch/rollout-sdk"
python3.11 -m unittest discover -s "$tasks/partner-rollout"
python3.11 "$tasks/partner-rollout/qualify_rollout.py" \
  "$scratch/freshness-conventional" "$scratch/explanation-conventional" \
  "$scratch/precedence-conventional" "$scratch/release-conventional" \
  "$scratch/conventional" "$scratch/rollout-conventional"
python3.11 "$tasks/partner-rollout/qualify_rollout.py" \
  "$scratch/freshness-cohesive" "$scratch/explanation-cohesive" \
  "$scratch/precedence-cohesive" "$scratch/release-cohesive" \
  "$scratch/postgres" "$scratch/rollout-cohesive" --sdk "$scratch/rollout-sdk"
```
