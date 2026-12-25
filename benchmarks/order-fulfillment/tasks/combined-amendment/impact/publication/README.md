# C3 · Preview and publish one warehouse change

[Application patch](publication.patch) · [Preview checks](run_publication.py) · [Live checks](verify_publication.py) · [Evidence](results.json)

This Cohesive replay upgrades the [single assignment replay](../assignment/README.md)
at `eb86bcd5a` to SDK `0.1.0-eval.375f76b5`. C3's contract, oracle, two
parent databases and other references stay frozen. Publication checks are
additional evidence for the new binding. They do not affect earlier grades.

## Application change

The assignment transition owns the watched field and event projection.
The Process uses its underlying transition and the impact endpoint uses
its offline decision. The existing planner receives `AssignmentChange.Subscribe`.

```csharp
internal readonly TransitionChange<AcceptedOrder, WarehouseEdit, bool, WarehouseChange> AssignmentChange =
    domain.Intake.Transition<WarehouseEdit, bool>(new("intake/assign"), new("1"), t => t
        .Set(x => x.Warehouse, (_, edit) => edit.Warehouse)
        .Set(x => x.WarehouseOwner, (_, edit) => edit.Operator)
        .Return(true))
    .WhenChanged(
        order => order.Warehouse, domain.Intake.Event<WarehouseChange>(),
        (before, after) => new WarehouseChange(before.Partner, before.Warehouse, after.Warehouse));
```

The application constructs the partner service before registering storage.
After the intake mapping it opts into publication for this partition.

```csharp
storage.PublishChanges(domain.Intake, Intake.AssignmentChange, FulfillmentStoragePolicy.LocalPartition,
    PostgresSchemaInitialization.CreateIfMissing);
```

The SDK compares the locked snapshot with the saved state at the assignment
step. It stages an event only on a warehouse change and writes the outbox
inside the same PostgreSQL transaction. The application patch adds 11 lines
and removes 10. The planner stays at 60 lines. This adds durable capture to
a preview-only projection without a second mapper or an application outbox writer.

The app still owns authorization, policy and the actual field semantics.
The SDK binding supports one projection per existing-row transition in a
sequential atomic Process. Unrelated writes bypass it. The log records moves
independently of provider availability. Eligibility to contact recipients
is a separate decision. No live network delivery was enabled here.

## Results

All 19 scheduled previews and their 19 forged-hint repetitions passed.
The complete responses matched both previous applications. The database
witness covered the original objects plus commits, emission IDs, delivery
positions, subscribers and the commit sequence. No preview changed them.
No unexpected calls reached the external witness. Both controls failed
as expected when preference was omitted or the preview probed a provider.

The inherited upgrade and all five C2 assignments passed. Another five
isolated restores checked durable publication, then restarted the application
on the same database and repeated the accepted assignment.

| Current revision | Decision | Actor | Warehouse | Events per restore |
|---|---|---|---|---:|
| 9 | 7 | A and B separately | west → east | 1 |
| 10 | 7 | A | east unchanged | 0 |
| 10 | 7 | B | east unchanged, owner changed | 0 |
| 10 | 10 | B | east → central | 1 |

Each retry returned 204 and preserved the complete original log and identity
index. The two revision 9 restores start from the same entity version and
produce the same move identity in separate databases. No test infers
exactly-once transport or general command deduplication from these results.

## Reproduction

Use the C1 Cohesive handoff, C2 grade, and previous assignment grade with
its qualified reference. Unpack the SDK packages and dependency manifest
together into the offline feed. Use fresh directories for each grade.

```sh
python3.11 run_publication.py "$first" "$second" "$previous" "$feed" "$out"
python3.11 verify_publication.py "$first" "$second" "$out"
python3.11 -m unittest discover -s .
```

Both controls must exit 1 with the named behavioral mismatches in the
evidence. A build or setup failure is inconclusive.

```sh
python3.11 run_publication.py "$first" "$second" "$previous" "$feed" "$out-preference" --control preference
python3.11 run_publication.py "$first" "$second" "$previous" "$feed" "$out-probe" --control probe
```
