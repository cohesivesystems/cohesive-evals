# GPT authoring with inherited conventional infrastructure

**Reusing both helper groups did not reproduce the earlier cumulative saving.** Across six matched pairs, both inherited helpers together cost 126,441 charged tokens versus 117,139 with reviewed helpers (+7.9%). Each version was cheaper in three pairs. Trial 1 favored both inherited helpers by 514 tokens. Trial 2 favored reviewed helpers by 9,816.

All 24 GPT sessions completed. The frozen scorer passed 23. The remaining submission passed a separate diagnostic replay. The [study design](README.md#qualified-controls) held forward acquisition, projection and document writes fixed in the starters. GPT could change any application code during authoring.

## Results by starting code

Totals include all six attempts for each starter. Charged tokens are uncached input plus output. Edits count lines added and removed, including moves. Primary passes require fresh-process readback.

| Inherited helpers | Primary passes | Uncached input | Output | Charged | Edits | Commands |
|---|---:|---:|---:|---:|---:|---:|
| Neither | 6/6 | 91,470 | 25,669 | 117,139 | 964 | 39 |
| Owner lookup and paging | 6/6 | 93,878 | 26,670 | 120,548 | 1,150 | 39 |
| Publication | 6/6 | 87,933 | 24,011 | 111,944 | 1,257 | 31 |
| Both | 5/6 | 97,005 | 29,436 | 126,441 | 976 | 47 |

## Isolating each helper group

Within each stage and repeat, compare owner lookup twice, once with reviewed publication and once with inherited publication. Reverse the roles for the publication comparison. Each percentage compares summed charged tokens with and without the specified inheritance. Negative values indicate savings. These comparisons share submissions.

| Task | Owner lookup and paging | Cheaper pairs | Publication | Cheaper pairs |
|---|---:|---:|---:|---:|
| 10 · Customer facility names | −1.9% | 2/4 | +2.1% | 1/4 |
| 12 · Cancelled stops | +8.7% | 1/4 | +14.9% | 1/4 |
| 14 · Route summary | +12.9% | 0/4 | −7.5% | 4/4 |
| All stages | +7.8% | 3/12 | +0.3% | 6/12 |

- **Stage 10** had little difference in owner code. The combined totals were 31,064 reviewed and 31,107 inherited.
- **Stage 12** showed the largest interaction. Each helper alone used fewer tokens than reviewed across two trials. Together they cost 6,741 more. The [first owner-only edit](results/gpt-Conventional-owners-12-1.cs) changed 16 lines. Seven other submissions changed how the visit and equipment readers receive keys despite identical starting readers. The combined submission in trial 2 contributed heavily to the difference.
- **Stage 14** produced the clearest direction. The inherited owner implementation cost 14,047 extra tokens across four comparisons. Of those, 9,879 came from uncached input and 4,168 from output. Inherited publication saved 9,011 tokens. All eight solutions ended with a joined publication read. Compare the [reviewed](results/gpt-Conventional-reviewed-14-2.cs#L131) and [inherited](results/gpt-Conventional-both-14-2.cs#L141) solutions. In both reviewed trials the author kept most of the owner code, replacing only 5 and 4 distinct lines under the [earlier measure](README.md#earlier-evidence), versus 67 each in the prior study. The corrected parameter order is a possible explanation. The studies were run separately and cannot isolate that correction.

Across all stages, the owner comparison increased uncached input by 11,480 tokens and output by 6,426 while reducing edited lines by 4.3%. Inherited publication was cheaper by 5,195 tokens when added to reviewed owners and more expensive by 5,893 when added to inherited owners. The near-zero aggregate publication effect conceals both patterns.

## Paired charges and interaction

Each row contains four independent sessions. Interaction is the cost of both minus each single-helper cost plus the reviewed cost. A positive value means the combination cost more than adding the two individual changes would predict.

| Stage | Trial | Reviewed | Owners | Publication | Both | Interaction |
|---|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 15,897 | 16,139 | 14,012 | 16,186 | +1,932 |
| 10 | 2 | 15,167 | 13,614 | 16,972 | 14,921 | −498 |
| 12 | 1 | 16,845 | 11,886 | 13,983 | 16,600 | +7,576 |
| 12 | 2 | 13,080 | 14,672 | 14,269 | 20,066 | +4,205 |
| 14 | 1 | 28,901 | 31,768 | 27,542 | 28,343 | −2,066 |
| 14 | 2 | 27,249 | 32,469 | 25,166 | 30,325 | −61 |

## Scoring and limitations

The [stage 12 combined submission](results/gpt-Conventional-both-12-2.cs#L108) selected distinct facilities from at most two JSON change images using an existence check. The primary observer did not recognize that SQL shape. The [diagnostic](pair_replay.py) accepts only this additional projection with one or two valid paired images. It passed 50 original and eight additional controls. The [unchanged submission](pair_replay.json) then passed 31 checks and readback. The primary grade remains unsupported.

Restricting to pairs with two primary passes changes the overall owner effect from +7.8% to +5.6%, publication from +0.3% to −2.1% and the combined comparison from +7.9% to +2.2%. All stage 14 pairs remain. Three stage 14 sessions lacked the explicit edited-build marker, so the [records](results/results.json) leave those splits null. All 24 usage totals were reconciled against the actual dispatch, receipt and scorer.

With two repeats and one model, the study cannot estimate a stable cost advantage for a helper style. The results support keeping reviewed and cumulative estimates separate. To test the remaining gap, compare the complete inherited starter against a version that changes only its forward reader, preserving the rest of its source and using the same task. That would address the interaction between the reader and the surrounding code.

## Reproduction

From the repository root run the following offline. The [analysis](effects.py) checks starter and submission hashes, recomputes the paired totals and reports the primary-pass sensitivity. See the [generator](README.md#reproduce-locally) for reconstructing the starting code. To repeat the diagnostic with private artifacts, use the staged driver environment and pass the study run directory and qualification matrix to pair_replay.py. Raw prompts and tool logs remain local.

```sh
PYTHONPATH=. python3.13 relations/sequence/materialized-view/twelve/evolution/pilot/public/structure/infrastructure/effects.py
```
