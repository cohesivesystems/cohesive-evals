# W6 · Inspect and redeliver one notification

We froze the [operator contract](task.md), [independent grader](qualify_redelivery.py) and [history assertions](test_redelivery.py) in `18f5cf810` before grading the three applications from [W5](../ordering/README.md). All three returned 404 at the first operator probe. That establishes the absent HTTP surface. It says nothing about the completeness of any underlying logs.

## What changed

| Developer reference | W5 → W6 production LOC | Net | Application responsibility |
| --- | ---: | ---: | --- |
| [Conventional C#](conventional.patch) | 777 → 892 | +115 | Persist bytes, topic, destination and attempt outcome separately from the transient outbox. Select the original acknowledged notification and reuse the signing client. |
| [Cohesive](cohesive.patch) | 960 → 998 | +38 | Register and initialize one journal, name the recipient on each subscription and map typed history and redelivery results. |
| [Alchemy](alchemy.patch) | 608 → 661 | +53 | Pass the PostgreSQL pool to the live external system and recovery path. Record sends at the HTTP boundary. Use the same function from the Fastify operator route, outside the aggregate. |

Both C# applications include the same 31 production lines of [operator routes](WebhookOperations.cs) with a host-configured bearer credential. Cohesive's remaining seven net lines bind the operations to the SDK. The app still owns operator access, audience selection and HTTP representations. Both other applications also check the current destination and topic grant before redelivery.

The local Cohesive SDK at `828c906b` adds **139 net production lines** across four changed C# files relative to `b4c1828a` (311 → 450), measured separately. The PostgreSQL adapter retains a single copy of each customer/event body and journals individual sends. The binding fingerprint ties redelivery to the configured authority, tenant, subject type, event contract, destination and acknowledgement rule. Redelivery signs the retained bytes with the current key and bypasses the automatic cursor. The app never supplies a destination or a replacement payload on the operator route.

[Complexity](complexity.csv) uses the [W2 method](../subscriptions/README.md#application-complexity). Counts include embedded SQL lines and exclude SQL branches, test and SDK code from the application rows. These are maintained references. There were no author sessions or token measurements. The smaller incremental application change required new SDK work and leaves the Cohesive application largest in total production lines.

## What the receivers observed

Each reference passed twice, including an independent rebuild from the W5 tree. In both runs each signed receiver saw these attempts, ordered within each pair.

| Customer and event | Automatic | Operator |
| --- | --- | --- |
| A shipment | Acknowledged | None |
| B shipment | Two failed, then acknowledged | Failed, then acknowledged |
| A cancellation | Acknowledged | Acknowledged |
| B cancellation | None | Refused before sending |

The exact count of automatic retries is incidental. The grader compared each history with the actual ledger, preserving earlier IDs and checking that each new attempt had a distinct ID. The failed B redelivery returned 502 and required an explicit retry. After B's key rotation the receiver verified the new signatures and the original bytes. Each original delivery had one inbox effect. A third start retained history and produced no extra traffic.

[Planted defects](check_redelivery.py) had to produce specific failures. Hiding manual attempts failed `history/count` in C#, a second recipient failed `target/only` in Cohesive, and re-signing a semantically identical body with an extra space failed `target/bytes` in Alchemy. [Evidence](results.json) records the source and database identities, initial failures, repeats, inherited grades and controls.

Each application also passed 310 inherited lifecycle checks, rollback and lost-reply recovery, all four subscription schedules, signing and key rotation, invalid credential startup checks and both directions of the W4 and W5 outage checks.

The SDK test run passed all 422 selected tests including live PostgreSQL. The journal test changes the projection after dispatch, receives a 503 and then a 204, replaces the reader, and compares the captured bytes and cursor positions. Thirteen local grader tests and five Alchemy application tests passed.

The fixture uses a single operator credential and one sender with fixed destinations. It covers settled redeliveries and normal retry failures. It does not exercise concurrent operators, retention expiry, cross-version projection upgrades or a crash during an operator POST. The SDK records interrupted sends with no durable result as unknown. Retention starts when enabled and has no automatic expiry. Production deployments must account for storage and access to retained payloads.

## Reproduction

Follow [W5 setup](../ordering/README.md#reproduction). Keep `parents` for the W2 archives and `out` for the W5 source trees. Use a fresh `next` directory and the recorded SDK feed. The local evaluation packages were built with the W3 packaging command using revision `828c906b896520560b421c3c7762e9e8fdb9ce90` and version `0.1.0-eval.828c906b`. Repacking may change package bytes. The loader verifies the exact manifest.

```sh
d="$w/redelivery"
next="$scratch/w6"
mkdir -p "$next"
python3.11 "$d/test_redelivery.py"
python3.11 "$d/prepare_redelivery.py" cohesive "$out/cohesive" "$next/cohesive" --feed "$feed"
for arm in conventional alchemy; do
  python3.11 "$d/prepare_redelivery.py" "$arm" "$out/$arm" "$next/$arm"
done
for arm in conventional cohesive alchemy; do
  python3.11 "$d/qualify_redelivery.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm.json"
  python3.11 "$w/ordering/qualify_ordering.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w5.json"
  python3.11 "$w/isolation/qualify_isolation.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w4.json"
  python3.11 "$w/signing/qualify_signing.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w3.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w2.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$next/$arm" "$next/$arm-w1.json"
done
python3.11 "$w/signing/check_configuration.py" "$parents" "$next"
python3.11 "$d/check_redelivery.py" "$parents" "$next" "$next/controls"
```

For baseline results use the W5 applications directly with the W6 grader. For the repeat, reconstruct into another fresh directory and rerun the W6 command.
