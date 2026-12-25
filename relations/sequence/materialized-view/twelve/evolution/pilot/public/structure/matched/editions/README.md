# Stage 18 · Issued manifest editions

Two loads can reference different editions of one dispatch label. An issued
name survives edits to the live label. Correcting a historical row can change
both keys, requiring refresh of the old and new owners exactly once.
See the [requirement](requirement.md) and [matched design](protocol.md).

## Matched GPT results

**Every draft and final submission passed all 58 checks and cold readback.**
The strongest difference was how much application code a change touched.
Cohesive authors changed 7–8 lines in three regions per final submission.
Conventional authors changed 44–83 lines in 12–17 regions. The difference
was present in every matched pair before review as well.

| Stack and review | Draft passes | Final passes | Draft tokens | Review tokens | Total tokens | Draft changed lines | Final changed lines |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conventional build | 4/4 | 4/4 | 59,684 | 24,317 | 84,001 | 186 | 186 |
| Conventional executable | 4/4 | 4/4 | 49,362 | 32,507 | 81,869 | 189 | 249 |
| Cohesive build | 4/4 | 4/4 | 55,560 | 15,698 | 71,258 | 28 | 28 |
| Cohesive executable | 4/4 | 4/4 | 39,016 | 22,355 | 61,371 | 30 | 30 |

Across the eight sessions per stack, Cohesive used 132,629 charged tokens
versus 165,870 (20.0% fewer). Review alone used 38,053 versus 56,824
(33.0% fewer). Charged tokens include uncached input and output. Cohesive
used fewer total tokens in seven of eight pairs and fewer review tokens in
all eight. The draft turn came before review assignment was disclosed.
Differences in draft cost between review groups cannot be attributed to
the review instruction.

### Matched changes

Each cell gives total charged tokens and lines added plus deleted relative
to the starter. These are independent sessions within each pair.

| Starter | Review | Conventional C# | Cohesive |
|---|---|---:|---:|
| 1 | Build | 19,776 / 47 | 15,093 / 7 |
| 1 | Executable | 17,365 / 53 | 12,095 / 8 |
| 2 | Build | 21,392 / 46 | 22,718 / 7 |
| 2 | Executable | 23,755 / 49 | 21,188 / 8 |
| 3 | Build | 21,310 / 49 | 13,987 / 7 |
| 3 | Executable | 18,742 / 64 | 14,234 / 7 |
| 4 | Build | 21,523 / 44 | 19,460 / 7 |
| 4 | Executable | 22,007 / 83 | 13,854 / 7 |

Across drafts, the two stacks changed 58 lines for Cohesive versus 375 for
conventional C# (84.5% fewer). Across finals it was 58 versus 435 (86.7%
fewer). Net source growth per final was 5–6 versus 23–39 lines. The median
number of added, edited or removed member signatures was 2 versus 9.5.
A signature change can count as both removal and addition. All figures
cover Search.cs only. Shared contract, schema, SDK and temporary checks
are excluded. The [session records](results/results.json) include the
phase counters and per-application measurements.

### What changed during verification

All 16 sessions finished within budget. All submitted applications built.
There were no blocked outcomes, observed escapes, regressions or repairs
between graded checkpoints. All eight build-only authors left their drafts
unchanged. All eight executable authors ran successful offline checks.
Local command inspection showed different ways to reach the behavior.

* All four Cohesive authors previewed compiled relations and checked affected
  roots. Starters 3 and 4 required reflection to obtain the private route
  plan. No Cohesive author changed the submitted application during review.
* All four conventional authors used reflection to exercise application
  helpers and edited the application during executable review. For example,
  starter 4 extracted pair selection and visit projection between the
  [draft](results/Conventional-4-2-draft.cs) and
  [final](results/Conventional-4-2-final.cs). Starter 3 temporarily introduced
  a tuple field naming error while extracting a helper and fixed it before
  submission. Its sealed draft and final both passed.

Compare [Cohesive starter 1](results/Cohesive-1-1-final.cs) with
[conventional starter 1](results/Conventional-1-1-final.cs). Cohesive uses
the relationship declaration to drive lookup, display and invalidation.
Conventional code carries the key through the reader and implements the
reverse query separately. Only the hidden grader exercised live databases.

This exact-edition task fits an existing composite lookup. The smaller edit
surface is evidence about evolving these four starter pairs. With zero
observed draft failures, the experiment cannot show a reduction in escaped
defects or establish that either approach is easier for humans to understand.
A useful follow-up would replace the exact edition key with an effective
timestamp and require a retroactive correction to refresh only loads in
the affected interval.

## Qualification

Both [reference implementations](references.py) passed all 58 checks and
fresh-process readback. All eight unchanged starters passed the 51 inherited
checks and failed the first edition check. All four [partial solutions](faults.json)
failed at the intended checks. The [manifest](manifest.json) identifies the
16 local assignments. These controls measure the scorer and reference code.

| Check | Behavior |
|---|---|
| EV-18-1 | Two editions, repeated stops, empty overrides, unrelated history and independent Load Search |
| EV-18-2 | Multi-page correction and deletion of a masked live label |
| EV-18-3 | First archive arrival, hidden-stop exclusion and fallback after deletion |
| EV-18-4 | Old and new owners across a label move and a two-key correction |
| EV-18-5 | Reissue and removal of stale ownership |
| EV-18-6 | Stop transfer with retargeting, later corrections and rebuild |
| EV-18-7 | Clearing the edition, live fallback and subsequent archive deletion |

The first conventional reference passes editions into the visit reader,
batches exact pairs and pages the union of before and after owners. Its diff
adds 29 lines and removes 10 across 13 regions. Cohesive adds six and removes
one across three regions. It binds the table, declares the pair and gives
its name precedence. The SDK derives incremental maintenance. These counts
describe the two reference edits only.

```csharp
var issued = loads.Optional<LabelEdition>()
    .On(loads.Root, l => l.ManifestEdition, e => e.Edition)
    .On(stops, s => s.DispatchLabelId, e => e.LabelId)
    .For(stops, s => s.Id);
```

## Local reproduction

Use the stage 16 Python paths plus labels, repair, repair/capacity and editions.
FEED is the corrected stage 17 feed. PREVIOUS contains stage 16 packets.
Use a new RUN directory.

```sh
python3.13 check_editions.py
python3.13 editions.py references "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 editions.py controls "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 edition_faults.py "$FEED" "$MATRIX" "$RUN"
cmp "$RUN/faults.json" faults.json
python3.13 edition_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 edition_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For authorized sessions use the validate arguments with live, grade and
export in order. Build the existing quality profiler before export.
