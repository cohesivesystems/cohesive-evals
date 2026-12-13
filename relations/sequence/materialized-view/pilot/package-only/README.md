# Finding a rooted-view example inside NuGet

**All eight attempts passed within budget.** Both models built the view from a stub and added Facility names when the example was available only through the adapter package. The four conventional controls passed as well. Each attempt started independently from the same code as the corresponding [original](../README.md) and [workspace](../discovery/README.md) attempts.

## Charged tokens by attempt

Charges include uncached input plus output. The original Cohesive stage 1 attempts failed. Both original GPT Cohesive turns and its stage 2 workspace turn reached the limit. All other turns finished normally. Follow the row links for source and [results.json](results/results.json) for grades, counters, runtime identities and hashes.

| Task | Model and stack | Original | Workspace | Package only | Package-only shell commands | Package-only seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Paged backfill | [GPT Conventional](results/1-gpt-Conventional.cs) | 22,159 | 36,373 | 19,038 | 14 | 232 |
| Paged backfill | [Claude Conventional](results/1-claude-Conventional.cs) | 12,261 | 12,360 | 11,073 | 3 | 34 |
| Paged backfill | [GPT Cohesive](results/1-gpt-Cohesive.cs) | 62,212 | 39,862 | 48,543 | 36 | 209 |
| Paged backfill | [Claude Cohesive](results/1-claude-Cohesive.cs) | 55,008 | 7,840 | 18,205 | 7 | 29 |
| Facility names | [GPT Conventional](results/2-gpt-Conventional.cs) | 24,701 | 24,830 | 25,854 | 16 | 319 |
| Facility names | [Claude Conventional](results/2-claude-Conventional.cs) | 11,196 | 9,078 | 9,338 | 4 | 28 |
| Facility names | [GPT Cohesive](results/2-gpt-Cohesive.cs) | 61,909 | 61,207 | 40,976 | 33 | 194 |
| Facility names | [Claude Cohesive](results/2-claude-Cohesive.cs) | 39,804 | 8,745 | 18,177 | 9 | 27 |

## What the evidence shows

* GPT's shell returned the guide header on commands 11 and 20 respectively, compared with command 6 in each workspace attempt. GPT finished the Facility extension within budget for the first time in these three trials. Seeing the guide later did not consistently mean using more tokens.
* Claude used 36,382 charged tokens on Cohesive across both stages, between the original 94,812 and the workspace trial's 16,585. Claude's redacted logs record output lengths, so we cannot confirm it opened the guide.
* The two package-only Cohesive attempts cost more charged tokens in aggregate than the two conventional controls for each model. The control totals also varied across trials. There is only one observation per cell. The results support shipping the example and measuring it again on a different task, without establishing a causal effect or ranking the models.

## Isolation and reproduction

The guide was absent from the workspace root. The [SDK PR](https://github.com/cohesivesystems/cohesive/pull/705) adds the [playlist example](https://github.com/cohesivesystems/cohesive/blob/815a8b6c1041a5bd4e108a0afc147219ff929333/eng/examples/rooted-view/PostgresRootedView.cs), README introduction and XML remark. To avoid changing the runtime, we applied just those documentation changes and the .cs content type to the [original adapter](../../sdk/README.md). The package-only archive here retains the same ID and version in its own offline feed. Keep it isolated from the original feed and use an empty NuGet cache. Tests verify the guide bytes and equality of every original entry other than README, XML documentation and content types, including the DLL and dependency manifest.

Use the [pilot procedure](../README.md#reproduce) for stages 1 and 2 with `--package-only` on both author.py and collect.py. Run grade.py once per frozen submission into its `grade` directory using the original SDK and corrected scorer. The collector checks prompt and starting manifest hashes after accounting for the adapter archive and its lockfile digest. The conventional workspace receives no change.
