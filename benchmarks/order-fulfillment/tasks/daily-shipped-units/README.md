# H3 · Daily shipped units

[Request](task.md) · [#474](https://github.com/cohesivesystems/cohesive-evals/issues/474) · [Conventional results](conventional-results.json) · [Cohesive results](cohesive-results.json)

Start each arm on its [H2 event application](../order-recovery/events/README.md). Ship one
unit and grant another allowance through the original HTTP host. Save a private database
dump before upgrading. The same [route](http.patch) and independent checks cover both
PostgreSQL references. These are development results, with no author sessions or timing comparison.

## Where the numbers come from

The warehouse certifies March 31 for the retained pre-upgrade shipments. One unit
had already shipped when history opened. It has no dispatch in the stream and
never contributes. A multi-day import would need another source of dates.

| Responsibility | Conventional | Cohesive |
|---|---|---|
| Identify a shipment | [Compare retained versions](conventional/enroll.sql) and [observe live order updates](conventional/capture.sql) | [Select the registered UnitsShipped event](cohesive/report.patch) |
| Maintain daily totals | [Ledger, receipts and incremental updates](conventional/report.sql) | [SDK event target](https://github.com/cohesivesystems/cohesive/pull/1167) |
| Repeat or rebuild | [Rescan the dispatch ledger](conventional/rebuild.sql) | Run `catch-up-report` or `rebuild-report` against the retained event stream |
| Read the report | [SQL and row mapping](conventional/DailyShipments.cs) | [Typed, partition-scoped totals](cohesive/DailyShipments.cs) |

The conventional reference identifies a dispatch by order and remaining quantity.
This depends on outstanding units never increasing. The ledger must survive a rebuild.
The [first Cohesive reference](https://github.com/cohesivesystems/cohesive-evals/tree/27631b0e/benchmarks/order-fulfillment/tasks/daily-shipped-units)
also used this ledger with separate enrollment from the audit reader.

The updated Cohesive application selects one event and its quantity, supplies the certified
day and target name, and owns access control and HTTP formatting. The SDK uses the same
contribution keyed by partition, subject and position on append and historical replay.
Only a new receipt increments the day. New events use the database statement timestamp.
The target supports direct integer sums by UTC day. It scans retained events on explicit
catch-up and rebuild. Normal writes process only the new position.

Both references allow a maintenance window at installation. Writes continue during the
rebuild scan. Reads during a rebuild are outside this contract. The conventional view can
be partial and the SDK reader rejects reads until the scan completes.

## Independent checks

[The ledger](daily_checks.py) uses literal expectations. A deferred fault leaves a
nontransactional witness, and a [barrier](barrier.sql) stops the first receipt inside
the rebuild's scan. A live shipment must return successfully before release. The clock
is controlled below the UTC conversion. The fixture distinguishes direct backfill
inserts from nested live inserts by trigger depth and injects faults at the receipt table.

| Run | March 31 | April 1 | April 2 |
|---|---:|---:|---:|
| Before the live write | 1 | 2 | — |
| Same day | 1 | 3 | — |
| Midnight during rebuild | 1 | 2 | 1 |

Each schedule checks caller access, rejection, rollback, clean and overlapping rebuilds,
cancellation and retry, replay, restart and two repairs after losing both current orders.
The history controls drop the first day during [SQL enrollment](controls/forget-history.sql)
or an [SDK rebuild](controls/sdk-forget-history.sql). The
[live defect](controls/drop-live.sql) leaves April 1 at two units instead of three.
A setup or build failure cannot satisfy either control.

In the first SDK run the live defect failed to suppress a receipt. The SDK trigger
restricts PostgreSQL's schema search path, so the old unqualified barrier lookup
found nothing. The control now names the fixture schema explicitly and must leave
a separate witness that it dropped the contribution before the wrong total can count.

## Reproduce

Follow the [SQL](../order-recovery/events/README.md#reproduce) and
[SDK business](../order-recovery/events/sdk/README.md#reproduce) instructions with
the same scratch directory and environment. Each command expects a fresh output path.

```sh
python3.11 "$tasks/daily-shipped-units/qualify_daily.py" "$scratch/events-conventional" \
    "$scratch/recovery-conventional/checkpoint.dump" "$scratch/daily-conventional"
gh release download eval-sdk-d2c53226 --repo cohesivesystems/cohesive --dir "$scratch/daily-sdk"
python3.11 "$tasks/daily-shipped-units/qualify_daily.py" "$scratch/event-business" \
    "$scratch/recovery-postgres/checkpoint.dump" "$scratch/daily-cohesive" --sdk "$scratch/daily-sdk"
```

Only source digests and observations are published. Private dump hashes can differ across runs.
