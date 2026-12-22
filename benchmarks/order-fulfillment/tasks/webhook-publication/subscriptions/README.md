# W2 · Event choices for two customers

[Contract](task.md) · [Verification](qualify_subscriptions.py) · [Evidence](results.json) · [W1](../README.md)

This development replay starts from the three W1 sources at `291d07b22`. The [preparation step](../prepare_webhooks.py) verifies the source digest of each predecessor before applying the W2 overlay. The SDK stays on [10b9304c](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-10b9304c). Each schedule restores its arm's original remainder database. This measures fixed subscriptions on a clean branch. It does not exercise an in-place change to a live customer's permissions or subscriptions.

All three references passed the four W2 schedules. Each recorded 16 delivery attempts and eight distinct customer commits, with no unauthorized attempts or activity on the final restart. Each also passed the W1 rollback and lost-reply checks and all 310 inherited observations. All three defective variants failed at the intended assertions.

The application sources and independent checks match the earlier W2 run at `e601e6ceb`. For Cohesive the SDK packages and lockfile changed. The new reader holds one PostgreSQL session per active subscription. Each customer and event pair has its own name and cursor. To replace an older reader, [drain it and verify its existing binding first](../README.md#upgrading-the-subscriber).

The additional Cohesive upgrade used the original W1 manual sender with an outstanding acknowledgement, then installed W2 under the single-customer configuration. The replacement recovered both events with their original IDs and payloads.

## What was tested

The [grader](qualify_subscriptions.py) enumerates expected recipients separately from the provisioned lists. A single customer preference cannot authorize a delivery. The two processes running the W1 receiver have separate ledgers. Every attempt must match its destination and public payload, including attempts before the sender is killed. Both recipients must see the same business event ID, each may commit it once, and a retry must retain the original ID.

| Schedule | A receives | B receives |
|---|---|---|
| Shared shipment | Shipment and draft cancellation | Shipment |
| Split choices | Shipment | Draft cancellation |
| Shared cancellation | Draft cancellation | Shipment and draft cancellation |
| Explicit empty list | Nothing | Nothing |

The task and initial checks were frozen in `c82465948`. The final pass also exercises the existing distinction between granting a release, returning the reserved balance and cancelling a draft. Only the last operation is a draft cancellation. A separate run with no W2 configuration exercises the original W1 delivery, rollback and five remainder schedules.

The [controls](check_controls.py) remove the authorization check in Cohesive, ignore the customer's request in conventional C# and assign different event IDs per recipient in Alchemy. A build failure, setup failure or unrelated assertion cannot qualify a control.

## Responsibility by implementation

| Application | Select and deliver | Remember acknowledgement |
|---|---|---|
| [Conventional](conventional.patch) | Store the selected customer IDs in the PostgreSQL outbox alongside the business update. Recheck each recipient before sending. | Remove each acknowledged ID and delete the last completed row. |
| [Cohesive](cohesive.patch) | Bind an SDK webhook for each allowed customer and event pair. Both commands write through the same command store. | The SDK maintains separate durable cursors per subscription and subject. |
| [Native Alchemy](alchemy.patch) | Evolve the aggregate's pending notices from Shipped and DraftCancelled. A policy invokes a typed external system that selects destinations. | Confirm the event in the aggregate after all its selected destinations acknowledge. One failed recipient can cause retries to healthy recipients. |

The two C# references share the [trusted configuration parser](Subscribers.cs). Alchemy uses Zod. Each application owns the decision to intersect grants and requests. The Cohesive model owns event contracts, atomic publication and subscription progress. Deployment must keep subscriber names stable. W2 does not promise isolated progress during a prolonged outage, which belongs to W4.

### Remaining Cohesive work

The W1 typed shipment route accepts a JSON body. The draft cancellation route has no body. During the original replay on `e4781078`, preparing `Command<Unit, CancellationOutcome>` failed at startup because the SDK classified Unit as opaque. The tested fallback binds a typed `CancelDraft` from the route ID and explicitly executes the command with an operation context, concurrency retry and response mapping. A parameterless command declaration and a matching bodyless endpoint binding would remove that code. The ordinary parameterless transition already used this shape before W2.

## Reproduction

Use the [W1 prerequisites](../README.md#reproduction) through the pair build and both SDK feed downloads. Keep the same `w` and `scratch` variables.

```sh
s="$w/subscriptions"
root="$scratch/w2"
python3.11 "$w/prepare_webhooks.py" conventional "$root/conventional" --pair "$scratch/pair" --subscriptions
python3.11 "$w/prepare_webhooks.py" cohesive "$root/cohesive" --pair "$scratch/pair" \
  --previous "$scratch/147e7120" --feed "$scratch/10b9304c" --subscriptions
python3.11 "$w/prepare_webhooks.py" alchemy "$root/alchemy" --subscriptions
python3.11 "$s/test_subscriptions.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$s/qualify_subscriptions.py" "$arm" "$root/$arm" "$root/$arm/work" "$root/$arm.json"
  python3.11 "$w/verify.py" "$arm" "$root/$arm" "$root/$arm/work" "$root/$arm-inherited.json"
done
python3.11 "$s/check_controls.py" "$root" "$root/controls"
```

For the additional upgrade, prepare the manual application using the [W1 instructions](../README.md#reproduction), then run the same checker on the W2 replacement.

```sh
python3.11 "$w/verify.py" cohesive "$root/cohesive" "$root/cohesive/work" \
  "$root/upgrade.json" --upgrade-from "$scratch/manual/work"
```

An Alchemy archive built from scratch has fresh timestamps and generated event identities. Compare source digests and behavioral outcomes. Attempts and race winners can vary. These are developer references, with no authoring sessions, timing comparisons or exactly-once transport claim.
