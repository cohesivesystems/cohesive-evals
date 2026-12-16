# Load Search authoring rerun · COH-166

**GPT completed both seven-stage chains with the updated SDK. Claude still hit a migration problem in its own code.** Cohesive passed 20 of 26 submissions, up from 14 in the previous pilot. Conventional C# passed 16 of 26 under expanded SQL observation, down from 19 on unchanged conventional packets. The difference between pilots includes variation in model output. These are single attempts on related tasks.

## Matched outcomes

The table uses the diagnostic replay for stages 10–14. Costs include failures and count stage 8 once per model and implementation. Charged tokens are uncached input plus output, with no price weighting.

| Model | Conventional passed | Cohesive passed | Conventional tokens | Cohesive tokens | Cohesive change |
|---|---:|---:|---:|---:|---:|
| GPT | 13/13 | 13/13 | 234,379 | 343,872 | +46.7% |
| Claude | 3/13 | 7/13 | 282,533 | 196,257 | −30.5% |
| Both | 16/26 | 20/26 | 516,912 | 540,129 | +4.5% |

Across the 16 pairs where both submissions passed, Cohesive used 386,774 tokens against 293,568 for conventional C#. Cohesive used fewer in 9 pairs. The 13 GPT pairs account for most of the matched evidence. Only three Claude pairs passed on both sides, using 42,902 tokens with Cohesive and 59,189 with conventional C#.

### How starter choice affected the result

Each row includes its shared stage 8 start. Each later stage used either the preceding qualified reference or that model’s preceding submission, including failed work. The last two columns count stage 14 code lines even when the submission failed. Each pair of values lists conventional C# first and Cohesive second.

| Model | Starter | Passes out of 7 | Charged tokens | Final code lines |
|---|---|---:|---:|---:|
| GPT | Reviewed | 7 / 7 | 143,909 / 147,385 | 417 / 103 |
| GPT | Own submission | 7 / 7 | 101,391 / 204,216 | 454 / 104 |
| Claude | Reviewed | 3 / 6 | 165,298 / 112,996 | 393 / 113 |
| Claude | Own submission | 1 / 2 | 132,514 / 92,400 | 401 / 108 |

GPT’s Cohesive cost premium was concentrated in the cumulative chain. Facility aliases, equipment and stop cancellation alone consumed 150,715 charged tokens in that chain. With reviewed starters GPT spent only 2.4% more overall. GPT used 174 shell commands with Cohesive and 77 with conventional C#. Claude used 69 and 62 respectively.

## Where chains broke

- Both Cohesive chains started with the qualified stage 7 application using explicit table bindings. Reviewed starters from stage 9 onward use unified input registrations. GPT [migrated its chain](results/gpt-Cohesive-cumulative-10.cs) and passed. Claude [declared a composite alias relationship](results/claude-Cohesive-cumulative-10.cs) and retained the prior registrations. Opening the view failed for Customer, Facility, FacilityAlias and Stop. That same failure persisted through stage 14. Later requirements in that chain remain untested.
- Claude’s conventional chain missed source overflow in EV-09-2 from stage 9 onward. Independent conventional work also missed that overflow at stage 9 and raised runtime errors on stages 10 and 11. The repeated chain failures represent one persistent defect on each side.
- Claude’s reviewed route search changed the supplied name to a prefixed or suffixed name in both arms. EV-14-1 checks published keys under the host’s exact name. The prompt mentions publication per view name. Make this exact-name expectation explicit before repeating.
- At stage 11 three Cohesive attempts passed, up from zero in the previous pilot. Both reviewed Cohesive submissions passed the shipment-note change at stage 13.

## Why the primary scores need a replay

| Scoring | Arm | Pass | Named failure | Runtime | Unsupported | Build |
|---|---|---:|---:|---:|---:|---:|
| Frozen | Conventional | 8 | 13 | 2 | 3 | 0 |
| Frozen | Cohesive | 20 | 1 | 5 | 0 | 0 |
| Diagnostic | Conventional | 16 | 8 | 2 | 0 | 0 |
| Diagnostic | Cohesive | 20 | 1 | 5 | 0 | 0 |

The frozen observer matched the prior single-observer replay. It missed equivalent joined alias reads with paired arrays or JSON keys and some bounded reverse reads. One additional [observer](methods/sensitivity.py) ran against all 40 submissions and 10 clean references from stage 10 onward. Six conventional EV-10-1 failures and two unsupported outcomes became passes. One unsupported outcome exposed EV-14-1. No Cohesive outcome changed. Both observers passed 18 existing controls. The additional rules were informed by submitted answers. Treat the replay as exploratory. The original scores remain intact.

## Provenance and next experiment

Eval revision 0195dea5ff410cc177c16e10a48f1f050a1f0dcd used SDK 97306c7cd680674f2f17464403ce9436995d687d. The prior SDK was 5d2425c6a882ba8bc93de68b6c6be536103d2ef5. Changes included the Cohesive starters, SDK guide and binaries. The conventional packets, assembled scorer programs, model IDs, execution helper, schedule and budgets matched the prior pilot. The SDK effect cannot be separated from its examples and starter changes here.

The [pilot procedure](../README.md) applies with the [updated reference qualification](../../qualified-current.json) and a single frozen primary observer, `observe_reverse_arrays`. The local report collector checked that observer digest for every grade and calibration in place of the prior two-pass merge. The [supplemental observer](methods/sensitivity.py) applies to disposable scorer copies only.

GPT gpt-6.2-sol and Claude claude-sonnet-5-5 ran 52 fresh sessions. The limits were 45 minutes and 60,000 charged tokens per turn. 51 completed normally. GPT’s cumulative stage 10 Cohesive turn hit the token limit at 62,378. Its submitted code passed and the full usage is included. All 14 reference calibrations passed in disconnected grading with PostgreSQL, MongoDB and fresh-process readback. No scoring feedback went to authors.

Next, isolate the migration cost by comparing the existing explicit bindings with equivalent unified Input registrations in the stage 7 starter. Keep the SDK and guide fixed. Measure first failure, charged tokens and commands through stage 12. Qualify the new observer against independent positive and negative SQL examples before using it for primary scoring.

[Session table](sessions.csv) · [Manifest](manifest.json) · [Primary grades and usage](results/results.json) · [Diagnostic replay](replay.json) · [Reference qualification](../../qualified-current.json)
