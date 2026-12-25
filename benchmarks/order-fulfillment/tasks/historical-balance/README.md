# H1 · Historical order balance

[Request](task.md) · [SDK audit](SDK-AUDIT.md) · [Independent ledger](revision_checks.py) · [Qualification](qualify_revisions.py) · [Issue #402](https://github.com/cohesivesystems/cohesive-evals/issues/402)

Start from [A2](../audit-attribution/README.md). Use the actual A1 binary to release one unit and the unchanged A2 binary to release one more. Only then start the new application on the same data. An older order already has one shipped unit when history begins.

| Order | Revision | Committed action | Remaining | Released | Shipped | Cancelled |
|---|---:|---|---:|---:|---:|---:|
| sample | 0 | Opening | 3 | 0 | 0 | 0 |
| sample | 1 | Release one on A1 | 3 | 1 | 0 | 0 |
| sample | 2 | Release one on A2 | 3 | 2 | 0 | 0 |
| sample | 3 | Ship one | 2 | 1 | 1 | 0 |
| sample | 4 | Cancel remainder | 0 | 0 | 1 | 2 |
| legacy | 0 | Opening after earlier shipment | 2 | 1 | 1 | 0 |
| legacy | 1 | Retry cancellation after failed commit | 0 | 0 | 1 | 2 |

The same balance appears at different revisions. The order's public history supplies the numbering. An earlier shipment on `legacy` has no separate retained revision.

## What each reference does

- [Conventional PostgreSQL](conventional/OrderRevisions.cs) selects one row ordered within the order's retained history. It reads the immutable reservation quantity in the same statement.
- [Cohesive PostgreSQL and Cosmos](cohesive/OrderRevisions.cs) share the same C# reader. It folds structured changes into the opening fields and uses only the original reservation quantity from the existing details read. Existing orders have no retained full-state stream. The complete audit read must fit the SDK bound.
- The [identity fixture](fixture/authentication.patch) extends A2 authentication to the new route. Each implementation enforces console access. The service credential remains valid for other operations.

## Checks

Read every retained revision newest first at upgrade, after shipment, after a failed cancellation, after restart, after retry and replay, and after another restart. The [oracle](revision_checks.py) uses literal balances and exact JSON values. It also checks bad credentials, integration access, malformed and unknown revisions, an unknown order and a new draft with no reservation.

Compare all application table rows and PostgreSQL row versions, or [all document ETags](fixture/DocumentVersions.cs) in the Cosmos fixture partition, before and after every read round. Require the observer to detect the actual shipment. The HTTP host is offline. Verify live balances, stock and credit counts separately. This covers committed changes and pending records in the fixture. There is no external provider in this checkpoint.

| Reference | Exact balances | Read-only rounds | Planted defects | A2 / A1 / cancellation |
|---|---:|---:|---:|---:|
| [Conventional PostgreSQL](conventional-results.json) | 35 | 6 | 2/2 | 12 / 15 / 310 |
| [Cohesive PostgreSQL](postgres-results.json) | 35 | 6 | 2/2 | 12 / 15 / 310 |
| [Cohesive Cosmos emulator](cosmos-results.json) | 35 | 6 | 2/2 | 12 / 15 / 310 |

The latest-only reader must fail `upgrade/sample/1`. A reader one edit behind must fail `upgrade/sample/2`. Initially the SQL latest-only control failed an out-of-range check first. The final schedule checks valid balances first in all three references. Neither setup failures nor unrelated errors count as detection.

Development references only. No author sessions or v1 scoring changes. H2 can branch from these applications to compare recovery strategies.

## Reproduce

Use the [A2 prerequisites](../audit-attribution/README.md#reproduce) and run from the repository root with a fresh scratch directory.

```sh
export PYTHONPATH="$PWD"
tasks=benchmarks/order-fulfillment/tasks
scratch=$(mktemp -d)
python3.11 "$tasks/build.py" "$scratch/pair"
gh release download eval-sdk-147e7120 --repo cohesivesystems/cohesive --dir "$scratch/previous"
gh release download eval-sdk-845e9890 --repo cohesivesystems/cohesive --dir "$scratch/current"
for store in conventional postgres cosmos
do
    python3.11 "$tasks/historical-balance/qualify_revisions.py" "$scratch/pair" "$scratch/$store" \
        --store "$store" --prior-sdk "$scratch/previous" --sdk "$scratch/current"
done
```

Reports include the prior project, task, grader, fixture and input hashes. PostgreSQL dump bytes can vary. Compare the named checks and pinned inputs.
