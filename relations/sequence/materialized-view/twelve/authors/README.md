# Authoring Load Search across six configurations

The [paired inspection study](inspection/README.md) compares source-only diagnosis with the same task plus a bounded `cohesive explain` response.

The [blind multi-defect benchmark](blind/README.md) asks readers to triage four leads, fix confirmed faults and leave clean files unchanged. The [Gemini 4 Neon extension](neon/README.md) uses the same 18 cases. The [matched 200K comparison](matched/README.md) pairs both Cohesive layouts on each of six inputs.

The [diagnosis and repair experiment](repair/README.md) tests whether readers can explain stale documents, repair owner routing and write a regression case that catches the original defect.

See the [reader experiment](readers/README.md) for predictions, dependency tracing and a graded change across six arms, the [randomized guide comparison](randomized/README.md) for the fixed SDK experiment and [application LOC](LOC.md) for the six-arm breakdown.

See the [36-trial follow-up](repeated/README.md) for guided SDK authoring and a separate calibrated holdout. The original pilot follows.

[Issue #232](https://github.com/cohesivesystems/cohesive-evals/issues/232) asks whether the shorter Cohesive reference also takes fewer tokens to extend. The [runtime comparison](../typescript/README.md) used hand-written implementations. This experiment grades independent model submissions and measures the work of authoring them.

**All twelve frozen submissions passed all eleven checks.** Both GPT Cohesive submissions stopped at the token limit. The other ten authors completed normally. The shorter SDK reference did not produce lower charged token usage in this pilot.

| Arm | GPT charged | Claude charged | GPT lines + / − | Claude lines + / − |
| --- | ---: | ---: | ---: | ---: |
| Conventional C# | [16,605](results/gpt-csharp.cs) | [32,839](results/claude-csharp.cs) | 236 / 78 | 152 / 54 |
| Conventional TypeScript | [18,034](results/gpt-conventional.ts) | [23,231](results/claude-conventional.ts) | 99 / 26 | 74 / 35 |
| Effect | [20,547](results/gpt-effect.ts) | [17,702](results/claude-effect.ts) | 106 / 29 | 39 / 10 |
| Alchemy Domain | [18,980](results/gpt-alchemy.ts) | [17,913](results/claude-alchemy.ts) | 99 / 26 | 49 / 13 |
| Cohesive #741 | [60,404](results/gpt-parent.cs) | [33,067](results/claude-parent.cs) | 139 / 10 | 32 / 2 |
| Cohesive #749 | [67,352](results/gpt-candidate.cs) | [43,492](results/claude-candidate.cs) | 39 / 3 | 33 / 3 |

Git line changes compare the submission to its supplied starter. The models were GPT `gpt-6.2-sol` and Claude `claude-sonnet-5-5`. Charged tokens equal uncached input plus output. The controller froze the two budget-limited submissions at the first reported crossing. Their overages were 404 and 7,352 tokens respectively. The table includes the overages. Neither stop establishes how much the model would have used to finish voluntarily.

## Where the extra tokens went

On #749 GPT added only 39 lines and generated 3,799 output tokens, fewer than its conventional C# output of 4,514. The difference was in uncached input, 63,553 versus 12,091. GPT completed 15 shell commands on #749 with 145,243 logged output bytes, compared with four commands and 10,572 bytes on conventional C#. The controllers and model caches make these byte counts descriptive. They cannot assign token costs to particular commands.

On #741 GPT issued 34 commands with 256,530 logged output bytes. The submission introduced custom grouped child lookups, an intermediate projected record, a JSON converter and separate change routing to avoid multiplying child rows. Claude used the built-in sibling collections on the same #741 starting point. Both authors used the built-in collections on #749. These submissions support testing a compact example showing independent collections and bounded lookups. They do not show that grouping itself causes lower or higher token use.

All checks passed, so this task cannot distinguish correctness between arms in this sample. Before estimating success rates, add independent cases for simultaneous high-cardinality siblings, an owner move followed by deletion and a recovery boundary inside shared fan-out. Keep the current results as a fixed baseline.

## What the authors received

Each author got the [prior six requirements](../../pilot/tasks.md), the [twelve-input extension](../task.md), a stage-six implementation and the stage-seven contract. The existing implementation needs edits to compile against that contract. The change adds three child collections, optional and chained lookups, and ownership changes. The grader exercises the same [eleven checks](../README.md#obligations) in a fixed order.

- Conventional C# uses the earlier pilot starter. The two Cohesive starters share its cumulative requirements and use the stage-six typed relation. The #749 starter opts into grouping. Both use assemblies and XML docs from the exact [six-arm builds](../typescript-sdk.json). No SDK source or finished twelve-input reference is mounted.
- TypeScript uses [equivalent API wording](node.md) and the same SQL and MongoDB obligations. The [builder](campaign.py) strips extension logic from the shared store and combines the stage-six implementation with each arm's existing orchestration. The Alchemy arm starts with header and stop events and needs to extend the aggregate and view. Each author may edit one file. The TypeScript starter already has the database handle, while C# must update the constructor.
- The same pinned controller sources as the [pilot](../../pilot/README.md#reproduce) run fresh GPT and Claude contexts with network-disabled author containers, offline builds, no live services and no grader feedback. The 45-minute or 60,000 uncached input plus output budget stops at the first reported crossing. Sessions can overlap. The grader gets only the frozen source and evaluator-owned inputs. It runs in a separate disconnected container with fresh PostgreSQL and MongoDB. It classifies setup, compile, unsupported observation and runtime errors separately from named failures.

[Recorded results](results/results.json) identify prompts, input manifests, models, image IDs, source, usage and verdicts. The collector replays usage notifications and checks each starter, prompt and grade before retaining code. Claude and GPT expose different tool interfaces and caching patterns. Compare token use within a model. The checks sample the graph, so a pass cannot certify all legal input combinations or prove that an implementation used every prescribed abstraction. This is one trial per cell.

## Reproduce

Use the [pilot prerequisites](../../pilot/README.md#reproduce) and [six-arm runtime setup](../typescript/README.md#reproduce). Keep the measured SDK build directories. The original Docker architecture was Linux arm64. The Node image ID is pinned in campaign.py. The controllers need authenticated clients and send the task and requested workspace content to each provider. Raw sessions stay outside Git.

From the repository root, with a new absolute scratch directory in `R`, the six-arm output in `BUILDS`, and the matching Linux Codex exec server in `BIN`, run

```sh
git archive dffeb9c76a8ea5c13e38cba1479716d25069fad9 cross-layer/order-fulfillment/full-stack/driver | tar -x -C "$R" --strip-components=3
export PYTHONPATH="$PWD:$R/driver:$PWD/relations/sequence/materialized-view/pilot:$PWD/relations/sequence/materialized-view/twelve"
cd relations/sequence/materialized-view
mkdir "$R/node"
cp twelve/typescript/package*.json "$R/node/"
(cd "$R/node" && npm ci --os linux --cpu arm64 --ignore-scripts --no-audit --no-fund)
cid=$(docker create --network none node:24-bookworm)
docker cp "$cid:/usr/local/bin/node" "$R/node-linux"
docker rm "$cid"
for model in gpt claude; do
  for arm in csharp parent candidate conventional effect alchemy; do
    folder="$R/$model-$arm"
    python3.13 twelve/authors/campaign.py "$folder" "$model" "$arm" --builds "$BUILDS" --modules "$R/node/node_modules" --binary "$BIN"
    python3.13 twelve/authors/evaluate.py "$folder"
  done
done
python3.13 twelve/authors/evidence.py "$R" "$BUILDS" "$R/results"
```

The first two conventional C# dispatches used the pilot command directly. The shared dispatch function preserves those inputs. To use a new runtime build directory, verify its source and revision pins against the recorded campaign before collecting evidence.
