# SDK adoption rubric v2

[Approval comparison](COMPARISON.md) · [Original rubric](RUBRIC.md) · [Strategy](https://github.com/cohesivesystems/cohesive-evals/issues/327)

**What did the author delegate, and what actually worked?** Review each new responsibility once. Before a fresh trial, lock the opportunities, scope, independent checks and available SDK version. For retrospective use, declare the selection and preserve the original grades.

## 1. Trace the submitted code

Follow registration and the active route, process, worker or test through to the decision or effect. Record a patch location and reason. An import, a lookup, unreachable example or unchanged starter earns no credit. A failed registration can still establish what was wired.

| Delegation | Rule |
|---|---|
| Native | The SDK owns the mechanism end to end. App policy, mappings and projections are expected. |
| Mixed | The app independently implements a material part of the same responsibility. Name both parts. A service POST plus a handwritten GET is mixed for an API covering both. |
| Custom | Application code or another library owns the mechanism. |
| Missing | The requested path is absent. |
| Unavailable | A reproducible limitation of the pinned SDK prevents representation. Cite it and exclude only that opportunity. |

## 2. Link execution evidence

| Execution | Evidence |
|---|---|
| Verified | The path is exercised and its named checks pass on the frozen tree. Limit the claim to the tested behavior. |
| Startup | The declaration caused registration or startup to fail. Cite the diagnostic. |
| Blocked | A separate failure prevented the check from running. Identify that cause once. |
| Failed | An executed check failed. Distinguish an independent behavioral failure from an author's failing test. |
| Untested | No adequate observation. A missing implementation can still fail an executed external check. |

Preserve the build and setup record separately. A provider refusal without a submission has no rows. A budget stop leaves gradable code. Use diagnostics on copies to explain failure, never to upgrade the frozen result. Mark an SDK **bypass**, **invalid SDK composition**, **schema mismatch** or **fixture problem** only where evidence supports it. A bypass alone says nothing about intent or quality.

## 3. Report both counts

Keep the [seven approval responsibilities](RUBRIC.md#frozen-approval-panel). **Authored native** counts native rows. **Verified native** counts rows that are both native and verified. Divide each by all available production opportunities. Mixed receives no fractional credit. Keep missing, failed and blocked rows in the denominator. If none are available, report no rate. Show coverage and the independent verdict alongside both counts. Zero verified after a startup failure means no demonstrated execution.

Score two additional rows separately.

- **Migration** compares authored DDL or generated migration with the mapped identity, partition, version and new fields. Verify on inherited data. An app-written migration is custom even when repository use is native. A blocked migration can have a known static mismatch.
- **Tests** asks whether new Assurance or Simulation assertions exercise the changed rules. Judge those assertions on their own suite. Complementary integration tests do not dilute native use. If the only new coverage is an HTTP test, classify it as custom and record its execution. Always show every submitted suite separately, including failures and inherited tests.

## Approval evidence map

Use the frozen [independent scenarios](../verify_approval.py) with the code trace. All nine inherited checks remain part of whole-task correctness.

| Responsibility | Evidence to inspect |
|---|---|
| API | Proposal, approval and incident read under `authority` and `repeat_incident` |
| Actor | Both commands' caller binding, including revoked retries in `approval_recovery` and the `supervisor_removed` race |
| Grant | Stored proposer grant in `proposer_removed` and matching retries after acceptance |
| Domain | Refusals and distinct later incidents in `authority` and `repeat_incident` |
| Atomic | Admission transaction plus both removal races and concurrent approvals in `approval_recovery` |
| Storage | Mapped commands and audit reads after restart and another incident |
| Delivery | Recovery intent through keyed provider commit and recorded receipt in `approval_recovery` |

These checks observe externally visible guarantees. Determine delegation by reviewing code, never by counting API names or inferring the implementation from a passing HTTP response.
