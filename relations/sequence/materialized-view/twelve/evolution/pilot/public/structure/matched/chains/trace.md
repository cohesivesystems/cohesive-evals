# Where the stage 10 and 11 tokens went

The conventional implementation became cheaper to extend. Across these two stages, switching from reviewed to cumulative starters lowered conventional usage by **63,513** tokens and Cohesive usage by **2,865**. The relative gap moved from a 9,917-token Cohesive saving to a 50,731-token premium. The SDK investigation explains where GPT spent tokens in the cumulative sessions. There is little evidence that inheriting its own relation declarations made GPT spend more overall.

## When the difference appeared

Each row totals four fresh GPT sessions. The boundary is the usage update for the response issuing the first successful edited build. Reading its output falls after the boundary. The later window includes follow-up edits and the final response as well as verification.

| Starter | Stage | Arm | Through build | Later | Total | Lines added + removed |
|---|---:|---|---:|---:|---:|---:|
| Reviewed | 10 | C# | 47,691 | 17,435 | 65,126 | 642 |
| Reviewed | 10 | Cohesive | 47,118 | 17,863 | 64,981 | 46 |
| Cumulative | 10 | C# | 29,594 | 13,413 | 43,007 | 267 |
| Cumulative | 10 | Cohesive | 46,744 | 25,351 | 72,095 | 80 |
| Reviewed | 11 | C# | 57,456 | 26,959 | 84,415 | 764 |
| Reviewed | 11 | Cohesive | 47,324 | 27,319 | 74,643 | 38 |
| Cumulative | 11 | C# | 38,424 | 4,597 | 43,021 | 157 |
| Cumulative | 11 | Cohesive | 36,218 | 28,446 | 64,664 | 29 |

**Stage 10, customer-specific facility names.** Of the 29,088 extra tokens, 17,150 accrued through build and 11,938 later. All four cumulative authors read the guide and searched SDK documentation before editing. The guide already shows a composite key. Searches went beyond syntax to optional relationships, fallback expressions, child correlation and reverse lookups. Requests following pre-edit SDK searches used 13,822 uncached input tokens, close to 12,636 with reviewed starters. All four joined the resolved customer and facility and correlated the result to the stop. Three made a second application edit, limited to whitespace and a comment. Later checks included missing rows, change routing and opening the provider. One temporary harness had to restore the operator connection's Enlist setting.

**Stage 11, equipment shared across paths.** Cohesive saved 2,206 tokens through build and spent 23,849 more afterward. Three cumulative authors edited immediately after reading the packet. All four added an assignment collection and traversed equipment and type. Trials 2 and 3 investigated shared source reads, key unions, limits and reverse routing. They spent 11,195 and 11,326 tokens after build, versus 2,595 and 3,330 in trials 1 and 4. The two expensive runs account for 79% of Cohesive's later usage. No cumulative author edited the application again at this stage. A preview can demonstrate projection, affected roots and sample limits. It cannot establish the physical SQL query count.

## What the inherited code changed

Cumulative Cohesive starters were 73 lines at stage 10 and 74–75 at stage 11, versus 74 and 79 reviewed. All eight cumulative authors read Search.cs with the packet. None issued a separate later source read. Uncached input after initial packet reads was 36,972 tokens combined versus 37,347 reviewed. Those reads also contain contracts, schema, guide and sometimes environment listings. The logs cannot isolate comprehension of any individual declaration.

Conventional starters were similarly sized across cohorts, yet edits fell from 1,406 to 424 lines. GPT's cumulative code already had an explicit Search constructor, separate keyed lookups and a local path for extending the reader. For example, compare the [stage 10 inheritance](results/gpt-Conventional-cumulative-10-1.cs) with the [equipment change](results/gpt-Conventional-cumulative-11-1.cs). All eight reviewed conventional sessions encountered CS9113 for the unused operators parameter and replaced the primary constructor. None of the eight cumulative sessions encountered it. Reviewed edits also reached publication and reader helpers. The warning is a concrete difference to eliminate in a future control. It cannot explain all the savings on its own from this evidence.

## Activity associated with Cohesive usage

| Starter | Stage | SDK search | Offline harness | Combined search and harness |
|---|---:|---:|---:|---:|
| Reviewed | 10 | 17,765 | 11,337 | 0 |
| Cumulative | 10 | 19,759 | 16,938 | 0 |
| Reviewed | 11 | 21,900 | 14,754 | 0 |
| Cumulative | 11 | 11,939 | 10,187 | 9,432 |

All eight cumulative Cohesive sessions ran offline checks. None of their conventional counterparts ran dotnet run. These windows total 68,255 tokens for cumulative Cohesive. They overlap the time windows above and cannot be interpreted as achievable savings. Conventional authors spent more in editing and building. The comparison includes different amounts of verification.

[Event accounting](trace_cost.py) assigns output to the actions issued between usage updates and uncached input to the preceding group whose results could enter that request. XML reads and assembly searches count as SDK search. Temporary Program.cs work and dotnet run count as harness activity. Groups containing both remain separate. Other actions, framing, cache state and surrounding explanation can contribute to a group's charge. Only the first file-change event marks editing for the pre-edit search metric. [Counts](trace_cost.json) reconcile all 32 sessions to their [reviewed](../broad/results/results.json) and [cumulative](results/results.json) archives. The four chains per arm recur across stages.

To regenerate with the private logs, use the pilot environment with the matched and broad directories on PYTHONPATH and run this from the matched directory.

```sh
python3.13 chains/trace_cost.py . "$REVIEWED_LIVE" "$CUMULATIVE_LIVE" /tmp/trace_cost.json
cmp chains/trace_cost.json /tmp/trace_cost.json
```

## Next test

Hold the cumulative stage 9 and 10 starters fixed. Vary two things independently, a concise SDK explanation of resolved optional keys and shared-source limits, and a ready-to-run offline harness that accepts author-supplied examples. Keep the guide's existing example and score preview coverage alongside tokens so skipping verification cannot masquerade as an improvement. Keep the conventional arm fixed and report through-build and later usage separately.
