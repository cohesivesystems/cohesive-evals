# Publication SDK entry guide

[Experiment #410](https://github.com/cohesivesystems/cohesive-evals/issues/410) · [SDK #1115](https://github.com/cohesivesystems/cohesive/issues/1115) · [Previous overview experiment](../publication-focus-399)

## Design

Five [randomized pairs](order.json) using GPT-6.2 Sol with 40,000 uncached input plus output tokens and 45 minutes per attempt. Two isolated workers run each pair. The [pins](pins.json) bind both conditions to the #399 overview, package snapshot, 46d29bd2 binaries, harness, controller, task, application tree and warehouse stores. Only the guided condition adds the [quick start](guide.md) to the opening instructions. The text is copied from the [SDK README](https://github.com/cohesivesystems/cohesive/blob/64f4777fde8d2518f6475602a59b4065c91557fb/src/Cohesive.Sdk.Cli/README.md#publication-development-quick-start). Its tokens count against the same budget. The comparison tests proactive guidance. Both groups can use all inspection tools or write custom queries.

Both [standard](standard-reference.json) and [guided](guided-reference.json) controls passed on independent restores. Keep all ten attempts. Report independent grades, participant test replays, production/test LOC, first database overview exposure, custom inspection code, SDK and inspection activity, total usage and budget stops. Count a separate utility querying the database for author exploration even if later deleted. Exclude application code and tests. Attribute activity using the historical #384 rule, keeping mixed batches separate. Inspect full CLI batches separately because combining commands can move usage between categories.

## Results

[Ten trials](results.csv) · [Activity estimates](activities.csv) · [Exploratory utility review](probe-review.json)

All ten independent grades passed, with five deliveries and two forced search failures each. Every author received the fixture overview and reached the budget threshold. Counts include every session. Numerical measurements below are medians of five.

| Condition | Independent | Submitted tests | Charged | Gross | Production LOC | Test LOC | Scan entries |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standard | 5/5 | 0/5 | 41,972 | 564,568 | 53 | 211 | 13,702 |
| Guided | 5/5 | 2/5 | 41,406 | 525,872 | 46 | 220 | 13,696 |

Production LOC was lower in all five guided pairs. LOC counts net nonblank lines in the existing production and test paths, including the ten lines of a permissions probe in slot 3. Gross tokens include cached input. Charged usage includes overshoot at the last update. No author finished below 40K, so these trials cannot demonstrate lower cost to completion.

### Where the work went

Mean charged tokens per session under the #384 activity rule. Uncached input follows the preceding action, output follows the current one. The listed categories are a subset. A single request containing multiple actions can fall under mixed instead of verification or discovery.

| Activity | Standard | Guided |
|---|---:|---:|
| SDK discovery | 5,913 | 11,380 |
| Database inspection | 3,071 | 6,331 |
| Publication inspection | 2,105 | 3,622 |
| Performance inspection | 0 | 943 |
| Source inspection | 9,464 | 2,840 |
| Mixed | 6,403 | 6,113 |
| Editing | 3,815 | 7,240 |
| Verification | 5,492 | 230 |

A sensitivity check tagged batches containing SDK commands or MCP calls, including their other work. Mean charged tokens for these batches increased from 15,662 to 25,931. The guided value was higher in every pair. This overlaps the table. These are approximate allocations, not measured times or isolated command costs.

Across all five attempts per group, CLI snippet calls increased from 6 to 21 and CLI plus MCP lookup requests from 76 to 100. One standard author used MCP (19 calls). No guided author used MCP. Database calls excluding CLI help increased from 18 to 22. The guide appears to encourage authors to use snippets alongside signature searches. All ten requested ElasticPerInputDocuments, PostgresPerInputIndex, PublicationOutbox, PublicationContext, ElasticPublicationFixture, PublicationReceipt and PublicationScanMeter. ElasticPublicationFixture requests fell from 24 to 17, including pagination and help. Five CLI requests across both groups specified limits above ten. Every CLI lookup user received repeated guidance, with 3,988 to 8,327 duplicate characters per session among intact captured single-line responses. This excludes truncated output and MCP and does not represent charged tokens.

### Custom inspection and verification

Manual review covered transient author commands, file edits and final sources. Standard authors wrote standalone database checks in slots 0 (permissions and sample rows), 3 and 8 (role permissions), and 4 (a temporary clone/drop check). Guided slot 5 queried joined live rows for selected locations. These capabilities extend beyond the static snapshot. Counting all exploratory utilities yields 4/5 vs 1/5. Restricting to data or metadata queries excludes the clone smoke test and yields 3/5 vs 1/5. Counting only sample data queries gives 1/5 in each. These counts do not establish that any particular utility was unnecessary.

| Slots | Submitted test outcome |
|---|---|
| 0, 8 | HTTP client rejected non-ASCII source-version headers. |
| 1, 6 | Offline NuGet restore failed for Microsoft.Extensions dependencies in console projects referencing the web application. |
| 2, 5 | Passed independent test replay. |
| 3 | Only a role probe. Exit zero is retained in replay, with missing participant tests. |
| 4, 9 | CS1061 accessing Item3 after projecting a pair. |
| 7 | PostgreSQL 42601 in cleanup from two updates in a single parameterized command. Earlier assertions cannot be inferred from cleanup alone. |

Keep the guide optional. The discovery objective remains unmet. First measure compact multi-symbol lookup with deduplicated guidance on archived requests ([SDK #1118](https://github.com/cohesivesystems/cohesive/issues/1118)). Consider a compilable web-referencing test template and a typed delivery timestamp accessor separately. The small cohort and capped usage limit generalization.

## Reproduction

Prepare two isolated copies of the [#399 overview](../publication-focus-399/README.md#reproduction) under ROOT/standard and ROOT/guided, including tools, stages, trees, packages.json, inspection.json and control. Exclude runs and frozen outputs. Use the same Python paths and pinned execution server. Run the existing preflight on each copy with --outbox before preparing the schedule. Preserve private transcripts outside this repository. For a new campaign review the individual test arguments and exploratory utilities independently.

```sh
python3.13 entry.py "$ROOT" "$BINARY" prepare
python3.13 entry.py "$ROOT" "$BINARY" batch
python3.13 report.py "$ROOT" replay 0 1:dll 2 3 4 5 6:dll 7 8 9
python3.13 report.py "$ROOT" report .
```
