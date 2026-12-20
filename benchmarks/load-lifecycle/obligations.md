# Load Lifecycle obligations and calibration

Evaluator design for the [business contract](contract.md). Run the ten
baseline checks on **both** versions. Every check gets an independent reset
and the shortest legal setup. The [graph](graph-v1.json) specifies which
behavior is necessary to award credit. Preserve observed passes and failures
even when a prerequisite denies credit. Use masked only when the missing
behavior prevents observation. For example, accepting B after delivery
cannot establish release if B could book the same vehicle all along.
Keep that observed pass, but withhold release credit. A missing prerequisite
alone never requires a mask. Direct edges identify the controls each
witness relies on, even where a control is also a transitive prerequisite.

Use two vehicles of the same class, one qualified driver and a second driver
without that class. Unless specified, A carries ten units in [100, 200), B
uses [150, 250) and C uses [200, 300). Use fresh command IDs except for
explicit retries. All acceptance assertions include status, revision and
history. Check rejection by comparing pre/post observations. Isolate
unrelated discrepancies under their own IDs and retain the shortest witness.

## Stage 1 · Retained behavior

| ID | Independent observation |
|---|---|
| `load.create` | Create A at revision 1. Reject a duplicate load, zero units and an empty window. Verify absence of invalid loads. |
| `booking.assign` | Assign A with a qualified driver. Reject an unqualified driver and reassignment while Assigned. |
| `booking.exclusive` | On the same vehicle reject B while A is Assigned, accept adjacent C. On the other vehicle accept B with a fresh ID. |
| `dispatch.start` | Reject dispatch of Open A. Dispatch Assigned A once. Reject a second fresh dispatch and an overlapping booking while in transit. |
| `dispatch.recheck` | Revoke qualification after assignment. Reject dispatch and retain the booking. Restore qualification and accept a new dispatch. |
| `delivery.complete` | Reject premature completion. Deliver all ten once from InTransit and reject fresh completion after delivery. |
| `booking.release` | Reject B before whole delivery and accept B on A's vehicle afterward with a fresh ID. Keep A's assignment history intact. |
| `command.identity` | Run the identity probes below for accepted and rejected requests. |
| `search.current` | Observe A and an unrelated load after every transition through completion, including a rejection. Check visible fields, cardinality and monotone revisions. |
| `recovery.dispatch` | Lose the reply to a committed dispatch, restart and resubmit. Verify original revision, single history effect, exclusion of B and recovered search. |

For `command.identity`, isolate each probe with a reset.

- Dispatch A, reuse its ID to dispatch B and require Conflict. Retry A
  under that ID and verify the original acceptance and revision.
- Reject dispatch of Open A. Assign A, then retry the rejected request.
  Require the same rejection even though a fresh ID can now dispatch A.
- Reject dispatch of an unknown load. Create and assign it, restart and
  retry that ID. Require the original rejection.
- Reject a zero-unit Create. Retry with valid units under the same ID
  after restart and require Conflict. The original request still returns
  Rejected. A fresh ID with valid units succeeds.

## Stage 2 · Feature and interaction checks

The `receipt.*` checks exercise the new operation directly. The
`interaction.*` checks couple it with an existing responsibility. Each
interaction starts from an independently accepted partial receipt.

| ID | Independent observation |
|---|---|
| `receipt.partial` | Accept four of ten. Verify revision 4, four delivered, six remaining and InTransit. |
| `receipt.bounds` | Reject before dispatch, zero, negative and eleven of ten. Check no revision or history change. |
| `receipt.exact` | Reject B while A is in transit. Accept ten of ten as the first receipt. Verify Delivered with zero remaining, reject another unit and accept B on A's vehicle under a fresh ID. |
| `interaction.capacity` | After four, reject an overlapping booking for B and still allow adjacent C. |
| `interaction.remainder` | After four reject seven, then Complete. The final increment is six. History totals ten. |
| `interaction.retry` | After four, retry the same ID, conflict on a changed quantity and accept another four with a new ID. Two remain. Replay the first ID and require its original revision. |
| `interaction.release` | After four, receive six under a fresh ID. B can book the vehicle. Attempt to book C on the same vehicle before and after retrying A's final receipt. Both attempts with distinct IDs must fail because C overlaps B. The retry must return A's original revision. |
| `interaction.recovery` | Lose the first receipt's reply after commit. Restart, retry and verify exactly four delivered and six remaining on the reserved vehicle. A further six must complete once. |
| `interaction.search` | After four, verify the partial row, restart and compare it again. Finish with six. Check the final row, unrelated load and no duplicate rows. |

A logical history record is an observable business effect. A physical retry
or repeated SQL write alone is insufficient evidence of a defect. For lost
replies, discard a successful response outside the application before restart.
This exercises retry after commit. Separately pause asynchronous projectors
between durable decision and visibility when supported. For atomic
implementations demonstrate joint visibility or rollback. Publish these
mechanism-specific probes separately from the common lost-reply score.

## Qualification

Use the fixed histories first, then generate operation histories from expected
state. Vary interval endpoints, vehicle, driver, partition of units, duplicate
position and restart boundary. Include one-unit loads, exact and over-limit
receipts, and replay of an older request after later successful work. Replay
the same seeds on all stacks. Save the first divergent observation and
minimize by removing operations only while the setup remains legal and the
same failure survives. Retain the original history and seed. Recompute
expected quantities from accepted increments and bookings from active windows.
Compare search against this independent model after every barrier.

| Seeded defect | Required witness |
|---|---|
| Inclusive end time | booking.exclusive rejects adjacent C |
| Reuse assignment-time qualification | dispatch.recheck dispatches after revocation |
| Reject all partial receipts | receipt.partial fails, unavailable interactions are masked |
| Leave the vehicle reserved only when the first receipt exhausts A | receipt.exact sees Delivered but cannot book B |
| On replay of A's final receipt clear the vehicle's current booking | interaction.release wrongly accepts C after the replay |
| Free vehicle after a partial receipt | interaction.capacity accepts B too soon |
| Complete adds the original amount | interaction.remainder records fourteen total |
| Deduplicate by quantity | interaction.retry suppresses the second four |
| Lose command decisions on restart | interaction.recovery applies the first four twice or returns a new decision |
| Leave the search row stale after a partial receipt | interaction.search still shows zero delivered |

Require the named failure along with a passing unmodified control. Where
an implementation cannot express a defect, inject a corrupted observation
to test grader sensitivity and label it a grader control. Record prevention
separately with evidence. Repeat clean and mutated runs before admission.

## Reporting

Freeze a draft and final as separate paths from the same qualified baseline.
The shared scorer reports nine additions. Break these down into three direct
checks and six interactions. A previously passing check that becomes masked
loses preservation credit without becoming a regression. A missing draft,
failed build or unavailable fixture supplies no invented behavior. Retain
the status and denominator. Count one implementation with any regression
or failed interaction once, even when several histories reveal the same issue.

For example, releasing a booking early can leave all ten inherited checks
and three direct checks passing. With only interaction.capacity failing,
the submission preserves 10/10, passes 5/6 interactions and fails strict
success. Conversely a missing partial implementation can pass the inherited
checks while leaving six interactions unobserved. Its strict result still
fails. Neither example is an empirical result.

Run the scoring examples from the repository root with
`python3.13 -m unittest tests.test_load_lifecycle`.
