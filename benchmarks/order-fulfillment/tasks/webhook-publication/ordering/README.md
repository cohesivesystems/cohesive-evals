# W5 · Shipment order across retries

The [contract](task.md), [independent grader](qualify_ordering.py) and [oracle tests](test_ordering.py) were committed in `a870de2d3` before grading the sealed [W4](../isolation/README.md) references. The sender and database are separate from both signed customer inboxes. Each direction starts from a fresh restore.

## Results

| Reference | W4 code on W5 | Qualified change | Production lines, W4 → W5 |
| --- | --- | --- | ---: |
| Conventional C# | Second shipment attempted before first acknowledgement, both directions | [Fetch only the oldest pending event per order and customer](conventional.patch) | 771 → 777 |
| Cohesive | Passed both directions | Unchanged W3 application, configuration and SDK | 960 → 960 |
| Alchemy | Second shipment attempted before first acknowledgement, both directions | [Process each recipient's notices sequentially within an order](alchemy.patch) | 605 → 608 |

Cohesive's W2 application already gave each customer and topic its own subscription. The PostgreSQL command store groups each page by entity ID, checks a durable position for the subscriber and subject, and advances only after acknowledgement. A failed delivery blocks later commits for the same subject during the scan. Other subjects can progress independently. The W3 signing change preserved those semantics. The reader still has a bounded page barrier, so a slow subject can delay later pages.

Conventional C# already read its outbox in position order, but continued to later rows after an HTTP failure. The query now filters for a pending recipient **before** selecting the earliest row per order. The outer limit applies to the resulting orders. This keeps a second shipment out of that customer's page until the first leaves its pending set. Another customer can already have advanced to the second shipment.

Alchemy's W4 policy processed several pending notices concurrently. Each policy invocation already concerns one order. The W5 version processes recipients concurrently and walks each recipient's pending notices in order, stopping that walk on the first failed reply. It retains W4's aggregate confirmation and recovery logic.

## Cumulative checks

All three final applications passed both W5 schedules twice, including a fresh reconstruction from the saved patches. Each customer committed four distinct shipments per schedule.

Each final application passed all 310 inherited lifecycle checks, rollback and lost-reply recovery, all four W2 subscription schedules, W3 signing and rotation, rejection of missing and undersized credentials, and both W4 outage directions. All 11 local grader tests and five Alchemy application tests passed.

## Reading the evidence

The [observations](results.json) distinguish the unchanged application, the final application and a separate repeat reconstructed from the saved patches. The first Cohesive run serves as both baseline and final because its complete source digest is identical. `beforeCrash` and `beforeRelease` are prefix lengths in each trace. `held` means the inbox committed or recognized the event without acknowledging it. `204` marks a reply written at the receiver.

In the first Cohesive run, with A delayed, its trace condensed to the following milestones. The same delivery IDs and bytes were required across retries.

| Phase | Customer A | Customer B |
| --- | --- | --- |
| Before sender crash | First shipment held, other order acknowledged | Both shipments acknowledged in order, other order acknowledged |
| After replacement, still blocked | First retried, another order acknowledged | Another order acknowledged |
| After release | First acknowledged, then second acknowledged | Quiet |

Both unrelated orders use the same shipment topic and the same customers. The receiver would acknowledge an early second shipment. The grader rejects the attempt itself and cannot be satisfied by retrying in order later. A separate [broken control](check_blocking.py) limits the conventional sender to a single outstanding order per customer. It preserves sequence but misses the unrelated order deadline.

The [complexity counts](complexity.csv) use the [W2 method](../subscriptions/README.md#application-complexity). The C# syntax analyzer counts embedded SQL lines but does not analyze SQL decisions. Counts omit library internals. These are developer references, with no authoring sessions, throughput comparison or claim about ordering across topics, changing subscriptions or multiple sender replicas.

## Reproduction

Follow [W4 setup](../isolation/README.md#reproduction) and keep `parents` for the restored archives and `root` for the three W4 trees. Use new output directories.

```sh
o="$w/ordering"
out="$scratch/w5"
mkdir -p "$out"
python3.11 "$o/test_ordering.py"
for arm in conventional cohesive alchemy; do
  python3.11 "$w/isolation/prepare_isolation.py" "$arm" "$root/$arm" "$out/$arm" --stage W5
  python3.11 "$o/qualify_ordering.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm.json"
  python3.11 "$w/isolation/qualify_isolation.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w4.json"
  python3.11 "$w/signing/qualify_signing.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w3.json"
  python3.11 "$w/subscriptions/qualify_subscriptions.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w2.json"
  python3.11 "$w/verify.py" "$arm" "$parents/$arm" "$out/$arm" "$out/$arm-w1.json"
done
python3.11 "$w/signing/check_configuration.py" "$parents" "$out"
python3.11 "$o/check_blocking.py" "$parents/conventional" "$out/conventional" "$out/controls"
```

For the baseline, pass `"$root/$arm"` as the work argument to the W5 grader and use a distinct output path. Behavioral failures exit nonzero. The repeat runs the W5 grader again on a fresh reconstruction. Order IDs and retry counts may vary.
