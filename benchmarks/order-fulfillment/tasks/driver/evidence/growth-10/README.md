# Ranked picking with a composite telemetry example

The fresh [MCP submission](ranked/cohesive-mcp/submission.patch#L81) used a typed relation for the stock lookup and missing-row rule. It moved aggregation into the application. [#169](https://github.com/cohesivesystems/cohesive-evals/pull/169) used a [SQL view](../growth-09/ranked/cohesive-mcp/submission.patch#L150) for all four decisions. Neither session expressed the full eligibility check as a typed relation.

The [post-session typed replay](typed-replay/README.md) moved both groupings into PostgreSQL with SDK `c59c6ab5`. On the initial location A request, the reader returned 104 eligible orders instead of 208 lines. All original grades and token charges are preserved.

| Decision | #169 MCP | Fresh MCP |
|---|---|---|
| Match stock at the assigned location | SQL left join | Composite read identity and typed left join on location and SKU |
| Missing stock | SQL `coalesce` | [Typed projection](ranked/cohesive-mcp/submission.patch#L141) with `stock == null ? 0 : stock.Units` |
| Sum repeated SKU lines | SQL grouped sum | [In-memory LINQ](ranked/cohesive-mcp/submission.patch#L172) using 64-bit sums |
| Check every SKU and the ticket total | SQL `bool_and` and sum | In-memory `All` and sum |

The fresh endpoint reads one row per candidate line after filtering location and lifecycle in PostgreSQL. The earlier endpoint reads one row per eligible order. Both sort and take 50 in .NET. The new version needs no view migration but can transfer more rows. We did not measure that cost.

| [Audited results](report.json) | #169 MCP | Fresh MCP | Change |
|---|---:|---:|---:|
| Growth tokens | 44,351 | 37,730 | −6,621 (−14.9%) |
| Positive input growth | 34,157 | 27,588 | −6,569 |
| Output | 10,194 | 10,142 | −52 |
| Last charge before first application edit | 25,313 | 21,620 | −3,693 |
| MCP calls | 9 | 8 | −1 |
| Shell commands | 21 | 29 | +8 |
| Session seconds | 238.9 | 253.5 | +14.6 |

The [trace](ranked/cohesive-mcp/events.jsonl.gz) records the new example at event 5 and the first application edit at 27. The [prior trace](../growth-09/ranked/cohesive-mcp/events.jsonl.gz) shows those events at 13 and 31. The new author fixed a duplicate single-column identity mapping after startup failed at event 33. There was no observed attempt to compile the grouped relation. The trace cannot establish why the author chose in-memory grouping.

Both submissions passed all 15 ranked checks over 120 orders, seven supplemental exclusions, 310 retained cancellation observations, 3,452 offline comparisons and their own suites. We rebuilt the fresh submission exactly from its [patch](ranked/cohesive-mcp/submission.patch) before grading. Its [submitted tests](ranked/cohesive-mcp/submitted-tests.json) ran separately on a clean restore.

## Precommitted protocol

Run one fresh Cohesive + MCP session against the [#169 MCP run](../growth-09/ranked/cohesive-mcp/). Keep the [neutral task](../growth-08/ranked-task.md), source, restored database, application SDK `1271e64a`, exporter, model, controller, 60,000 growth tokens and 45 minutes fixed. Verify the exact prior dispatch digest before inference. No author hints, forced calls or retries.

Only the MCP tool build changes to [5e7d3fc2](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-5e7d3fc2). Its `external-postgres` example uses a site/channel key and an explicit fallback for a missing rule. The nine tool definitions, server instructions and default guide content matched. The release version metadata changed. We ran the SQL and C# returned over stdio against the pinned application packages and PostgreSQL 16. [Pre-run pins](pins.json)

Check whether the author retrieved the exact example. Classify the executed path for repeated demand, composite stock lookup, absent stock and all-SKU eligibility independently. Compare growth, output, tools and time. Freeze and reconstruct the submission before running ranked, exclusion, retained cancellation, offline and submitted checks separately. This is one development observation per guide, without a causal estimate.
## Reproduction

Start with #169’s qualified input directory and its pinned controller. Copy it to a fresh location, keeping the original intact. Move the copy’s `tools/host-only` directory aside. Download the three [MCP release assets](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-5e7d3fc2) to `$feed`. Use the original Linux execution server and author image. The launcher checks the server tree, mount options and full dispatch hash before inference.

```sh
f=cross-layer/order-fulfillment/full-stack
d=$f/driver
export PYTHONPATH="$PWD:$PWD/$d:$PWD/$f/remainder:$PWD/$f/ranked"
python3.13 "$f/mcp/mounts.py" "$ready/tools" "$feed"
python3.13 "$d/author_session.py" cohesive-mcp "$ready/ranked" "$binary" "$run" \
  "$ready/tools/cohesive-mcp" "$ready/tools/host-only/cohesive-mcp.json" \
  --stage "$ready/ranked" --author-image "$image" --growth-budget \
  --dispatch-pins "$d/evidence/growth-10/pins.json"
```

To audit the archived comparison without running a new session, run from the repository root.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-composite-report /tmp/ranked-composite.json
cmp /tmp/ranked-composite.json "$d/evidence/growth-10/report.json"
```
