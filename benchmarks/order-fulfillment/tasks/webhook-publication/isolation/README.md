# W4 · Independent recovery

The [contract](task.md) and [grader](qualify_isolation.py) were fixed at `4d9482a6a` before running the three unmodified [W3](../signing/README.md) applications. Only the conventional C# and Alchemy senders needed changes. The SDK stays at W3's `b4c1828a`. No authoring sessions were run.

## What changed

| Reference | Unchanged W3 application on W4 | W4 change | Production LOC change | Cognitive point change |
| --- | --- | --- | ---: | ---: |
| Conventional C# | Missed healthy progress in both directions | [Select a page for each customer, remove that customer on acknowledgement and delete the empty entry](conventional.patch) | +5 | −12 |
| Cohesive | Passed both directions | Existing typed subscriptions and independent durable cursors | 0 | 0 |
| Alchemy | Repeated the healthy customer's first shipment after replacement in both directions | [Make the external call recipient-specific and persist the remaining audience in Delivered events](alchemy.patch) | +26 | +10 |

In Cohesive the W2 service already registered each allowed customer and topic separately. Each registration owns a reader. PostgreSQL records progress by subscriber and order. A blocked reader therefore leaves the other customer's checkpoint untouched. W3 signs attempts inside the existing binding. No W4 code or configuration was added to this application.

The original C# loop waited for recipients in sequence. Separate workers can now acknowledge the same row concurrently, so the database removes only the acknowledging recipient under the row lock. The first revision polled just the oldest item for each recipient. It passed W4 but failed W3's pre-crash fanout when both receivers held their replies. Restoring bounded pages within each worker fixed the regression. One customer can still wait behind its own earlier requests.

Alchemy previously persisted completion after all recipients replied. The new policy issues bounded concurrent calls. Each success goes through a Confirm command against current aggregate state. Partial Delivered events retain outstanding recipients. Previous Delivered events without a waiting list still close a notice. Retry and startup recovery read the pending state. The recipient and waiting list stay outside the signed body.

## Evidence and limits

[Results](results.json) include both outage directions, the W3 application controls, first C# revision, final application checks and a [dropped-delivery control](check_loss.py). The latter treats a failed POST as acknowledged. The healthy customer progresses but the receiver cannot drain after recovery. This fails at `recovery/drain`. A failed build, setup error or unrelated assertion cannot satisfy the control.

All three final hosts retained the 310 lifecycle checks, rollback and lost-reply recovery, four subscription schedules, signing through credential rotation and startup refusal on incomplete credentials. The five Alchemy tests passed with recipient-specific external call expectations.

Each final host delivered all eight signed events to each customer in each direction. In the first run each healthy inbox saw eight attempts. Stalled inboxes saw 12 attempts in conventional C#, 14 in Cohesive and 32 in Alchemy. Each inbox committed eight effects. These counts depend on scheduling, concurrency and retry timing. This is a small two-customer recovery check. It does not establish per-order delivery order, fleet-scale fairness or exactly-once transport.

[Complexity](complexity.csv) follows the [W2 method](../subscriptions/README.md#application-complexity) on production sources only. The same analyzer measured each application against its own parent at W3 and W4. The unchanged Cohesive result reflects reuse of work already paid for in W1–W3 and in the library. The W4 applications total 771, 960 and 605 production lines respectively. Syntax counts omit library internals and measure neither comprehension nor author token use.

## Reproduction

Follow [W3 setup](../signing/README.md#reproduction) through preparation. Keep its `parents` (W2 archive root) and `out` (W3 applications). Use new output directories for each run.

```sh
i="$w/isolation"
root="$scratch/w4"
mkdir -p "$root/baseline"
python3.11 "$i/test_isolation.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$i/prepare_isolation.py" "$arm" "$out/$arm" "$root/$arm"
  python3.11 "$i/qualify_isolation.py" "$arm" "$parents/$arm" "$root/$arm" "$root/$arm.json"
  python3.11 "$w/signing/qualify_signing.py" "$arm" "$parents/$arm" "$root/$arm" "$root/$arm-w3.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$root/$arm" "$root/$arm-w2.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$root/$arm" "$root/$arm-w1.json"
done
python3.11 "$w/signing/check_configuration.py" "$parents" "$root"
python3.11 "$i/check_loss.py" "$parents/conventional" "$root/conventional" "$root/controls"
```

To grade an unchanged parent use `python3.11 "$i/qualify_isolation.py" "$arm" "$parents/$arm" "$out/$arm" "$root/baseline/$arm.json"`. A named behavioral failure exits nonzero. Inspect both directions in the JSON. The Cohesive baseline and first final run share one observation because their source trees are identical. The repeat uses new fixtures and applications rebuilt from the checked-in overlays.
