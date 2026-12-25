# Stage 12 with a revised offline guide

**Cohesive used 16.2% fewer charged tokens than conventional C# across four new GPT pairs.** All eight [submissions](results/results.json) passed 31 checks and fresh-process readback with the frozen scorer. The revised guide cohort used the same SDK binaries as the [prior comparison](../README.md).

| Trial | Conventional | Cohesive | Difference |
|---|---:|---:|---:|
| 1 | 14,612 | 12,109 | −2,503 |
| 2 | 11,374 | 11,515 | +141 |
| 3 | 12,164 | 7,247 | −4,917 |
| 4 | 11,463 | 10,695 | −768 |
| Total | 49,613 | 41,566 | −8,047 |

## What changed

The [SDK guide](https://github.com/cohesivesystems/cohesive/blob/258ea0c528e1db270c2a4e9c26c6621f28d44e78/src/Cohesive.Relations/rooted-view.md#filter-children-and-check-changes) adds a runnable cart example, lookup member names, the change result type and guidance on separating offline preview from PostgreSQL setup. The [eight dispatch comparisons](check_inputs.py) found only the SDK.md change in the four Cohesive sessions. Conventional packets were identical. The [schedule](manifest.json) repeats the earlier stage 12 order in a separate archive. Models, prompts, reviewed starters, budgets, container images and feeds are unchanged. SDK binaries remain at a11db86d.

| Four sessions | Conventional prior | Conventional new | Cohesive prior | Cohesive new |
|---|---:|---:|---:|---:|
| Charged tokens | 48,086 | 49,613 | 66,383 | 41,566 |
| Through first successful edited build | 43,506 | 42,234 | 52,541 | 32,793 |
| After build | 4,580 | 7,379 | 13,842 | 8,773 |
| Pre-build SDK XML commands | 0 | 0 | 7 | 0 |
| Sessions attempting offline checks | 0 | 0 | 4 | 4 |
| First attempt passed | — | — | 0/4 | 2/4 |
| Offline run commands | 0 | 0 | 13 | 7 |

Cohesive charges fell 37.4% compared with the original guide. Of the 24,817-token decline, 19,748 came through the first edited build. All eight Cohesive submissions across both cohorts produced **byte-identical code**. The new sessions still checked the relation offline. The [verification records](verification.json) show no repeat of the lookup property, array count or operator configuration errors. The two failed first attempts each registered the Stop sample table twice. One repair used an unavailable Python executable and repeated the same error. Both checks ultimately passed. A useful clarification for the next guide would be to combine rows in a single Add call per type.

The same [phase rules](../VERIFICATION.md) apply to both cohorts. The fourth new Cohesive session edited and built in one shell command. Its original file-change boundary remains blank and the separate event analysis recovers it. Total charged tokens always include all attempts. The earlier conventional unsupported grade remains unchanged.

## Limits and reproduction

Trial 3 accounts for 4,917 of the 8,047-token advantage. Its Cohesive session opened with only 264 uncached tokens. The first conventional session also had a small opening charge of 121. Subtracting the first reported uncached input from every session leaves 30,526 tokens for Cohesive versus 38,377 for conventional C# (20.5% lower). This adjustment does not account for all caching. The guide versions ran in separate cohorts with four trials each. The observed change is consistent with easier discovery, but cannot isolate the causal effect of the guide.

Run the comparison from the eval repository root. The second command checks the whole Load Search test set.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure
export PYTHONPATH=".:$study:$study/page-keys:$study/matched"
python3.13 "$study/matched/guide/report_guide.py"
python3.13 -m unittest discover -s tests -p 'test*load_search*.py'
```

With the private run directories and the staged pilot Python environment, run `check_inputs.py ORIGINAL_LIVE REVISED_LIVE LOCKED SDK` using the linked SDK documentation revision. Run `../verification.py REVISED_LIVE OUTPUT --study .` from this directory to regenerate the phase data. The archive excludes private prompts, transcripts, fixtures and tool logs.
