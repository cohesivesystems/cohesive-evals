# Randomized guide availability in Load Search

[Issue #237](https://github.com/cohesivesystems/cohesive-evals/issues/237) asks whether offering a runnable example changes the cost of extending the same application on the same SDK. The [trial records](results.json) pair each frozen implementation with its token counters, grade, LOC and diff. See the [LOC comparison](../LOC.md) for the earlier six-arm samples.

## Findings

All 12 authors completed within budget. All 12 passed the original and extended checks on the pinned SDK. The guided arm consumed fewer charged tokens in three of six matched pairs. The data give little reason to expect a consistent saving from offering this example.

| Model | Guide | Median charged tokens | Median final LOC | Median growth | Median changed lines |
|---|---|---:|---:|---:|---:|
| GPT-6.2-sol | Off | 40,534 | 75 | +34 | 45 |
| GPT-6.2-sol | On | 38,201 | 79 | +38 | 52 |
| Claude Sonnet 5.5 | Off | 25,796 | 71 | +30 | 36 |
| Claude Sonnet 5.5 | On | 26,093 | 71 | +30 | 34 |

Within each block, the difference is guided minus unguided. A negative value indicates fewer tokens or lines with the guide.

| Model | Block | Tokens off | Tokens on | Token difference | Final LOC off | Final LOC on | LOC difference |
|---|---:|---:|---:|---:|---:|---:|---:|
| GPT | 1 | 51,518 | 38,201 | −13,317 | [75](1/gpt-off.cs) | [76](1/gpt-on.cs) | +1 |
| GPT | 2 | 40,534 | 53,732 | +13,198 | [75](2/gpt-off.cs) | [80](2/gpt-on.cs) | +5 |
| GPT | 3 | 30,133 | 22,705 | −7,428 | [79](3/gpt-off.cs) | [79](3/gpt-on.cs) | 0 |
| Claude | 1 | 25,796 | 33,823 | +8,027 | [71](1/claude-off.cs) | [71](1/claude-on.cs) | 0 |
| Claude | 2 | 19,087 | 23,417 | +4,330 | [71](2/claude-off.cs) | [71](2/claude-on.cs) | 0 |
| Claude | 3 | 28,367 | 26,093 | −2,274 | [77](3/claude-off.cs) | [71](3/claude-on.cs) | −6 |

The median of the three paired token differences was −7,428 for GPT and +4,330 for Claude. In every pair, the direction of the token change followed uncached input. For example, GPT used 8,845 fewer uncached input tokens and 1,417 more output tokens in block three while delivering the same final LOC. These counters cannot isolate how much time an author spent understanding the SDK.

## Design

We built [faa7818c](https://github.com/cohesivesystems/cohesive/tree/faa7818cd315d3be2970193c2263c90bfd04489b) once with default v3 storage, including the optional lookup fix. The complete reference passed all 14 checks before dispatch. Each trial had the same 41-LOC stage-six Search.cs, project, SDK assemblies, XML documentation, package feed and stage-seven obligations. The guide group also received a 40-LOC [catalog example](https://github.com/cohesivesystems/cohesive/blob/faa7818cd315d3be2970193c2263c90bfd04489b/eng/examples/rooted-page/Program.cs), its project and lockfile, and one prompt note explaining how to run it. The experiment measures offering that bundle. It cannot distinguish seeing the note from reading or executing the example.

We randomly assigned four combinations to launch slots within each of three blocks using Python 3.13 and seed 2542314510. The launcher saved the schedule before dispatch. Trials within each block ran concurrently in fresh disconnected author workspaces. The next block waited for all four controllers. Claude with the guide happened to launch before Claude without it in all three blocks. Slots describe launch order, not completion order.

The [pilot controller](../README.md#reproduce) stops at 45 minutes or the first usage report reaching 60,000 uncached input plus output tokens. No feedback from the private grader reaches the authors. We froze only Search.cs, then graded the original 11 checks and the [extended 14](../repeated/README.md#extended-replay) separately against the same build with fresh databases. The guide contributes no lines to the submission. Three pairs per model give a small descriptive comparison. Differences in median usage and the median of within-block differences can disagree.

## Reproduce

Follow the [pilot prerequisites](../README.md#reproduce) to extract the pinned controller and export PYTHONPATH. Use absolute paths for a new scratch directory X, the Cohesive repository SDK containing the pinned commit, and the matching Linux exec server BIN. Install cloc 2.08 for collection. From relations/sequence/materialized-view run

```sh
python3.13 twelve/authors/guide_results.py build "$X" --sdk "$SDK"
python3.13 twelve/authors/randomized.py "$X" "$BIN"
python3.13 twelve/authors/guide_results.py grade "$X"
python3.13 twelve/authors/guide_results.py collect "$X"
```

The second command uses authenticated GPT and Claude clients for twelve live turns. Grading skips completed grades and can run while submissions arrive. Collection requires all twelve. The results directory contains source and reconciled metrics. Preserve raw event logs privately. Separate build directories can produce different DLL hashes, so compare feed hashes within a campaign.
