# W7 · One event, two customer contracts

The [contract](task.md), [independent grader](qualify_versions.py) and [oracle tests](test_versions.py) were frozen at `d5f1c8e91` before running the [W6](../redelivery/README.md) applications. Each W6 application sent B the v1 shipment despite B's v2 selection. The three W7 applications passed on the first run and again after reconstruction from the W6 digests.

## What the customers received

| Business fact | Customer A | Customer B |
| --- | --- | --- |
| First shipment, one unit remaining | v1 | v2 |
| First draft cancelled | v1 | v2 |
| After restart and rotation, final shipment, zero remaining | v2 | v1 |
| Second draft cancelled | v2 | v1 |
| Resend first shipment | Original v1, one remaining | Original v2, one remaining |
| Resend first cancellation | Original v1 | Original v2 |

For example, the two initial shipment bodies below use a shortened event ID. The customer inboxes observed the same actual ID in each body and Idempotency-Key.

```json
{"eventId":"e","orderId":"legacy","quantity":1,"remaining":1}
```

```json
{"eventId":"e","version":2,"type":"shipment","orderId":"legacy","data":{"shippedUnits":1,"outstandingUnits":1}}
```

Each operator request addressed one customer and one event. Across two runs of three applications, all 24 resends matched the original recipient's byte digest, carried the current signature, appended one attempt, and caused no new customer effect. The grader observes the signed bytes outside the application and checks all histories after each resend. It permits different encodings across customers. The invalid version 3 was refused and a subsequent valid start stayed quiet.

## Application changes

| Reference | Production LOC | Net | Where version selection happens |
| --- | ---: | ---: | --- |
| [Conventional C#](conventional.patch) | 892 → 907 | +15 | The existing delivery client selects the projection by topic and subscriber before serialization. |
| [Cohesive](cohesive.patch) | 998 → 1,013 | +15 | Each typed subscription binds its subscriber's projection through `ToWebhook`. |
| [Alchemy](alchemy.patch) | 661 → 670 | +9 | The external system projects the event for the recipient before recording the attempt. Its topic check recognizes the nested v2 cancellation. |

The C# references use the same [projection methods](WebhookPayloads.cs). Both select the public contract in application code. Cohesive retained the same entity event contracts, subscription names and SDK `828c906b`. Its W6 journal signs stored bytes during redelivery, so the new projection runs only on the automatic path. The conventional and Alchemy references reuse their W6 attempt storage for the same purpose. None needed new redelivery logic or migrations.

The [counts](complexity.csv) use the [W2 production-source method](../subscriptions/README.md#application-complexity). This stage shows similar incremental work in the two C# applications. It does not measure authoring effort or indicate that the SDK infers the public wire contract. These are developer references.

## Checks and limits

[Results](results.json) include the unchanged baselines, two W7 passes, W1–W6 grades and three [deliberately broken copies](check_versions.py).

| Planted change | Required failure |
| --- | --- |
| Conventional C# reprojects the retained v1 shipment through the new v2 projection | `replay/bytes` |
| Cohesive always sends the v1 cancellation | `schema/v2` |
| Alchemy adds one space to the retained body before signing | `replay/bytes` |

The first local batch reused the W7 output filenames for W6. The W7 grader had also printed its complete reports to separate run logs. We recovered those reports, checked them against the application digests and verified that all three match the clean repeats exactly. The commands below keep W6 and W7 files separate.

Both re-encoding controls send valid signatures. None can pass the control through a build error, an unrelated exception or a timeout.

Each final reference passed 310 lifecycle checks, rollback and lost-reply recovery, all four subscription schedules, credential rotation and startup probes, both W4 outage directions, both W5 ordering schedules and W6 operator history and redelivery. All 16 local grader tests and five Alchemy application tests passed.

The sender stops after both receivers acknowledge the original events. The fixture changes subscriber settings and keys while it is down. It does not establish compatibility for version changes during unresolved automatic retries or overlapping deployments. This distinction matters because the W6 Cohesive journal rejects an automatic attempt that changes the payload for an existing delivery identity.

## Reproduction

Reconstruct [W6](../redelivery/README.md#reproduction) and retain its W2 archive root as `parents` and W6 applications as `next`. The application preparation checks the parent's source digest and keeps its SDK packages and dependency locks.

```sh
v="$w/versions"
out="$scratch/w7"
mkdir -p "$out"
python3.11 "$v/test_versions.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$v/prepare_versions.py" "$arm" "$next/$arm" "$out/$arm"
  python3.11 "$v/qualify_versions.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm.json"
  python3.11 "$w/redelivery/qualify_redelivery.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w6.json"
  python3.11 "$w/ordering/qualify_ordering.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w5.json"
  python3.11 "$w/isolation/qualify_isolation.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w4.json"
  python3.11 "$w/signing/qualify_signing.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w3.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w2.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w1.json"
done
python3.11 "$w/signing/check_configuration.py" "$parents" "$out"
python3.11 "$v/check_versions.py" "$parents" "$out" "$out/controls"
```

For the baseline use each W6 tree directly as the W7 grader's work argument. For the repeat reconstruct each W7 application in a fresh directory and run the W7 grader there.
