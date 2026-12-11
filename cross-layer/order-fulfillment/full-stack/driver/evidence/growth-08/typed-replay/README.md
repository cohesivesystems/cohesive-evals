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
