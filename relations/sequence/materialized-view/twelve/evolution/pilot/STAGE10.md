# Why stage 10 cost GPT more

**GPT spent most of the extra tokens verifying a change that already compiled.** Stage 10 introduces a join on both customer and facility. A missing alias falls back to the facility name, while an empty alias must remain empty. Changing one pair should affect only loads that use it.

In the [unified registration cohort](names/FINDINGS.md), GPT used 103,128 charged tokens for the two Cohesive attempts and 42,984 for conventional C#. All four passed the reviewed stage 10 checks. The 60,144-token difference exceeds GPT’s 57,090-token gap across all 13 pairs. Together the other stages cost 3,054 fewer tokens with Cohesive, including two unsuccessful attempts.

## When the gap appeared

Charged tokens include uncached input and output. Each row covers a single GPT session. “Through build” ends at the first usage update after the first successful build following a file edit. This excludes baseline builds as stopping points. The next turn may pay to read the build output. The split locates the work in time and cannot assign an exact price to an individual command.

| Cohort | Starter | Implementation | Through build | After build | Later commands | Scratch markers | Reflection markers |
|---|---|---|---:|---:|---:|---:|---:|
| Unified | Reviewed | Conventional | 17,358 | 8,064 | 2 | 0 | 0 |
| Unified | Reviewed | Cohesive | 17,227 | 37,616 | 19 | 17 | 13 |
| Unified | Own | Conventional | 10,570 | 6,992 | 2 | 0 | 0 |
| Unified | Own | Cohesive | 12,646 | 35,639 | 19 | 16 | 12 |
| Inline | Reviewed | Conventional | 13,477 | 11,898 | 4 | 0 | 0 |
| Inline | Reviewed | Cohesive | 14,690 | 29,469 | 16 | 13 | 8 |
| Inline | Own | Conventional | 15,013 | 3,923 | 2 | 0 | 0 |
| Inline | Own | Cohesive | 26,093 | 36,285 | 20 | 19 | 12 |

- **Unified** had a gap of 1,945 through the build and 58,199 afterward (96.8% of the gap). Uncached input accounted for 58,717 of the 60,144 extra tokens across the entire stage.
- **[Inline](inline/FINDINGS.md)** had a gap of 12,293 through the build and 49,933 afterward (80.2%). The cumulative Cohesive attempt reached the token budget. Even with that truncation, the same pattern appeared with both starters.

## What GPT tried to establish

Both unified Cohesive sessions searched the packaged XML documentation, expressed the composite relationship and compiled the first application edit. The [reviewed starter submission](names/results/gpt-Cohesive-independent-10.cs) needed no later edits. The [cumulative submission](names/results/gpt-Cohesive-cumulative-10.cs) only lost two blank lines afterward.

Both sessions then built temporary programs to exercise the relation offline. They encountered the operator connection's enlistment requirement and investigated how the SDK admits raw rows, forms paired keys and projects the fallback name. Both used reflection to inspect internal readers or captured state. A direct projection over raw rows can miss preparation performed by the real reader. A missing match in that experiment leaves the author uncertain whether the join is wrong or the test bypassed preparation.

Of 38 later Cohesive commands, 33 referenced a temporary program or run and 25 contained reflection markers. These categories overlap. The four later conventional commands had neither marker. The packaged [SDK excerpt](https://github.com/cohesivesystems/cohesive/blob/32fae869298d3abaa00a52682760744895278397/src/adapters/Cohesive.Adapters.Postgres/README.md#bind-physical-sources-once) covers registration for composite keys. It lacks a worked composite join and an offline check for the compiled relation. The evidence points to a verification gap. Two starts per cohort cannot establish causality.

Claude spent 44,116 tokens and 17 commands on the two unified Cohesive attempts, both successful. Its conventional attempts used 51,929 tokens and nine commands, both unsuccessful. Claude's redacted events do not support the same command-content analysis.

## Next experiment

Use a small unrelated composite join to demonstrate a supported offline check. Exercise actual key acquisition, projection and affected-root selection with two pairs that share one component, a missing match and an empty value. First determine whether the existing public API can run that check without database setup or private reflection. If needed, expose a typed preview that uses the production plan. Compare this with a syntax-only example on matched starters. Track through-build and later costs separately and retain the same hidden checks.

## Reproduction

Use the [pilot environment](README.md) with the retained private session folders. Run `python3.13 evolution/pilot/stage10.py names "$baseRun/live"` from the twelve directory and repeat with `inline` and its own run directory. The [analysis](stage10.py) replays the usage meter and verifies source digests and totals against the archived results. It counts command text markers as proxies and emits only counts keyed by session. The [unified](names/sessions.csv) and [inline](inline/sessions.csv) session tables provide session totals. Raw event logs stay private.
