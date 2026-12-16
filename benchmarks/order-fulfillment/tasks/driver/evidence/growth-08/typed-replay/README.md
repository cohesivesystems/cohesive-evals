# Ranked picking with a typed stock relation

This post-session implementation starts from the frozen Cohesive + MCP submission. It uses the evaluation SDK published from [Cohesive #654](https://github.com/cohesivesystems/cohesive/pull/654). The original three sessions retain their SDK, grades and token charges.

| Decision | Frozen MCP submission | Typed replay |
|---|---|---|
| Read warehouse stock | A SQL view joins ticket lines to stock and substitutes zero for a missing row. | Three external table mappings. Stock declares its composite primary key once with `Identity(s => new { s.Location, s.Sku })`. |
| Check repeated SKUs | The application groups the returned lines in memory. | PostgreSQL groups by order and SKU, sums demand and left-joins stock on location and SKU. The typed projection uses `s == null ? 0 : s.Units`. |
| Check the whole ticket | In-memory LINQ compares the total with remaining units and checks stock coverage. | The second grouping computes `Sum` and `All` together. The query joins the result to eligible orders and compares ticket units with remaining units. The reader returns one row per eligible order. |
| Rank the page | Descending priority, UTF-16 ordinal order ID and first 50 in .NET. | Same ordering and limit in .NET. |

The second grouping joins per-SKU coverage back to the original lines. Each line contributes once because its assignment and its order/SKU demand group are unique. This lets the compiler apply the declared sum-range evidence to the original quantity column. It costs another logical join. This run measured correctness and visibility. It did not measure query speed or how an author would use the new SDK. [Implementation patch](implementation.patch)

## Qualification

The replay passed all 15 ranked observations across 120 orders, including repeated and missing SKUs, location moves, restart and ordinal ties. It also passed 310 cancellation observations, 3,452 offline lifecycle comparisons and the original submitted test code. The submitted test invocation omits only the installation of the removed SQL view. All three frozen submissions independently reproduced their archived ranked grades byte for byte. The frozen token report also reproduced byte for byte. [Ranked](ranked.json) · [Cancellation](cancellation.json) · [Offline](offline.json) · [Submitted tests](submitted-tests.json) · [Content hashes](manifest.json)

## Page construction after the reader returns

For the original 120-order fixture at A, moving stock coverage into the query saved **47 µs and 63,072 allocated bytes per page** in application code. For 1,200 orders with eight lines per ticket and mixed stock, it saved **1.26 ms and 1,476,000 bytes**. The latter case gives a useful threshold. If the typed query, transfer and decoding together take over 1.26 ms longer than the frozen path, the client savings alone would no longer cover that difference.

| Orders × lines per ticket | Stock | Input rows, frozen → typed | Median µs/page, frozen → typed | Allocated bytes/page, frozen → typed |
|---|---|---:|---:|---:|
| 120 × 2 | Initial | 208 → 104 | 49.57 → 3.02 | 66,448 → 3,376 |
| 120 × 2 | Mixed | 216 → 54 | 47.15 → 1.22 | 65,856 → 2,176 |
| 120 × 8 | Mixed | 864 → 54 | 124.34 → 1.21 | 148,800 → 2,176 |
| 1,200 × 2 | Mixed | 2,160 → 540 | 440.39 → 9.17 | 660,400 → 13,840 |
| 1,200 × 8 | Mixed | 8,640 → 540 | 1,270.60 → 9.89 | 1,489,840 → 13,840 |

These are counts of **materialized inputs** and measurements of synchronous C# work. PostgreSQL planning and execution, transfer, decoding, SDK evaluation and HTTP are outside the timer. The extra join in the typed query remains unpriced. End-to-end performance needs a paired PostgreSQL run on the same checkpoint.

The [probe](client/Program.cs) compiles the frozen `PickList.Page` in a disposable copy of the replay. All orders are packed and unheld. The probe reconstructs the line view for location A and evaluates the replay's actual `EligiblePicks` in memory before timing. The typed path uses the replay's LINQ ordering and limit. The [fixture generator](client/measure.py) uses the [independent oracle](../../../../ranked/page_oracle.py) to check the full typed result and both top-50 pages, including the initial UTF-16 cutoff tie. Mixed cases keep location and priority fixed across ticket widths. Half the tickets at A have insufficient or missing stock for a repeated SKU.

The [raw samples](client/results.json) cover one Release process on macOS arm64 with tiered compilation disabled. After one warm-up batch, 12 paired batches alternate which implementation runs first. Times are medians of per-batch means. Allocations use the current managed thread. The larger fixtures explore scale beyond the grading contract and leave the original sessions and charges unchanged.

After reconstructing `WORK` below, run the following from the repository root with .NET SDK 10.0.402 and Python 3.13.

```sh
g=cross-layer/order-fulfillment/full-stack/driver/evidence/growth-08
python3.13 "$g/typed-replay/client/measure.py" "$WORK" /tmp/ranked-client.json
```

## Reproduce

From the repository root, set `READY` to the prepared workspace root from the [original run](../README.md#reproduction). Set `WORK` to a new path and `FEED` to an empty release download directory. The working copy uses the NuGet packages pinned by the SDK release and the third-party packages already in the checkpoint.

```sh
f="$PWD/cross-layer/order-fulfillment/full-stack"
d="$f/driver"
g="$d/evidence/growth-08"
export PYTHONPATH="$PWD:$d:$f/ranked:$f/remainder"
cp -R "$READY/ranked/cohesive-mcp/work" "$WORK"
(cd "$WORK" && git apply "$g/ranked/cohesive-mcp/submission.patch")
gh release download eval-sdk-1271e64a -R cohesivesystems/cohesive -D "$FEED"
python3.13 - "$WORK" "$FEED" "$g/typed-replay/manifest.json" <<'PY'
import json
import sys
from pathlib import Path
from sdk_release import upgrade

work, feed, pins = map(Path, sys.argv[1:])
sdk = json.loads(pins.read_text())["sdk"]
upgrade(work.resolve(), feed, "c9dccdfb", sdk["manifestSha256"], sdk["toolsSha256"])
PY
(cd "$WORK" && git apply "$g/typed-replay/implementation.patch")
python3.13 "$f/ranked/qualify.py" "$WORK" "$READY/ranked/evidence/cohesive-mcp" /tmp/replay-ranked.json
python3.13 "$f/remainder/grade.py" "$WORK" "$READY/remainder/evidence/cohesive-mcp" /tmp/replay-cancellation.json --sql "$f/remainder/repairs/cohesive.sql"
python3.13 "$f/remainder/offline_release.py" "$WORK" cohesive-mcp /tmp/replay-offline.json
```

The submitted test command and its captured output are in [submitted-tests.json](submitted-tests.json). It runs inside the original PostgreSQL-enabled author image against a disposable copy of the ranked checkpoint. The SDK fixture separately checks in-memory and PostgreSQL agreement, including a matched row with a null payload and an absent row. [SDK tests](https://github.com/cohesivesystems/cohesive/blob/1271e64a0b2e7587b3f81edd36d992dd0868a217/src/Cohesive.Tests/Postgres/PostgresStockCoverageTests.cs)
