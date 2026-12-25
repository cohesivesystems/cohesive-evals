# I5 · Accept a second partner's carton orders

[Request](task.md) · [I4 parent](../partner-recovery/README.md) · [Checks](format_checks.py) · [Runner](qualify_formats.py)

Two sites use the same external number, `ext-17`. The original site sends
units over [GET](../partner-backfill/backlog.py). The [second site](cartons.py)
accepts a repeatable POST and sends cartons with a pack size per record.
Both sites include misleading identity fields. Only the configured site
determines the partner.

## Application changes

Both references keep their I4 order command byte-for-byte and use the same
[carton conversion](common/CartonPage.cs). The runner verifies the old
application before applying the changes.

- [Conventional](conventional/PartnerFeed.cs) registers two live workers,
  each with a page reader. The [existing publisher](conventional/feed.patch)
  still applies every record before writing the PostgreSQL cursor.
- [Cohesive](cohesive/PartnerFeed.cs) binds two typed pages to the same
  atomic order Process. [SDK #1206](https://github.com/cohesivesystems/cohesive/pull/1206)
  adds `Live(new CursorPost("/changes", "after"), every: ...)`. The SDK
  sends explicit JSON null, then the opaque token, and handles polling,
  publication and progress. The application supplies site identity, protocol,
  conversion, schedule, outcome policy and ledger.

The POST reads one page and must be safe to repeat. Its request contains
one cursor field. I5 assumes valid records, adequate stock and one active
consumer per site. Invalid records and corrections belong to I6.

## Independent observations

I4 processes the first live edit **before** the upgrade. Every variant
starts from a restore containing those business rows and the first site's
actual progress. The providers remain alive during the I5 host replacement.

| Checkpoint | First site, ext-17 | Second site, ext-17 | Second site, ext-18 | Free units |
|---|---:|---:|---:|---:|
| Upgrade from I4 | 3 | 2 | — | 2 |
| Second site sends two cartons of two | 3 | 4 | — | 0 |
| Kill, resume, replay, then amend the first order | 1 | 4 | — | 2 |
| Second site amends and creates in one page | 1 | 1 | 2 | 3 |

Provider traces must show the exact saved tokens on the first requests
after restart. Both are at page index 1, with different wire values.
The duplicate page must leave physical business row versions unchanged.
Public reads check origins, reservations, histories, original push receipts
and order-to-stock attribution. PostgreSQL counts check for extra effects.

| Planted defect in each reference | Required failure |
|---|---|
| Apply the second site's records as the first partner | `cartons/owner` |
| Count cartons as individual units | `cartons/units` |
| Forget the second site's cursor on restart | `resume/second/start` |
| Drop the last record of the final page | `tail/reservation` |

The last omission first appears as incorrect free stock on an existing
reservation. A build failure or missed assertion earns no control credit.

## Results

[Conventional](conventional-results.json) and [Cohesive](cohesive-results.json)
matched at all four checkpoints and caught all four defects per arm. Each
reference also passed the three I4 crash checks, I3 backfill, I2 amendments,
I1 intake, attribution, history and 310 cancellation observations on separate
restores. Twelve local I2–I5 fixture and grader tests passed. These are
reference results. No agent sessions or performance measurements were run.

## Reproduce

[Qualify I4](../partner-recovery/README.md#reproduce) first. Keep its
environment and scratch directory. From the repository root use fresh
output paths.

```sh
gh release download eval-sdk-1ac43a12 --repo cohesivesystems/cohesive --dir "$scratch/formats-sdk"
PYTHONPATH="$PWD" python3.11 -m unittest discover -s "$tasks/partner-formats"
python3.11 "$tasks/partner-formats/qualify_formats.py" \
    "$scratch/recovery-conventional" "$scratch/conventional" "$scratch/formats-conventional"
python3.11 "$tasks/partner-formats/qualify_formats.py" \
    "$scratch/recovery-cohesive" "$scratch/postgres" "$scratch/formats-cohesive" --sdk "$scratch/formats-sdk"
```
