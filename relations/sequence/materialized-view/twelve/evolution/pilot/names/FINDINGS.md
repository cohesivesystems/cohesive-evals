# Load Search authoring with unified source registration

**All eight final applications passed all 38 checks and fresh-process readback after SQL observation corrections.** Both models used the supplied publication names. Over all 52 attempts, Cohesive passed 24 of 26 and conventional C# passed 22 of 26. Eleven conventional outcomes changed during diagnostic replay. The corrected comparison is exploratory.

## Authoring effort

Charged tokens count uncached input plus output, including unsuccessful attempts. Shared stage 8 starts count once in the totals. The percentages compare Cohesive with conventional C# within the same model. They measure token usage, not price.

| Model | Conventional passes | Cohesive passes | Conventional tokens | Cohesive tokens | Change |
|---|---:|---:|---:|---:|---:|
| GPT | 13/13 | 11/13 | 221,352 | 278,442 | +25.8% |
| Claude | 9/13 | 13/13 | 283,363 | 170,189 | −39.9% |
| Both | 22/26 | 24/26 | 504,715 | 448,631 | −11.1% |

In the 20 matched pairs where both passed, Cohesive used fewer tokens in 14. Its total was 338,126 against 410,043, a 17.5% reduction. GPT used 230,545 versus 199,241 across 11 pairs. Claude used 107,581 versus 210,802 across nine. This subset excludes unsuccessful work and depends on the corrected grades.

### Reviewed references versus each model's own prior submission

Each row includes the shared start and six later stages. Do not add the rows together. Final code lines count the submitted stage 14 application with cloc 2.08.

| Model | Starter | Conventional passed | Cohesive passed | Conventional tokens | Cohesive tokens | Conventional lines | Cohesive lines |
|---|---|---:|---:|---:|---:|---:|---:|
| GPT | Reviewed | 7/7 | 7/7 | 136,277 | 135,468 | 358 | 109 |
| GPT | Own submission | 7/7 | 5/7 | 94,038 | 151,778 | 412 | 117 |
| Claude | Reviewed | 5/7 | 7/7 | 164,341 | 96,880 | 381 | 105 |
| Claude | Own submission | 5/7 | 7/7 | 126,764 | 77,767 | 540 | 109 |

GPT spent nearly the same number of tokens on both reviewed paths. Its own Cohesive chain cost 61.4% more than its conventional chain, down from a little over twice as much in the [previous pilot](../inline/FINDINGS.md). The stage 10 alias change still consumed 54,843 tokens from a reviewed Cohesive starter and 48,285 from GPT's own starter. GPT issued 152 shell commands with Cohesive and 68 with conventional C#. Claude issued 66 and 57 respectively.

## What happened in the chains

- Claude completed the full Cohesive chain. The stage 10 registration failure from the prior pilot did not recur. The earlier [adapter-only replay](../inline/registration-replay.json) tested the SDK change independently using identical submitted code.
- GPT's [stage 12 Cohesive answer](results/gpt-Cohesive-cumulative-12.cs) filtered cancelled stops twice. The relation already excludes them. The application also replaced cancelled change images with null, so a change between two cancelled images could reach the SDK with neither image. Stage 13 retained that runtime failure. In a separate unscored check, forwarding both original images on disposable copies made both answers pass. GPT's [stage 14 answer](results/gpt-Cohesive-cumulative-14.cs) recovered by skipping calls when both images were null.
- Claude’s conventional submissions missed source overflow at EV-09-2 in both stage 9 attempts and the cumulative stage 10 attempt. Its reviewed stage 10 attempt supplied a malformed PostgreSQL array literal. Both chains passed from stage 11 onward after observer correction.
- The [route requirement](../../requirements.md#14--route-search) now says to use the exact host-supplied name, without prefixes or suffixes. All stage 14 answers passed the route checks after observation corrections. No author received grader feedback.

## Scoring evidence

The two observers selected before dispatch came from the prior pilot. The last two passes were developed after inspecting failures. Every replay used the same 40 sealed submissions from stages 10–14, ten clean references, original scorer programs and database images. Stages 8 and 9 retain their primary grades. All Cohesive passes and failures stayed the same on every pass.

| Conventional C# | Passed | Named failure | Application runtime | Observer exception | Unsupported |
|---|---:|---:|---:|---:|---:|
| [Frozen primary](results/results.json) | 11 | 3 | 1 | 5 | 6 |
| [Previous supplemental observer](replay.json) | 13 | 3 | 1 | 5 | 4 |
| [Quoted JSON keys](quoted-pairs.json) | 18 | 3 | 1 | 0 | 4 |
| [Combined diagnostic](combined.json) | 22 | 3 | 1 | 0 | 0 |

The raw primary archive records six runtime exceptions. Five arose in the probe itself. GPT's conventional chain declared PascalCase JSON fields for the alias pairs. The observer requested snake_case fields and threw before evaluating them. The first correction recognizes that declaration. The second recognizes Claude's bounded reverse scan with two equal-length arrays, a cursor and an explicit fourth limit parameter. The observer passes the actual bound to the existing assertion. Neither correction changes documents, expected pairs, fixtures or submissions. The combined observer passed [30 positive and negative controls](ObserverControls.cs.txt). The [observer functions](observers.py) extend the [prior SQL observer](../inline/methods/sensitivity.py) on disposable copies of Probe.cs.

Before another comparison, validate these encodings on new examples and freeze the combined observer. The two models have different cost profiles, and one attempt per cell cannot establish how often either will succeed.

## Run provenance

The [manifest](manifest.json) fixes GPT `gpt-6.2-sol`, Claude `claude-sonnet-5-5`, 60,000 charged tokens and 45 minutes per session. All 52 completed normally, using 953,346 charged tokens. The [session table](sessions.csv) links the four scores to each submitted filename, token counts, commands and code lines.

SDK [32fae869](https://github.com/cohesivesystems/cohesive/commit/32fae869298d3abaa00a52682760744895278397) provides unified source registration. The Cohesive arm received the updated assemblies, documentation and stage 7 starter. The stage 14 wording changed identically for both arms. All other conventional packets and the later reviewed application starters were byte-identical to their prior versions. Model variation, documentation, SDK and starter changes are not individually identifiable from these new runs.

The receipt collector used the [original qualification matrix](https://github.com/cohesivesystems/cohesive-evals/blob/b47f27e9947ded8cfbfce9eee300f00a022419ea/relations/sequence/materialized-view/twelve/evolution/qualified-current.json). The [qualification with clarified wording](https://github.com/cohesivesystems/cohesive-evals/blob/89fe5f6e562a124c912668c0d5cf57a1209826b1/relations/sequence/materialized-view/twelve/evolution/qualified-current.json) reproduced all 30 cases. Only the hashes of requirements.md and obligations.md changed. The primary observer and receipt collector match the preceding inline pilot. Prompts, logs and provider transcripts remain private.
