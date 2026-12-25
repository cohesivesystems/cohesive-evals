# Relationship guidance and offline verification

**Use the relationship notes as the next authoring baseline.** They reduced total charged tokens by 27.2% against the fresh control. The runner alone cost 3.6% more. The combined condition saved 22.1%. Every submission passed, including a fresh-process readback. The runner has since been fixed and needs a separate comparison before drawing conclusions about that version.

| Condition | Stage 10 tokens | Stage 11 tokens | Total | vs control | Median per attempt | Median seconds | Passed |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original guide | 74,532 | 75,167 | 149,699 | — | 17,607 | 62.2 | 8/8 |
| Relationship notes | 59,053 | 49,887 | 108,940 | −27.2% | 12,873 | 48.7 | 8/8 |
| Runner | 81,198 | 73,908 | 155,106 | +3.6% | 19,303 | 70.0 | 8/8 |
| Both | 56,006 | 60,660 | 116,666 | −22.1% | 14,683 | 57.6 | 8/8 |

The [earlier conventional cohort](../chains/trace.md) used 86,028 tokens on these two stages. Notes alone are still 26.6% above that historical total. No new conventional sessions were run. The new Cohesive control itself cost 9.5% more than the earlier cumulative Cohesive total, so the fresh control is the relevant reference for the interventions.

## What changed

| Condition | Through edited build | After build | Commands | SDK searches | Lines added + removed | Median application LOC |
|---|---:|---:|---:|---:|---:|---:|
| Original guide | 93,387 | 56,312 | 64 | 19 | 113 | 78.5 |
| Relationship notes | 82,422 | 26,518 | 44 | 4 | 107 | 77 |
| Runner | 92,215 | 62,891 | 69 | 16 | 93 | 79 |
| Both | 76,505 | 40,161 | 56 | 5 | 98 | 78.5 |

* In the notes-only comparison, 29,794 of the 40,759 tokens saved came after the first edited build. Stage 11 SDK searches dropped from seven to zero. All 32 sessions mentioned both PreviewAsync and AffectedRoots in commands and had at least one successful offline command. This does not establish equal assertion coverage.
* All 16 authors offered the runner used it. Seven encountered driver compiler diagnostics during a runner command. Six also used a separate dotnet run command. Every submission passed the independent checks regardless of local difficulties.
* The [fitness pilot](../quality/PLAN.md) found the same median raw edit dispersion in every condition, four regions at stage 10 and three at stage 11. Across eight submissions per condition, the number of added, dropped or modified member signatures was 22, 20, 22 and 21 respectively. No direct human or fresh-agent comprehension tests were run.
* All 16 stage 10 submissions passed 25 checks each and all 16 stage 11 submissions passed 28 each. Across 848 check executions, 752 were inherited and 96 were new. No inherited check regressed or was missing. These are repeated checks on a small task set.

## Variation across starters

| Stage / trial | Original | Notes | Runner | Both |
|---|---:|---:|---:|---:|
| 10 / 1 | 25,030 | 12,500 | 17,097 | 15,396 |
| 10 / 2 | 17,020 | 21,792 | 20,577 | 14,396 |
| 10 / 3 | 14,288 | 11,515 | 21,442 | 13,991 |
| 10 / 4 | 18,194 | 13,246 | 22,082 | 12,223 |
| 11 / 1 | 18,399 | 11,747 | 18,029 | 15,789 |
| 11 / 2 | 16,778 | 14,166 | 15,151 | 17,801 |
| 11 / 3 | 15,094 | 10,692 | 15,603 | 14,970 |
| 11 / 4 | 24,896 | 13,282 | 25,125 | 12,100 |

Average each intervention's two within-starter differences, once with and once without the other intervention. The notes saved 4,950 tokens per attempt on average and reduced cost in 7/8 blocks. The runner added 821 on average and reduced cost in 3/8. The mean interaction (both − notes − runner + control) was +290 tokens, ranging from −10,953 to +10,829. Its direction split 4/4. The small sample does not support a stable interaction claim. Removing opening uncached input as a sensitivity check leaves the same directions, with notes saving 4,765 tokens and the runner adding 629 per attempt.

## Design and interpretation

We rotated [four conditions](manifest.json) over the same eight cumulative checkpoints. Each wave scheduled every condition once per stage. The notes explain resolved optional keys, pair correlation, fallback, shared-source limits and change routing. The runner condition adds the shell script and its usage instructions. Both combines the two. The control keeps the prior guide. Only these files differed within each block. Authors could use any available checking approach.

The four stage 10 trials share two distinct stage 9 sources, each used twice. Stage 11 uses four distinct original stage 10 sources. All conditions used the [original predecessor](../chains/results/results.json) for each trial, without feedback from this experiment. Repeated sources and related stages limit independence. This small balanced comparison is descriptive. Prompt-cache state, command grouping, concurrent machine load and model variability can affect individual totals.

Each GPT session had the same 60,000 charged token and 45-minute budgets, pinned model and offline dependencies. We preserved the [original SDK binaries](https://github.com/cohesivesystems/cohesive/commit/a11db86d17c73beb7da4b30c508e8a08abdb6379) and [guide and runner revision](https://github.com/cohesivesystems/cohesive/commit/922b305797b68cf780c34075b0233cb1f01972c4). The scorer was separate from the author environment. [Submissions and verified grades](results/results.json) retain primary outcomes. No model saw the hidden checks. Conventional C# is the historical comparator from the same chains. It was held fixed and has no new sessions.

[Activity counts](activity.json) use visible shell commands. A successful command means its last exit code was zero. Commands can contain several actions. Preview and affected-root identifiers are mentions in submitted commands, which do not prove a particular assertion ran. XML and assembly searches are markers of exploration. The first edited build boundary excludes the next request that reads build output. We retain the original grades, including failures, regardless of verification activity.

### Runner limitation discovered during the study

A library build can leave restored drivers out of its output. The original runner used that directory for references, so a plan check could pass and a subsequent provider check fail to compile. Authors sometimes supplied their own project or requested a copy-local build. [The SDK fix](https://github.com/cohesivesystems/cohesive/commit/2e4995cdbe977310453e2511e45d76a29e70e024) performs a no-restore build with copy-local dependencies. In a separate network-disabled test, the updated script opened PostgreSQL and MongoDB bindings and passed plan checks on eight archived solutions. A deliberately failed assertion exited unsuccessfully. The 32 sessions measure the original runner. The fix has no measured authoring effect yet.

## Reproduction

From the repository root, run the archive comparison and structural checks without model calls.

```sh
study=relations/sequence/materialized-view/twelve/evolution/pilot/public/structure/matched
export PYTHONPATH="$PWD"
python3.13 "$study/paths/compare_paths.py"
python3.13 -m unittest discover -s tests -p 'test*load_search*.py'
cd "$study/quality"
dotnet build
python3.13 check.py
python3.13 analyze.py
```

With the private pilot environment, `variants.materials` reconstructs all four packet overlays from the pinned SDK checkout and cumulative guide. `activity.py LIVE results/results.json OUTPUT` regenerates the command summary with the pilot and broad diagnostics on the module path. Raw logs stay local.
