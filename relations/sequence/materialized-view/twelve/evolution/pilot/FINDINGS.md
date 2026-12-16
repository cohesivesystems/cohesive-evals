# Maintaining Load Search across seven changes

**Both models passed the final Cohesive change from a reviewed starter. Neither finished with a working Cohesive application when extending its own previous submissions.** The first break in both Cohesive chains was facility aliases at stage 10. At stage 11 all four Cohesive attempts hit runtime errors while adding equipment assignments.

The original scorer also rejected valid conventional SQL shapes. Treat the cross-arm comparison as exploratory because the diagnostic rules were informed by submitted answers. The follow-up below checks those rules on fresh commands.

## What ran

The [schedule](manifest.json) paired GPT `gpt-6.2-sol` and Claude `claude-sonnet-5-5` across the [seven changes](../requirements.md). Each arm and model shared one stage 8 start. Independent sessions then started from the preceding qualified reference. Cumulative sessions received the prior submission byte for byte, even after a failed grade. All 52 scheduled sessions produced source. The first Claude conventional launch failed before logging usage or tool activity. The same stage 8 slot was restarted. This was an infrastructure failure outside the 52 scored sessions.

Each turn had 45 minutes or 60,000 uncached input plus output tokens, whichever came first. Fifty completed normally. GPT's independent Cohesive runs crossed the limit at 60,295 tokens for stage 10 and 60,974 for stage 11. The former passed. The latter failed at runtime. Both overages are included. Total recorded usage was 1,186,053 charged tokens.

## Scoring and observer limitations

All 14 clean references passed in the disconnected grader, including fresh-process readback. Each row below counts the same 26 submissions per arm. Results are preserved separately in [the archive](results/results.json).

| Scoring pass | Arm | Passed | Named failure | Runtime error | Unsupported observation |
|---|---|---:|---:|---:|---:|
| Original | Conventional | 7 | 4 | 0 | 15 |
| Original | Cohesive | 14 | 1 | 11 | 0 |
| With diagnostic observers | Conventional | 19 | 7 | 0 | 0 |
| With diagnostic observers | Cohesive | 14 | 1 | 11 | 0 |

The original alias check assumed two parallel arrays. [GPT's stage 10 implementation](results/gpt-Conventional-independent-10.cs) used a JSON record set containing the exact pairs. Other conventional solutions used a standalone assignment query ending in a literal limit or a bounded reverse scan with an array parameter. The observer missed these forms. We replayed all 40 stage 10–14 submissions with [additional observation rules](diagnostic.py) and the six remaining unsupported submissions with a second observer for array cursors and explicit C collation. No solution or expected document changed. Eleven unsupported results became passes, four became named failures, and the JSON pair failure became a pass. The diagnostic rules were informed by submissions, so the replay is a sensitivity analysis. The original scores remain available.

## Correctness and cost

The table uses diagnostic outcomes. Each row includes its stage 8 start and all later attempts, including failures. Count the shared starts once when pooling rows. LOC counts physical code lines in the submitted stage 14 application using cloc 2.08. Failed applications are included in the size columns.

| Model | Starter | Conventional passes | Cohesive passes | Conventional tokens | Cohesive tokens | Conventional LOC | Cohesive LOC |
|---|---|---:|---:|---:|---:|---:|---:|
| GPT | Reviewed | 7/7 | 6/7 | 158,122 | 187,381 | 365 | 155 |
| GPT | Prior submission | 7/7 | 2/7 | 95,852 | 169,667 | 433 | 208 |
| Claude | Reviewed | 6/7 | 6/7 | 186,888 | 124,532 | 398 | 154 |
| Claude | Prior submission | 1/7 | 2/7 | 128,623 | 178,795 | 512 | 197 |

Across the seven GPT pairs where both passed in the diagnostic comparison, conventional used 139,312 charged tokens and Cohesive used 140,840. Across five such Claude pairs the totals were 122,442 and 89,523. Before diagnostic replay only three pairs per model passed on both arms. Those totals were 39,953 versus 35,186 for GPT and 51,093 versus 36,107 for Claude. These subsets depend on which tasks passed.

Across all attempts, Cohesive used 103,031 output tokens versus 138,673 conventional. Uncached input ran the other way, 542,111 versus 402,238. The smaller Cohesive submissions did not translate to lower overall charged tokens. The comparison includes different numbers of successful tasks and cannot establish a cost per correct solution.

## Where the chains broke

- **GPT conventional** passed all seven cumulative stages on replay. **Claude conventional** [joined managers directly](results/claude-Conventional-cumulative-9.cs) without rejecting a page of 101 distinct customers and managers. EV-09-2 remained the first named failure through stage 14. The scorer stopped there, leaving later behavior unknown.
- **GPT Cohesive** [underestimated the dependency budget](results/gpt-Cohesive-cumulative-10.cs) on the 100-customer boundary. At stage 11 both GPT attempts fetched a union of primary and assigned equipment, then bound all those units to a traversal requesting only primary equipment. The SDK rejected rows outside that traversal's keys. The [same binding](results/gpt-Cohesive-cumulative-14.cs) and error persisted through stage 14.
- **Claude Cohesive** [returned its unchanged starter](results/claude-Cohesive-cumulative-10.cs) after 59,334 charged tokens and missed EV-10-1. The [next submission](results/claude-Cohesive-cumulative-11.cs) supplied an assignment row without an unambiguous default identity. That error persisted through stage 14. The [independent stage 11 attempt](results/claude-Cohesive-independent-11.cs) registered equipment providers after deriving the plan. The adapter rejected the incomplete bindings.

Failures repeated along a chain are correlated. Later runtime errors can mask earlier bugs. The independent passes at stages 12–14 used reviewed starters and do not demonstrate repairs to cumulative submissions. There was one attempt per cell and no grader feedback.

## Follow-up on the scorer and stage 11

All 18 [observer controls](ObserverControls.cs.txt) passed. These include reordered and crossed
JSON pairs, assignment overflow limits, two array reverse cursors, explicit C collation
and missing or incorrect bounds. The same observer passed all 14 clean references
and reproduced all 52 diagnostic outcomes, including failure positions and readbacks.
That leaves 19 conventional and 14 Cohesive passes, each out of 26. This checks the
observed SQL forms. A fresh cohort is still needed for a prospective comparison.

[SDK 1c0e8354](https://github.com/cohesivesystems/cohesive/pull/979) passed the stage 11
reference. All four unchanged submissions still failed. The [isolated replay](recheck.json)
then tested these application edits on disposable copies.

| Stage 11 source | What the new SDK revealed | Repair and outcome |
|---|---|---|
| GPT, both starters | Equipment rows from a shared read exceeded the primary traversal's keys | Use `page.BindLookup` for the equipment and type dictionaries. Both passed. |
| Claude, reviewed starter | Late registrations now work. Open identified two missing traversal outputs. | Supply a primary path through the shared equipment and type sources and project its label. Passed. |
| Claude, prior submission | Open named the missing identity on ExtraUnitRow. | Naming the assignment identity Id exposed a separate dependency overflow. Raising the 1,200 limit to the reference allowance of `32 * Math.Max(size, 100)` then passed. |

Each passing copy cleared all 28 checks and fresh-process readback. These manual
repairs demonstrate feasibility. They do not change the pilot grades or measure
whether a model can discover the APIs.

## Fresh stage 11 pilot

**All four new submissions passed 28 checks and fresh-process readback.**
In the original independent stage 11 sessions both Cohesive answers failed at
runtime. Both conventional answers passed on diagnostic replay. The original
grades above remain unchanged.

Each model started from the same reviewed stage 10 reference within its arm.
The [frozen manifest](stage11/manifest.json) retains the original prompts,
contracts, schema, models and limits. The conventional feed was unchanged.
The Cohesive feed replaced the two assemblies tested above and the adapter XML
documentation. The participant guide included the new shared lookup example.
The same qualified observer was fixed before dispatch and used on both clean
references and all four sealed answers. No repairs or grader feedback were used.

| Model and submission | Charged tokens | Uncached input | Output | Commands | Seconds | Final code lines |
|---|---:|---:|---:|---:|---:|---:|
| [GPT conventional](stage11/gpt-Conventional-independent-11.cs) | 29,358 | 21,220 | 8,138 | 7 | 176 | 322 |
| [GPT Cohesive](stage11/gpt-Cohesive-independent-11.cs) | 47,008 | 38,249 | 8,759 | 19 | 227 | 133 |
| [Claude conventional](stage11/claude-Conventional-independent-11.cs) | 35,425 | 21,935 | 13,490 | 8 | 100 | 339 |
| [Claude Cohesive](stage11/claude-Cohesive-independent-11.cs) | 30,851 | 25,836 | 5,015 | 9 | 48 | 120 |

GPT switched from the starter's derived plan to manual page composition. It
collected both sets of equipment keys and used the new `BindLookup` method to
scope the primary traversal. Claude kept the derived plan and expressed two
paths to the same equipment and type sources.

The [records](stage11/results.json) show opposite token effects. GPT used
17,650 more charged tokens on Cohesive, including 17,029 more uncached input.
Claude used 4,574 fewer, with 8,475 fewer output tokens. Final line counts
include starters of 100 Cohesive and 308 conventional lines. All four sessions
completed within budget. One attempt per cell with a joint SDK and guide change
cannot establish a reliable win rate or isolate the guide's contribution.
These reviewed starters also bypass the cumulative failures at stage 10.

## Cumulative follow-up across stages 10–14

**All four chains reached a working stage 14 in the diagnostic replay.** The
fixed grader passed nine of 20 submissions. Three assumptions in the grader
explain the discrepancy. The fixed scores alone would overstate the difference
between arms.

Each model started with the reviewed stage 9 reference for its arm. Each later
session inherited its own previous Search.cs byte for byte, even after an
unsuccessful grade. We checked 16 handoffs against the sealed source digests.
Sessions received fresh context and no grader feedback. The [manifest](cumulative/manifest.json)
uses the same SDK, guide, models, budgets and observer as the stage 11 rerun.
The ten clean references and 18 observer controls passed before dispatch.
The starter in each later packet was replaced before dispatch. The actual
starting and submitted hashes are in the [20 records](cumulative/results.json).

| Chain and final source | Fixed passes | Other fixed results | Diagnostic passes | Charged tokens | Commands | Code lines, start → end |
|---|---:|---|---:|---:|---:|---:|
| [GPT conventional](cumulative/gpt-Conventional-cumulative-14.cs) | 0/5 | 5 EV-10-1 | 5/5 | 67,527 | 19 | 247 → 393 |
| [GPT Cohesive](cumulative/gpt-Cohesive-cumulative-14.cs) | 5/5 | None | 5/5 | 142,852 | 66 | 76 → 200 |
| [Claude conventional](cumulative/claude-Conventional-cumulative-14.cs) | 0/5 | 5 unsupported | 5/5 | 133,861 | 28 | 247 → 346 |
| [Claude Cohesive](cumulative/claude-Cohesive-cumulative-14.cs) | 4/5 | 1 EV-14-1 | 5/5 | 97,592 | 33 | 76 → 177 |

### Why the results changed

- GPT conventional put the zipped key pairs first and joined facility_aliases.
  The fixed observer counted only queries with facility_aliases in FROM.
- Claude conventional paged reverse lookups with a zero-based index into pairs
  of array elements. The fixed observer could not classify that cursor.
- Both Claude route implementations prefixed the host's view name in storage.
  The fixed persistence check required the literal name `routes`. The public
  calls still used `routes`. Recognizing Claude's SQL alone exposed this same
  EV-14-1 mismatch in the conventional arm.

The [diagnostic replay](cumulative_replay.py) applied the same changes to all
20 answers. It recognized both join orders, the extra bounded reverse query
and the physical names `route_routes` and `route:routes` in the observation view.
It left the applications, public calls, fixtures, exact pair expectations,
limits and expected documents unchanged. All 20 passed their cumulative checks
and fresh-process readback, including 38 checks per final answer. These rules
were informed by the answers. Preserve both outcomes and settle the physical
naming requirement before another prospective run.

### Authoring effort

GPT chose manual composition and BindLookup. Cohesive used 75,325 more charged
tokens than conventional C#, of which 67,262 were additional uncached input.
Stages 10 and 11 account for 60,186 of the difference. The stage 10 Cohesive
turn stopped at 60,432 charged tokens on the update that crossed the 60,000
budget. Its sealed answer passed and was retained. All other turns completed.

Claude used Derive and spent 36,269 fewer charged tokens on Cohesive. Its net
code growth was similar across arms, 101 Cohesive lines and 99 conventional.
Shorter final programs partly reflect different starters. Model and approach
varied together, so this single chain per cell cannot establish that Derive
caused the savings. This run also bypassed stages 8–9 and changed the SDK and
guide together. It does not isolate why the earlier chains broke.
