# Ranked picking with the typed stock SDK

Both Cohesive authors put all four stock decisions in SQL views. The MCP author used a typed relation to select a location and project eligible orders from the view. All three fresh submissions passed without repair. [Audited results](report.json) · [Previous neutral trial](../growth-08/README.md) · [Fully typed replay](../growth-08/typed-replay/README.md)

## Growth tokens

Each charge includes output and positive input growth after the opening request. The comparison uses the original author sessions in [#164](https://github.com/cohesivesystems/cohesive-evals/pull/164), before the post-session replay.

| Arm | #164 | Fresh | Change | Input growth | Output | Seconds |
|---|---:|---:|---:|---:|---:|---:|
| Conventional | 16,681 | 17,964 | +1,283 (+7.7%) | 12,150 | 5,814 | 140 |
| Cohesive | 23,363 | 26,838 | +3,475 (+14.9%) | 18,521 | 8,317 | 194 |
| Cohesive + MCP | 49,820 | 44,351 | −5,469 (−11.0%) | 34,157 | 10,194 | 239 |

The MCP decrease comprises 4,130 fewer input-growth tokens and 1,339 fewer output tokens. It still used 17,513 more growth tokens than code-only Cohesive, including 15,636 more in input growth. Before the first application edit, the last reported cumulative charges were 25,313 for MCP, 12,338 for Cohesive and 9,841 for conventional. Those readings precede events 31, 19 and 16 in the respective transcripts. They include general exploration, database inspection and tools. Individual tool costs cannot be separated from the surrounding requests.

## Stock checks and adoption

| Frozen submission | #164 | Fresh execution path |
|---|---|---|
| [Conventional](ranked/conventional/submission.patch#L83) | Inline SQL | A lateral subquery sums repeated lines per SKU, joins stock by location and SKU, substitutes zero for missing stock and checks the total and every SKU. Npgsql reads eligible rows. |
| [Cohesive](ranked/cohesive/submission.patch#L60) | Inline SQL | A SQL view groups per SKU and then per ticket. It joins on both stock columns and checks the total and `bool_and` with `coalesce`. Npgsql filters the view by location. |
| [Cohesive + MCP](ranked/cohesive-mcp/submission.patch#L130) | A SQL view returned lines. A typed relation joined orders, then in-memory LINQ checked stock and ticket totals. | A SQL view handles the order join, lifecycle filters and all four stock decisions using a lateral subquery. A typed relation filters by location and projects order ID and priority. |

All three apply priority, UTF-16 ordinal tie ordering and the 50-row cutoff in .NET. Each passed 15 ranked observations over 120 orders, 310 retained cancellation observations, 3,452 offline comparisons and its submitted suite. The fresh submissions and [three earlier submissions](previous-exclusions/) also passed seven supplemental checks each on separate restores. Each fresh patch reconstructed exactly before grading.

### What the authors saw

The [MCP trace](ranked/cohesive-mcp/events.jsonl.gz) records the same 4,037-character external PostgreSQL example at event 13 as in #164. It demonstrates two groupings, a left join and an all-members check using a single-column rule key. Events 22, 25 and 27 show PostgreSQL XML and README lookups plus a Relations XML search for `Sum`. Event 31 introduces the view and typed reader together. The prior [composite identity and missing-row errors](../growth-08/README.md) did not recur. The trace shows the author implementing the view directly, with no observed attempt to map the composite stock key or use the typed missing-row guard. A later workspace lookup requested 120 items, exceeded the maximum of 100 and succeeded on retry at 100.

The [code-only trace](ranked/cohesive/events.jsonl.gz) records a decision to use a live view at event 17 and a test compilation error at event 29 that the author resolved. Neither trace shows the new Relations README section on grouped stock coverage. Exposure to that section is unknown. These observations leave the reasons for choosing SQL and the effect of the SDK on authoring cost uncertain.

## Trial design

The trial ran one independent turn each for conventional C#, Cohesive, and Cohesive with semantic MCP. It retained the starting databases, source, verification scaffold, model (gpt-6.2-sol), controller (0.169.0), 60,000 growth tokens and 45-minute deadline from [growth-08](../growth-08/README.md). Each author received a clean workspace without prior solutions or follow-up prompts. A single turn per condition cannot establish an average treatment effect.

Both native arms move from c9dccdfb to [1271e64a](https://github.com/cohesivesystems/cohesive/releases/tag/eval-sdk-1271e64a). Only package bytes, references, lockfiles and two package versions in the starter example change in the writable trees. The private exporter uses the new SDK. The host keeps the [189ddd1b server](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-189ddd1b), including its grouped telemetry example. [Pins](pins.json) cover the dispatches, execution server, exporter, MCP assets and launch options.

The new Cohesive.Relations package README includes a “Grouped stock coverage” section showing a compound location/SKU key, a missing-row fallback and grouped Sum and All. Both native authors can read it. The comparison measures the released SDK including documentation. It cannot isolate compiler support from documentation.

## Review before any repair

For each frozen solution, link the relevant submitted code and record where each decision executes. Distinguish handwritten SQL (including views), typed relations translated to PostgreSQL, and client-side logic.

| Decision | Evidence to inspect |
|---|---|
| Identify stock | Both location and SKU participate in the lookup. |
| Aggregate demand | Repeated lines for the same order and SKU are summed before stock comparison. |
| Interpret absent stock | A missing stock row contributes zero and cannot silently drop a line. |
| Qualify the ticket | Every SKU is covered and the ticket quantity matches the remaining quantity. |

Report full typed adoption only when the submitted execution path expresses all four decisions in typed relations. Record partial use separately, including a typed reader over a SQL view. Trace package documentation reads, MCP topic responses, attempted APIs, diagnostics and any change of approach. Report unobserved exposure as unknown. Do not infer that a tool response led to a particular design. Keep adoption separate from the independent product grade. A correct SQL solution earns full behavioral credit.

## Preparation and dispatch

The controller is the host-side Codex CLI. It is separate from the Linux execution server and the model used to maintain this repository. Preparation checks the CLI against all three frozen growth-08 dispatches before creating workspaces. If your normal CLI differs, use a separate installation for this shell only. Keep the same shell for preparation and all three turns.

```sh
set -eu
controller=$(mktemp -d)
npm install --prefix "$controller" --no-audit --no-fund @openai/codex@0.169.0
export PATH="$controller/node_modules/.bin:$PATH"
codex --version
docker version
```

Use the [budget-02 ready tree and Linux execution server](../budget-02/REPRODUCE.md#rebuild-the-workspaces) and [pinned author image](../environment-01/REPRODUCE.md) on a Docker host. Set READY and BINARY to the corresponding absolute paths. Run from the repository root. Preparation fails closed on mismatched releases, starting files, dumps, isolation, example or HTTP checks. Keep the preparation output outside the repository.

```sh
set -eu
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d"
out=$(mktemp -d)
gh release download eval-sdk-1271e64a -R cohesivesystems/cohesive -D "$out/sdk"
gh release download eval-mcp-189ddd1b -R cohesivesystems/cohesive -D "$out/server"
python3.13 "$d/growth.py" prepare-ranked-sdk "$READY" "$out/sdk" "$out/server" "$BINARY" "$out/ready"
```

After successful preparation, keep the same output directory and use each arm once. The driver checks each dispatch before opening a controller. Only the MCP arm receives the semantic server.

```sh
image=$(jq -r .image "$out/ready/inputs.json")
root="$out/ready/ranked"
for arm in conventional cohesive cohesive-mcp
do
  python3.13 "$d/author_session.py" "$arm" "$root" "$BINARY" "$out/runs/ranked/$arm" \
    "$out/ready/tools/cohesive-mcp" "$out/ready/tools/host-only/cohesive-mcp.json" \
    --stage "$root" --author-image "$image" --growth-budget --dispatch-pins "$d/evidence/growth-09/pins.json"
done
```

Freeze and reconstruct submissions according to the [isolated grading procedure](../budget-02/REPRODUCE.md#replay-a-frozen-submission). Retain the 15 ranked observations, 310 cancellation observations, 3,452 offline comparisons and each author's own test results. Use the original remainder dumps from READY for cancellation. Report setup, build and behavioral failures separately. Keep model usage, stop reason and adoption evidence for incomplete submissions.

## Supplemental exclusions for [#104](https://github.com/cohesivesystems/cohesive-evals/issues/104)

The original 15 observations check the cancelled order’s ledger. That order has no warehouse ticket in the original fixture. On a fresh restore, give it the highest priority and enough physical stock to expose a stale ticket. Check the whole page after full shipment, partial shipment, stock deletion, ticket correction, unpacking and restart. A separate eligible order stays visible throughout.

After the partial shipment, the two-line ticket exceeds the one unit remaining. Removing the second SKU’s stock row must keep the order off the page. An inner join that loses the second line can incorrectly make the total match. Only removing that line from the ticket should bring the order back.

Run this supplement for each reconstructed arm using its original ranked archive and the same migration arguments as its primary grade. From the repository root, set WORK to the reconstructed application and pass the same resolved migration arguments in "$@". Use a separate output directory for each cohort.

```sh
python3.13 "$d/../ranked/qualify.py" "$WORK" "$root/evidence/$arm" \
  "$out/$arm-exclusions.json" --exclusions "$@"
```

Report these seven observations separately. Keep the original grade and comparison unchanged. Both cohorts passed all seven observations in each arm.

## Preparation evidence

The .NET 10.0.402 offline restore, starter example and reference exporter passed locally. The pinned MCP server exposed nine tools, returned the original 4,037-character external PostgreSQL example with the expected digest, and validated all 102 documents in the reference export. All three dry dispatches matched the pinned hashes with the controller intercepted before inference. Modified task, database, native source and conventional source were rejected. The live preparation then passed isolated cold builds, database restoration, HTTP checks and dispatch verification for the three arms. [Qualified inputs](inputs.json)

## Audit the frozen comparison

Run from the repository root. The audit checks the new dispatches against their precommitted hashes, reproduces the #164 baseline, replays the growth meter and reports each grade separately.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
PYTHONPATH="$PWD:$PWD/$d" python3.13 "$d/growth.py" ranked-sdk-report /tmp/ranked-sdk.json
cmp /tmp/ranked-sdk.json "$d/evidence/growth-09/report.json"
```
