# I6 · Isolate invalid carton records and accept corrections

[Request](task.md) · [I5 parent](../partner-formats/README.md) · [Checks](correction_checks.py) · [Runner](qualify_corrections.py)

A bad pack can appear in the middle of a page. Operators need to see
the issue, receive usable neighbors and accept a retransmission under the
same revision. A repeat must preserve the original order and its history.

## Implementation

Both applications [validate packs](common/CartonPage.cs) before publishing.
They check both factors and multiply as 64-bit integers. Only local
normalization can set the issue code. The exposed JSON ignores that field.

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Choose which records reach intake | [Loop in PartnerSource](conventional/binding.patch) | [Typed carton registration](cohesive/binding.patch) |
| Retain the first reason and resolve a correction | [Application SQL](conventional/CartonIssues.cs) | SDK PostgreSQL issue store |
| Authorize and read one issue | [Endpoint with a console check](conventional/CartonReview.cs) | Feed lookup bound to the console policy |
| Advance after all writes | Existing I4 progress row | I4 cursor ledger with the isolation mapping |

The Cohesive registration on SDK `ef97088c` replaces the earlier
application wrapper and classifier from `a9a086ee`.

```csharp
Feed<CartonPage>(cartons, "cartons/v1", page => page.Normalize(), page => page.Continuation)
    .IsolateInvalid(row => row.ExternalId, row => row.Revision, row => row.Issue)
    .Live(new CursorPost("/changes", "after"),
        every: TimeSpan.FromMilliseconds(cartons.GetValue<int>("IntervalMs")))
    .ExposeIssues("/partners/{source}/issues", require: "ingestion.review",
        project: (key, issue) => new
        {
            partner = key.Address.Source, externalId = key.RecordId,
            revision = key.Revision, issue.Reason, issue.Resolved
        });
```

The provider contract records the three property names. The first successful
advance pins them on the inherited I5 cursor. A changed mapping requires an
explicit migration. The SDK cannot detect changes to the meaning of a field.
The app registers the primary data source, calls `AddPostgresIngestion`,
migrates before startup and maps `MapIngestionIssues`. The fixture supplies
the principal and translates authentication challenges into HTTP status
codes. The app declares who can inspect issues and the response shape.

Order publication, issue storage and checkpointing commit separately in
both references. Replaying a page relies on idempotent intake. Every valid
carton attempts resolution even if it never had an issue.

## Independent schedule

I5 creates two distinct orders named `ext-17`, then consumes the carton
partner's revision 2. The new binary inherits the orders, receipts and
a real POST cursor. Every variant gets its own restore. The [source](corrections.py)
uses the I5 HTTP implementation and records requested tokens privately.

| Step | Warehouse observation | Open issues | Free units |
|---|---|---:|---:|
| Upgrade | Original site holds 2 units and carton site holds 1 | 0 | 4 |
| Mixed page | Accept 18 and 20 around a zero count on 17 and overflow on 19 | 2 | 2 |
| Invalid-only page | Two negative factors on 18, bad 17 repeated, no business writes | 3 | 2 |
| Kill and restart | Resume at the correction with all three issues visible | 3 | 2 |
| Correct 17 at revision 3 | Increase from 1 to 3, resolve only 17 | 2 | 0 |
| Lose checkpoint, replay and repeat | Preserve every order, stock and reservation row version and the resolved issue | 2 | 0 |

The second SIGKILL occurs while a deferred PostgreSQL trigger blocks
the checkpoint commit. The grader verifies public changes first and
terminates the trapped backend to force rollback. The expected page
indices after upgrade are `1, 2, 3, 3, 4`. The last page repeats both
the correction and the invalid record. The grader checks original push
receipts, stock-to-order attribution and history as well as balances.

## Deliberate defects

| Defect per reference | Required first failure |
|---|---|
| Truncate the mixed page | `mixed/balance` |
| Silently discard the overflow | `mixed/issue-19` |
| Leak another partner's issue | `mixed/other` |
| Let an integration actor inspect issues | `access/ACTIVITY_Bot` |
| Report a corrected issue as still open | `corrected/issue-17` |

The wrong-source control redirects the lookup argument in the conventional
endpoint and the route value before SDK lookup in Cohesive. Both unresolved
controls corrupt the public projection. Separate crash checks exercise
the durable update itself.

A failed build, unavailable fixture or missed crash window cannot satisfy
a control. The SDK tests separately cover failed issue writes, refused
corrections and PostgreSQL receipt scope. I6 assumes a single ordered
consumer and an identifiable, well-formed record. It excludes raw payload
retention, operator resubmission and multi-writer correction races.

## Additional crash checks

[Issue-write probes](loss_checks.py) restore the same opening and block
the first issue insert, then the correction's resolution update. Terminate
the app and the trapped PostgreSQL backend at each barrier. The insert
failure must preserve the first valid neighbor without acknowledging the
page. The resolution failure must leave the correction committed and the
issue visibly open. Replaying it must resolve the issue without rewriting
business rows. Expect page indices `1, 1, 2, 3, 3`. These probes are separate
from the fixed I6 grade and use the two references' issue table names.

## Results

[Conventional](conventional-results.json) and [Cohesive](cohesive-results.json)
passed with one resolved issue and two open. All ten planted defects
failed at the required checks. The [additional fault results](loss-results.json)
match across both references. Each binary also passed I1–I5 on separate
restores, including the three earlier crash windows, attribution, history
and 310 cancellation observations. All 15 I2–I6 grader and fixture tests
passed. These are reference checks without authoring or performance scores.

## Reproduce

[Qualify I5](../partner-formats/README.md#reproduce) first. Keep the same
shell, repository root and scratch directory. Put the pinned evaluation
feed's manifest and 25 packages together in `$scratch/corrections-sdk`.
The runner checks the manifest digest and relocks the copy offline.

```sh
python3.11 -m unittest discover -s "$tasks/partner-corrections"
python3.11 "$tasks/partner-corrections/qualify_corrections.py" \
    "$scratch/formats-conventional" "$scratch/conventional" "$scratch/corrections-conventional"
python3.11 "$tasks/partner-corrections/qualify_corrections.py" \
    "$scratch/formats-cohesive" "$scratch/postgres" "$scratch/corrections-cohesive" --sdk "$scratch/corrections-sdk"
python3.11 "$tasks/partner-corrections/loss_checks.py" "$scratch/corrections-conventional"
python3.11 "$tasks/partner-corrections/loss_checks.py" "$scratch/corrections-cohesive"
```
