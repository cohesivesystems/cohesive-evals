# Shared inventory after a confirmed write conflict

[Evaluation #209](https://github.com/cohesivesystems/cohesive-evals/issues/209) follows the [original investigation](../shared-stock-01). Two orders can read the same inventory version before either writes. The first commit advances the version. Previously the second order could end in HTTP 500 even with ample stock.

[SDK PR #683](https://github.com/cohesivesystems/cohesive/pull/683) lets an existing-subject Process update with no caller-supplied version check its receipt again and decide against fresh state after a confirmed conditional conflict. The occurrence and input stay fixed. The adapter limits the operation to 16 attempts including the first. Captured tokens, creation, direct calls and unknown commit outcomes keep their existing behavior.

## Observations

All 288 orders succeeded in the [new matrix](results.json). Each of the 24 trials reconciled each SKU, reservation and submitted order. Every shared trial ended with 922 units. The table counts terminal failures across three trials per cell.

| Schedule | Original Storage | Updated Storage |
| --- | ---: | ---: |
| Shared SKU, overlap, two restarts | 13/36 | 0/36 |
| Shared SKU, overlap, no restart | 11/36 | 0/36 |
| Shared SKU, sequential, both restart settings | 0/72 | 0/72 |
| Distinct SKUs, overlap, both restart settings | 0/72 | 0/72 |
| Distinct SKUs, sequential, both restart settings | 0/72 | 0/72 |

The [unchanged author suite](submitted.json) passed once, including replay, rejections, restarts and capacity. Its [original failure](../example-02/guides-claude1/tests.json) remains recorded. The four separate [observer runs](observer.json) returned 48 successful outcomes with zero terminal transition diagnostics, compared with eight reserve conflicts in the [original observer runs](../shared-stock-01/observer.json). This observer cannot count conflicts recovered inside the adapter.

## Scope and reproduction

The [Storage prerelease](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-889c0c58) backports the change to the original Storage base. The [manifest](dependency-manifest.json) identifies the source and package digest. The [overlay](storage.patch) pins Storage in the application project and updates only the application and observer locks. The [submission](../example-02/guides-claude1/submission.patch), [matrix test](../shared-stock-01/test.patch), and [observer](../shared-stock-01/Program.cs) are unchanged.

Use the [pinned prerequisites](../example-02#reproduction) and set PYTHONPATH to the repository root. From the [driver](../../full-stack/driver), use fresh output directories.

```sh
python3.13 shared_stock.py /tmp/stock-new --refresh
python3.13 shared_stock.py /tmp/observer-new --refresh --observe --repeats 1
python3.13 shared_stock.py /tmp/suite-new --refresh --submitted
```

Omit `--refresh` for the original package. Each matrix trial uses new PostgreSQL and scheduler state. Overlap allows outstanding orders after acknowledgment and depends on scheduling. Each shared trial requests 78 of 1,000 units. These observations cover short bursts with sufficient stock. They do not establish fairness, behavior under sustained contention, or how competing orders divide scarce stock. The benchmark still grades sequential independent intents. No author turn or historical grade changed.
