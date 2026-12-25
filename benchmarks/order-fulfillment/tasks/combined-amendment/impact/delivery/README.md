# C4 · Deliver the warehouse change the operator previewed

[Contract](task.md) · [Independent checks](delivery_checks.py) · [Qualification](qualify_c4.py) · [Receiver observations](results.json)

The contract and independent checks were committed at `9bcc0c964` before
the three reference patches. Each started from its own [C3](../README.md)
application and two sealed PostgreSQL restores. Cohesive uses the
[durable publication replay](../publication/README.md) on SDK
`0.1.0-eval.375f76b5`. No SDK or package changes were needed in C4.

All three references passed the seven C4 scenarios and 19 inherited C3
forecasts with their 19 forged-hint repetitions. Per reference the receiver
recorded 12 logical deliveries across 13 attempts. Only the lost zone reply
required another attempt. All three injected commit failures returned 500
and produced zero customer attempts. Both live negative controls failed at
the intended assertions.

## What a customer sees

| Starting order and action | Predicted and observed recipients |
|---|---|
| Revision 9, west → east, base | all, leaving, zone |
| Revision 9, west → east, preferred | all, leaving |
| Revision 9, west → east, quiet | None, assignment accepted |
| Revision 9, west → east, split capabilities | None, 409 and assignment unchanged |
| Revision 10, east → east, owner changes | None, new owner visible |
| Same order, east → central, base | all, transfer |
| Same database after restart, central → east, preferred | all, return |
| Separate revision 10 restore, east → central, preferred | all, transfer, zone |
| Deferred commit failure | No attempt, original warehouse and owner after restart |

Two checks distinguish event-time selection from evaluating today's filters
at delivery. First, zone records a west → east event but loses its response.
The host dies after the other two subscribers acknowledge. On restart zone
only watches central. It must still receive the original east event again
under the original key. Second, adding central to zone's interests must not
send an already committed east → central event. A subsequent assignment
uses the new filters. The independent receiver records every attempt and
deduplicates by destination and event ID.

## Implementation responsibilities

| Reference | Shared preview logic | Durable ownership and retry | Application diff |
|---|---|---|---:|
| [Conventional C#](conventional.patch) | Same planner with the locked assignment | PostgreSQL transaction inserts one message per recipient. A hosted sender removes each after 204. | +102 / −5 |
| [Alchemy](alchemy.patch) | Same typed planner and aggregate assignment | Assigned carries move identity, original facts and recipients. Received events clear individual obligations. An Effect policy sends them and startup resumes pending work. | +89 / −14 |
| [Cohesive](cohesive.patch) | Same transition, provider selector and typed predicates | Atomic Process stages the move, hosted SDK subscriptions filter and send, durable per-subject cursors track acknowledgements. The application retains subscription editions. | +90 / −26 |

The diff counts use `git apply --numstat` on each application patch.
The Cohesive starting point already had transactional event capture.
These are reference implementations, with no model sessions, timing,
quality score or cost comparison.

### Cohesive policy replay

The [versioned policy replay](policy/README.md) uses one declared recipient set
for preview and committed delivery. It retains the original comparison and
records fresh qualification separately.

### Initial Cohesive implementation

The application uses a content hash of the destination and subscriptions
to scope each immutable move topic and its reader names. It stores those
configurations and re-registers their readers at startup. Thus an old
obligation can finish while a new reader skips the old topic. The same
typed filters drive preview and delivery. Each stored edition adds readers
even after its last pending delivery, and an unrelated subscription edit
creates a new edition. SDK support for binding a recipient set at commit
and retiring drained editions would remove that lifecycle work.

Two earlier Cohesive attempts failed during startup. The expression compiler
rejected a captured configuration string. Persisting it as a new order field
then changed the inherited ingestion fingerprint and failed checkpoint
validation. Scoping the event topic keeps that metadata out of the order and
preserves the existing ingestion checkpoint. Both are setup failures.
The final run uses the original contract and restores.

## Boundaries and reproduction

Use Python 3.11 and the same offline Docker images as C3. Each input
directory contains its qualified reference, result.json and both dumps.
The runner checks source and archive hashes, applies a patch to a copy,
runs C3 and restores the input afresh for each C4 case.

```sh
python3.11 qualify_c4.py conventional "$conv" "$work/conventional"
python3.11 qualify_c4.py alchemy "$alc" "$work/alchemy"
python3.11 qualify_c4.py cohesive "$publication" "$work/cohesive"
python3.11 check_faults.py "$conv" "$work/controls"
python3.11 -m unittest discover -s .
```

The [controls](check_faults.py) apply two deliberate defects independently
to the conventional sender. The deferred abort exposes premature delivery.
Changing a key across restart breaks identity even if the HTTP status is
successful. Unit checks also challenge targeting, payload mutation and
duplicate sends to acknowledged subscribers.

The live checks use one host at a time and a local HTTP receiver. They
exercise filter changes with stable destinations and grants. Revocation,
multiple competing workers, retention limits, live provider reservations
and exactly-once transport remain outside this qualification. The tests
retain observations from independent application restores. They do not
produce a single post-C4 promotion checkpoint.
