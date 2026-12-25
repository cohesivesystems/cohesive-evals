# I7.4 · Expiry of planning dates

[Issue #505](https://github.com/cohesivesystems/cohesive-evals/issues/505) · [Product request](task.md) · [I7.3](../partner-explanations/README.md) · [Checks](freshness_checks.py)

Development references only. Keep author inputs separate from the
expected decisions, fault panel and implementation patches. No author
sessions or v1 scoring changes.

## A clock tick changes the winner

A console operator's first service-class assignment enrolls the order in
`date/v2`. Unclassified orders and earlier revisions keep `date/v1`.
A missing publication time stays unknown. The 24-hour clock starts when
planning issues the date, even if it arrives later. The interval includes
the first second and excludes the last endpoint.

| Frozen time | Expedited order, revision 14 | Ordinary order, revision 3 |
|---|---|---|
| 23:59:59 | Planning 905, Feb 16 | No date, planning excluded |
| 24:00:00 after restart | Partner 11, Feb 11 | No date, planning excluded |
| 24:00:01 | Partner 11, Feb 11 | No date, planning excluded |

The same revision has two answers. The grader reproduces each one with
its revision and evaluation instant after a second restart. This is an
evaluation of recorded proposals at a specified time. It does not record
which decisions operators actually saw. The test-only [clock](FixtureClock.cs)
is controlled outside HTTP. Polling and retry timers retain real time.

## Implementations

| Responsibility | [Conventional](conventional/binding.patch) | [Cohesive](cohesive/binding.patch) |
|---|---|---|
| Eligibility | Test service and time in the shared date selector | Attach `When` and `FreshFor` to the planning source |
| Change class | Authorized single-row update | Authorized atomic Process and transition |
| Keep history | Extend the table, view and trigger projection | Supply the previous audit declaration and legacy defaults to `ExtendAuditAsync` |
| Explain | Retrieve one revision and run the selector | Read one bounded snapshot and call `Explain` with the chosen instant |

Both applications own validation, the service endpoint, the source
timestamp write and selection between rule versions. Cohesive also
declares an ingestion checkpoint migration from the prior compiled
command. Its PostgreSQL audit upgrade locks the source and rewrites the
stored snapshots to append two fields. Use a drained writer during this
migration. No latency or scaling measurements were made.

## Qualification

[Conventional evidence](conventional-results.json) · [Cohesive evidence](cohesive-results.json)

Each I7.3 binary prepares its own earlier cursors and a database with ten
decisions on one order and two on another. The grader checks authorization,
a missing timestamp, a class switch without resubmission, an identical
retry, a conflicting timestamp, an unrelated note update, late and future
proposals, a newer partner date under a promise, release, no fallback,
a second promise spanning expiry, stock and all ten prior decisions.

| Deliberate fault | Required first failure |
|---|---|
| Persist every classification as expedited | `ordinary` |
| Keep planning eligible for one extra second | `boundary` |
| Drop the date timestamp on a note-only edit | `before` |
| Ignore an altered timestamp in a retry | `same/time` |
| Evaluate historical answers at the current time | `as-of/1800086399` |

An initial control removed a Cohesive requirement and its audit dependency.
Startup rejected the extra migration default. That failure earns no
behavioral credit. Both final panels use the same incorrect classification
write. Each variant must build, start and reach its named assertion.
The recorded runs used parallel, isolated restores for current and earlier
checks. Their application hashes were matched before combining results.
The standalone command runs them sequentially.

## Reproduce

Continue from [I7.3](../partner-explanations/README.md#reproduce) with
the matching I7.2, I7.1 and A2 fixtures. The runner verifies the
[SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-542b8ce4)
and relocks a disposable copy of the application.

```sh
gh release download eval-sdk-542b8ce4 --repo cohesivesystems/cohesive --dir "$scratch/freshness-sdk"
python3.11 -m unittest discover -s "$tasks/partner-freshness"
python3.11 "$tasks/partner-freshness/qualify_freshness.py" \
  "$scratch/explanation-conventional" "$scratch/precedence-conventional" \
  "$scratch/release-conventional" "$scratch/conventional" "$scratch/freshness-conventional"
python3.11 "$tasks/partner-freshness/qualify_freshness.py" \
  "$scratch/explanation-cohesive" "$scratch/precedence-cohesive" \
  "$scratch/release-cohesive" "$scratch/postgres" "$scratch/freshness-cohesive" \
  --sdk "$scratch/freshness-sdk"
```
