# I7.2 · Reconcile planning and partner proposals

[Issue #503](https://github.com/cohesivesystems/cohesive-evals/issues/503) · [Product request](task.md) · [I7.1 parent](../partner-override-release/README.md) · [Independent grader](precedence_checks.py)

Give authors the product request and inherited contracts. This is reference
qualification with the [I7 SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-7e54b993).
There were no author sessions or v1 score changes.

## How the two implementations compare

| Concern | [Conventional](conventional/PlanOrder.cs) | [Cohesive](cohesive/PlanOrder.cs) |
|---|---|---|
| Target and ordering | Lock the order with `FOR UPDATE`, match partner and external ID, then compare planning revision and patch. | Point-read the intake entity inside an atomic Process. Transition guards validate the link, reject conflicting retries and ignore old revisions. |
| Partial updates | SQL `coalesce` preserves omitted fields. Bind an empty string to withdraw. | Typed assignments choose clear, set or retain separately for each field. |
| Admission | ASP.NET checks the source. Npgsql commits the patch and revision together. | Check the source at the endpoint and bind the source and partition to execution. The SDK owns persistence and commit. |
| Upgrade and release | [Patch](conventional/binding.patch) adds four columns and checks for either fallback date under the lock. | [Patch](cohesive/binding.patch) adds the same columns, extends the entity, declares a release guard and migrates the admission checkpoint. |

Both use the [same request type and read policy](Planning.cs). The fixture
authenticates one planner. A proposal names the existing order, partner and
external ID together. Planning has a separate sequence per order. Revision
800 from planning says nothing about partner revision 6. The latest typed
patch distinguishes equal revisions with different content.

The existing requested date holds the manual promise while protected and
the partner value otherwise. Releasing restores the partner value underneath
planning. The planning fields stay independent. A visible change never needs
a second write to copy a winner into another source's fields.

## What to put in the SDK

The current winner calculation takes two expressions. The harder part is
keeping all contributions correct when the winner changes. For example,
planning 802 changes only its note. Its date still came from 801. The
reference can return the right date but its one latest patch cannot prove
that field's origin later.

Prototype a typed, per-field policy alongside [I7.3](https://github.com/cohesivesystems/cohesive-evals/issues/504).
Preserve omission, assignment including equal values, and withdrawal. Resolve
eligible proposals in declared order and return the source, field revision
and reasons along with the value. Use the same calculation for current
reads, history and eventually a policy preview. Bind source identity, order
linkage and retries at admission. Keep the business ranking in the application.

## Qualification

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

* Start each binary from its own I7.1 database with an outstanding Feb 2
  promise. Two partners share external ID `ext-17`. Reverse the arrival of
  planning 800 and partner 6. The manual date and partner note win in both
  orders. Release to planning's Feb 21 date, then withdraw to the partner's
  Feb 7 date. Check inventory, origin, an older decision and the other order.
* Observe overlapping PostgreSQL transactions with each writer going first.
  Interrupt a planning commit and drop a successful response on a separate
  attempt. After restart, exact replay and stale proposals must leave row
  versions unchanged. Same-revision disagreement returns 409.
* Restore the raced database with both partner services absent. Release to
  planning on an order with no partner date. Withdraw the note and date
  separately. On the other order withdraw to the last partner date, Feb 9.
* Repeat I7.1, I7 and the earlier retained schedules on independent restores.
  Require the parent grades exactly. Each planted defect must fail at its
  named observation. A build, startup or fixture failure earns no detection.

| Deliberate change | Required observation |
|---|---|
| Ignore partner in the link | `link/other` |
| Let planning replace the operator's promise | `manual-wins` |
| Let planning replace a partner note | `partner-note` |
| Drop the date on a note-only update | `omitted-date` |
| Stop retaining partner dates while planning wins | `reprotect/partner` |

The last control initially survived in both conditions. Withdrawal showed
Feb 7 because the ordinary date still advanced. A second promise and release
exposed the stale retained date. The final grader includes that cycle.

## Reproduce

Use the [I7.1 outputs](../partner-override-release/README.md#reproduce) and the
same A2 directories and shell. This runner uses a new output directory per
arm. For the recorded run the new and retained schedules used the same
functions on isolated restores with matching application hashes.

```sh
python3.11 -m unittest discover -s "$tasks/partner-precedence"
python3.11 "$tasks/partner-precedence/qualify_precedence.py" \
    "$scratch/release-conventional" "$scratch/conventional" "$scratch/precedence-conventional"
python3.11 "$tasks/partner-precedence/qualify_precedence.py" \
    "$scratch/release-cohesive" "$scratch/postgres" "$scratch/precedence-cohesive"
```
