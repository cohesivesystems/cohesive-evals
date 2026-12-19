# H3 · Daily shipped units

[Request](task.md) · [#474](https://github.com/cohesivesystems/cohesive-evals/issues/474) · [Conventional results](conventional-results.json) · [Cohesive results](cohesive-results.json)

Start each arm on its [H2 event application](../order-recovery/events/README.md). Ship one
unit and grant another allowance through the original HTTP host. Save a private database
dump before upgrading. The two applications share a [console report](DailyShipments.cs)
and run on PostgreSQL. The comparison covers reference implementations only.

## Where the numbers come from

The retained histories lack timestamps. In this fixture the warehouse certifies March 31
as the single day of earlier recorded shipments. One other unit was already shipped when
history opened. It has no dated dispatch and never contributes to this report. A real
multi-day import would need another source of dates.

- [Conventional](conventional/enroll.sql) compares consecutive retained order rows with
  `lag`. [Cohesive](cohesive/Enrollment.cs) reads named public changes through
  `IEntityAuditReader`. Neither reads the SDK's private event encoding. Stop writers
  during this one-time enrollment. The Cohesive import uses the reader's 1,000-snapshot limit.
- [Live capture](capture.sql) records a decrease in remaining units unless the order
  was cancelled. Both reference bindings update the order projection in the same transaction
  as the event append. A repair inserts the missing order without repeating a shipment.
- [Daily totals](report.sql) use a dated dispatch ledger and a receipt per counted dispatch.
  The order and remaining quantity uniquely identify a shipment here because outstanding
  units never increase. A return or restock evolution would require a stable dispatch ID.
  The SDK supplies the historical change reader. The application still owns the reporting
  clock, capture, receipts and rollup.

Operators can discard the totals and receipts together and run [rebuild.sql](rebuild.sql)
while live writes continue. Only a newly inserted receipt increments a day. A retry can
scan all facts again. The ledger must survive. Reads can show partial totals during
rebuild. This exercise makes no uninterrupted-read or throughput claim.

## Independent checks

[The ledger](daily_checks.py) uses literal expectations. A deferred fault leaves a
nontransactional witness, and a [barrier](barrier.sql) stops the first receipt inside
the rebuild's scan. A live shipment must return successfully before release. The clock
is controlled below the UTC conversion.

| Run | March 31 | April 1 | April 2 |
|---|---:|---:|---:|
| Before the live write | 1 | 2 | — |
| Same day | 1 | 3 | — |
| Midnight during rebuild | 1 | 2 | 1 |

Each schedule checks caller access, rejection, rollback, clean and overlapping rebuilds,
cancellation and retry, replay, restart and two repairs after losing both current orders.
The [history defect](controls/forget-history.sql) drops the first day. The
[live defect](controls/drop-live.sql) leaves April 1 at two units instead of three.
A setup or build failure cannot satisfy either control.

## Reproduce

Follow the [SQL](../order-recovery/events/README.md#reproduce) and
[SDK business](../order-recovery/events/sdk/README.md#reproduce) instructions with
the same scratch directory and environment. Each command expects a fresh output path.

```sh
python3.11 "$tasks/daily-shipped-units/qualify_daily.py" "$scratch/events-conventional" \
    "$scratch/recovery-conventional/checkpoint.dump" "$scratch/daily-conventional"
python3.11 "$tasks/daily-shipped-units/qualify_daily.py" "$scratch/event-business" \
    "$scratch/recovery-postgres/checkpoint.dump" "$scratch/daily-cohesive"
```

Only source digests and observations are published. Private dump hashes can differ across runs.
