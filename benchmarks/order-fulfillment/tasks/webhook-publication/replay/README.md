# W9 · Authorized shipment replay during live delivery

The [contract](task.md), [independent grader](qualify_replay.py) and
[oracle tests](test_replay.py) were frozen at `787fe65c2` before implementation.
All three start from the pinned W8 trees. Only the Cohesive reference
updates its SDK, to the local evaluation release `0.1.0-eval.a38aeca5`.

A receives five events before B joins and three during replay. The second
shipment is the exclusive lower bound. Enrollment ends the historical
interval and starts live delivery. B requests both topics and has a
shipment-only grant. A receives v1 and B receives v2. Identity is checked
against A's actual HTTP headers and both decoded bodies. A signature is
verified against the intended recipient's credential on every attempt.

| Observation | All shipments | Final shipments only |
| --- | --- | --- |
| B's historical shipments | Partial, independent single | Independent single |
| Reply deliberately withheld | Partial | Independent single |
| B can acknowledge during the hold | Historical single, unrelated live shipment | Both live shipments |
| Successor on the held order | Waits for partial acknowledgement | Delivered live |
| Distinct B effects after recovery | 4 | 3 |
| A's HTTP sends for 8 events | 8 | 8 |

The sender is killed with the reply outstanding. B must retry after replacement
before the hold is released. Retries keep the original bytes and event ID.
The grader rejects even a failed attempt outside B's grant and checks for
missing history and denied redelivery on excluded IDs. Both receivers must
stay quiet after a second restart. A receiver's deduplicated effect count
alone cannot satisfy the no-repeat assertion.

## What changed

| Reference | Production LOC | How enrollment works |
| --- | ---: | --- |
| [Conventional C#](conventional.patch) | 917 → 975 (+58) | Retain shipments after acknowledgement. Resolve the boundary in the outbox and append B only to selected later rows in one transaction. |
| [Cohesive](cohesive.patch) | 1,024 → 1,029 (+5) | Check the grant and declare the exclusive event ID on B's shipment subscription. The SDK handles historical and live delivery. |
| [Alchemy](alchemy.patch) | 675 → 735 (+60) | Stamp shipment events with an ordering position and retain their facts on each aggregate. An enrollment command queues selected notices for B alongside live notices. |

The conventional application uses [Enrollment.cs](Enrollment.cs) to validate
the grant and pin enrollment in the same transaction as initial delivery
state. Alchemy uses stable command IDs for each order and writes its
enrollment marker after queuing the selected notices.

The Cohesive application checks that the requested boundary matches the
authorized shipment-only grant before registering the subscriber. It then
applies the position to the W8 subscription, keeping its event-time filter,
signing, payload version and destination.

```csharp
var shipments = shipping.Ship.Subscribe(
    subscriber.Id == "customer" ? "customer" : $"ship/{subscriber.Id}", shipping.Shipped);
if (replay is not null) shipments = shipments.After(new(replay));
```

PostgreSQL resolves the retained emission by index, checks its scope and
typed event contract, and pins the position to the consumer. The boundary
itself need not pass the filter. Matching events later in the same commit
remain eligible on retry. The reader resumes with ordinary per-order
checkpoints. The application no longer scans the log, seeds cursor rows or
maintains a separate enrollment table.

The [application counts](complexity.csv) use the
[W2 method](../subscriptions/README.md#application-complexity). The first
Cohesive reference at `139e75be1` added 70 production lines. This revision
removes 65 of those lines. Separately, the SDK change adds 68 net production
lines across four C# files. These are developer references. No author
sessions or token measurements were involved.

## Checks and limits

The [evidence](results.json) includes unchanged W8 baselines, W9 and its
fresh reconstruction, W1–W8 grades, credential controls and the four
[deliberate defects](check_replay.py).

* The unchanged conventional and Alchemy applications never started replay.
  Cohesive included an excluded historical shipment. All three accepted a
  request earlier than the grant.
* Re-enqueuing A failed `existing/duplicate-send`. Omitting the start
  position failed `audience/b/older`. Ignoring the history grant failed
  `grant/earlier`. Replacing an event ID failed `replay/original-id`.
* The final-only schedule also tests startup with an overbroad request, a
  missing grant and an unknown shipment. After each refusal both receiver
  logs must be unchanged.

All three references passed both W9 schedules twice on independently
reconstructed trees. Each also passed the cumulative W1–W8 checks, including
310 lifecycle checks and all four subscription schedules. The 22 grader
tests and five native Alchemy tests passed. The SDK suite selected for
this change passed 428 tests, including live PostgreSQL coverage. An initial
local shell launcher failed on an empty argument list before producing a
grade. The fixtures were discarded and the unchanged grader rerun.

These checks cover new enrollment. On restart the original boundary must
still be retained. Adding, changing or removing the boundary on a bound
consumer is rejected. Use a new identity for a different position. The
test does not migrate a consumer seeded by the earlier manual implementation.

All history is generated with the W9 applications on restored databases.
The test does not recover records already discarded by earlier applications.
It assumes one sender and settled pre-enrollment writes. Replay overlaps
live traffic after restart. Concurrent provisioning, retention, arbitrary
endpoints inside history and crashes during enrollment are outside the check.
The Alchemy position is allocated before command completion and the test
uses sequential historical writes. It establishes no cross-order commit
ordering for concurrent transactions. The reference retains unbounded
history and scans the member aggregates at enrollment. The C# references
also retain unbounded shipments. Only the purposely stalled pair may retry
in these controlled schedules. This is no general exactly-once guarantee.

## Reproduction

Follow [W8 setup](../filters/README.md#reproduction). Keep `parents` for
the W2 archive root and `next` for the W8 applications. Preparation checks
the W8 tree digest before applying the overlay. Use fresh output directories.
Supply `feed` with the 23 packages and dependency manifest for W9. Use the
[W3 packaging recipe](../signing/README.md#reproduction) with SDK revision
`a38aeca5c75f73fbdd84f38fd0c1933b6a492235` and version `0.1.0-eval.a38aeca5`.
Use the recorded feed for exact reproduction since repacking can change
archive hashes.

```sh
r="$w/replay"
w9="$scratch/w9"
mkdir -p "$w9"
python3.11 "$r/test_replay.py"
python3.11 "$r/prepare_replay.py" cohesive "$next/cohesive" "$w9/cohesive" --feed "$feed"
for arm in conventional alchemy; do
  python3.11 "$r/prepare_replay.py" "$arm" "$next/$arm" "$w9/$arm"
done
for arm in conventional cohesive alchemy; do
  python3.11 "$r/qualify_replay.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm.json"
  python3.11 "$w/filters/qualify_filters.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w8.json"
  python3.11 "$w/versions/qualify_versions.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w7.json"
  python3.11 "$w/redelivery/qualify_redelivery.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w6.json"
  python3.11 "$w/ordering/qualify_ordering.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w5.json"
  python3.11 "$w/isolation/qualify_isolation.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w4.json"
  python3.11 "$w/signing/qualify_signing.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w3.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w2.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$w9/$arm" "$w9/$arm-w1.json"
done
python3.11 "$w/signing/check_configuration.py" "$parents" "$w9"
python3.11 "$r/check_replay.py" "$parents" "$w9" "$w9/controls"
```

Use each W8 tree directly in the W9 grader for the negative baseline.
For the repeat, reconstruct each W9 tree separately and run the W9 grader
on that copy.
