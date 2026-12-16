# Rooted-view discovery follow-up

**All eight submissions passed, up from six of eight.** Both models built the required Cohesive view from a stub after missing that task in the [original pilot](../README.md). Both finished stage 1 within budget. In stage 2 GPT still hit the token limit on Cohesive, with a passing submission. The other seven turns finished normally.

## Paired results

Read each cell from original to repeat. Charged tokens include uncached input and output. Seconds cover the author turn. Each stage starts independently, so the second stage uses the same qualified reference in both trials. [Run records and hashes](results/results.json) include all eight attempts. Each row links to its frozen submission.

| Stage | Model and stack | Correctness | Uncached input | Charged tokens | Shell commands | Seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 1 | [GPT Conventional](results/1-gpt-Conventional.cs) | Pass → Pass | 10,539 → 25,148 | 22,159 → 36,373 | 11 → 12 | 245 → 235 |
| 1 | [Claude Conventional](results/1-claude-Conventional.cs) | Pass → Pass | 7,113 → 7,167 | 12,261 → 12,360 | 3 → 3 | 38 → 36 |
| 1 | [GPT Cohesive](results/1-gpt-Cohesive.cs) | Runtime exit → Pass | 57,698 → 33,619 | 62,212 → 39,862 | 36 → 30 | 136 → 162 |
| 1 | [Claude Cohesive](results/1-claude-Cohesive.cs) | Runtime exit → Pass | 45,705 → 6,023 | 55,008 → 7,840 | 21 → 3 | 83 → 20 |
| 2 | [GPT Conventional](results/2-gpt-Conventional.cs) | Pass → Pass | 11,466 → 11,181 | 24,701 → 24,830 | 14 → 11 | 279 → 289 |
| 2 | [Claude Conventional](results/2-claude-Conventional.cs) | Pass → Pass | 7,942 → 6,235 | 11,196 → 9,078 | 4 → 4 | 31 → 27 |
| 2 | [GPT Cohesive](results/2-gpt-Cohesive.cs) | Pass → Pass | 53,759 → 54,678 | 61,909 → 61,207 | 35 → 26 | 193 → 160 |
| 2 | [Claude Cohesive](results/2-claude-Cohesive.cs) | Pass → Pass | 34,932 → 6,359 | 39,804 → 8,745 | 13 → 4 | 49 → 21 |

## Interpretation

* **Initial setup improved for both models.** On Cohesive, Claude went from custom storage to the requested adapter with 86% fewer charged tokens. GPT went from an unchanged stub to a passing view with 36% fewer charged tokens. GPT took longer to finish than it took to hit the original budget cap.
* **The extension shows different results.** Claude's Cohesive charge fell from 39,804 to 8,745 tokens. GPT's fell just 1%, and uncached input increased by 919 tokens. GPT supplied a bounded Facility reader and optional traversal before its turn was interrupted.
* **The controls varied too.** Both conventional repeats passed at both stages. GPT's combined conventional charge rose from 46,860 to 61,203 tokens. Claude's fell from 23,457 to 21,438. With one repeat per cell, these comparisons cannot separate a documentation effect from run-to-run variation.

GPT's sixth shell command returned the guide header in both Cohesive turns. The collector records this as `firstGuideOutput`. Claude's redacted shell events retain lengths and categories only, so its exposure is verified at the workspace level. The [package-only follow-up](../package-only/README.md) compares the same example delivered only through NuGet with the workspace copy.

## Design and reproduction

Repeat the paged backfill and Facility name checkpoints once per model and stack, eight fresh sessions in total. Compare each outcome with its [original attempt](../results/results.json). Retain all submissions at budget stops. Evaluate cumulative correctness first, then uncached input, commands and author time. A single repeat gives descriptive evidence only.

The only author-visible change is [PostgresRootedView.cs.txt](PostgresRootedView.cs.txt) beside Search.cs in the Cohesive workspace. The file is identical to the [tested SDK example](https://github.com/cohesivesystems/cohesive/blob/815a8b6c1041a5bd4e108a0afc147219ff929333/eng/examples/rooted-view/PostgresRootedView.cs) packaged by [SDK PR #705](https://github.com/cohesivesystems/cohesive/pull/705). The .txt suffix keeps it out of the compilation. This measures a directly visible guide. It does not establish how readily an author will find the example inside a NuGet archive.

Keep the original SDK, dependencies, tasks, checkpoints and controller budgets. Conventional repeats receive no guide. Compare the current grades to the original pilot's corrected grades. Use the [pilot setup](../README.md#reproduce) with a new output root, passing `--quickstart` to both author.py and collect.py. Store the single corrected grade per submission in `grade`. The collector verifies the baseline manifests after removing the expected guide from Cohesive and rejects changes to prompts, packages, models or runtime images.
