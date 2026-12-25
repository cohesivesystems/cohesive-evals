# Stage 20 · Market-specific equipment names

How much application code does a second effective-dated relationship
require? The [new requirement](requirement.md) follows equipment assignments
in Load Search. The older relationship follows visible stops in Route Search.
Assignments use two partition keys and fall back to the live catalog.
Dispatch names use one partition key and fall back to the issued edition
before the live label. Both must refresh exactly the current owners in
the union of the old and new intervals.

All eight Cohesive authors made the same size edit. They registered one
table, declared one relationship and changed the fallback expression.
This is the declaration from the [first final application](results/Cohesive-1-1-final.cs).

```csharp
var assignedName = extra.Optional<EquipmentName>()
    .On(a => a.EquipmentId, n => n.EquipmentId)
    .On(a => a.Market, n => n.Market)
    .AsOf(a => a.AssignedAt, n => n.EffectiveFrom);
```

Each [conventional application](results/Conventional-1-1-final.cs) added its
own winner selection and reverse interval SQL. All eight finals contain
separate forward and reverse queries for each of the two histories. Authors
reused the existing paging and transaction infrastructure. On Cohesive,
the SDK supplied those queries for both relationships. No author migrated
existing bindings into reusable Include fragments. This study measures
the use of the temporal operator on a second relation, without testing
fragment extraction as a requirement.

## Results

Both stacks passed all 71 checks and new-process readback on all eight
drafts and eight finals each. The frozen observer handled every query.
No diagnostic replay was needed. No escaped defect or behavioral repair
was observed, so this task does not distinguish defect rates.

| Across eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Draft charged tokens | 156,909 | 139,038 |
| Review charged tokens | 75,595 | 59,968 |
| Total charged tokens | 232,504 | 199,006 |
| Median per session | 27,184 | 23,950.5 |
| Added plus deleted lines | 433 | 56 |
| Changed regions | 48 | 24 |
| Median added, edited or removed members | 2 | 2 |
| Median final application SLOC | 552 | 131 |
| Shell commands | 67 | 85 |

Cohesive used 14.4% fewer charged tokens across the [16 sessions](results/results.json),
including 11.4% fewer during drafting and 20.7% fewer during review. It
used fewer in all four executable pairs and two of four build-only pairs.
It also issued more shell commands. The production diff was smaller in
every pair, with 87.1% fewer changed lines in total. Median changed
member counts were equal, so the distinction is mainly how much code
changed within members and how many separate regions had to change.

All authors built successfully. Every exercise author completed at least
one successful offline run. All four Cohesive exercise authors used
PreviewAsync and AffectedRoots. Three conventional authors edited their
applications in review, extracting helpers in two cases and making reader
methods virtual in one. No Cohesive application changed during review.
One conventional offline assertion initially failed, then passed. Its
draft and final both passed the independent grader. No session hit a
budget stop or required replacement. A controller warning about system
skill installation appeared in the last group. Both turns and all usage
records reconciled for every session.

In [stage 19](../authoring/README.md), the corresponding token and
changed-line reductions were 12.8% and 87.0%. The small edits persisted
on a second relationship with a composite partition. This does not
establish increasing savings over time. The stages have different tasks
and only four starter pairs. Authors began fresh sessions with inherited
code. Both relations use the same interval semantics. The evaluation does
not measure learning within a session or generalization to other temporal
rules.

## Matched pairs

The [protocol](protocol.md) uses the first repeat of each of four
[stage 19](../authoring/README.md) starters per stack, including conventional
applications verified by the earlier diagnostic replay. Each starter was
given to two independent sessions. Authors submitted a complete draft
before receiving a build-only or executable review instruction. Stage 14
in the metadata selects the inherited host project. All authors received
the stage 20 task and the same SDK feed and guide as stage 19 in their arm.

| Starter | Review | C# tokens | Cohesive tokens | C# changed lines | Cohesive changed lines |
|---|---|---:|---:|---:|---:|
| 1 | build | 25,123 | 17,904 | 47 | 7 |
| 1 | exercise | 39,398 | 28,586 | 65 | 7 |
| 2 | build | 20,964 | 23,755 | 43 | 7 |
| 2 | exercise | 38,763 | 35,295 | 61 | 7 |
| 3 | build | 24,558 | 24,763 | 47 | 7 |
| 3 | exercise | 29,194 | 24,146 | 63 | 7 |
| 4 | build | 29,330 | 21,164 | 45 | 7 |
| 4 | exercise | 25,174 | 23,393 | 62 | 7 |

Charged effort is uncached input plus output. Changed lines are additions
plus deletions from the submitted Search.cs relative to its own starter.
Counts exclude the SDK, supplied contract, hidden driver and offline probes.
A signature change counts as a removed and an added member.

## Reproduction

Use the [stage 19 environment](../authoring/README.md#verification) with this
directory first on PYTHONPATH. Set PREVIOUS to the sealed native authoring
run, NATIVE_FEED to the same qualified feed and RUN to a fresh directory.
The offline checks use the archived applications and require no dispatch.

```sh
python3.13 check_equipment.py
set -- "$MATCHED" "$NATIVE_FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 equipment.py references "$@"
python3.13 equipment.py controls "$@"
python3.13 equipment_faults.py "$NATIVE_FEED" "$MATRIX" "$RUN"
cmp "$RUN/faults.json" faults.json
python3.13 equipment_study.py prepare "$@"
python3.13 equipment_study.py validate "$@"
```

For a separately authorized fresh run use live, grade and export with
the same six arguments. Build the existing quality profiler before export.
Local grading used the same evaluate function and paired order serially
to share database capacity. The [driver](equipment.py) extends the
[stage 19 observer](../../replay_time.py) before any authoring. For standalone
observer checks use the instrumented Probe.cs and the conventional project
and lock file, with [Observer.cs.txt](Observer.cs.txt) or the
[earlier suite](../../ObserverChecks.cs.txt) as the only other source file
named Program.cs. Both suites passed, covering 17 positive and negative
examples. The instrumented scorer rejects malformed zipped image arrays
and checks reverse page ordering and bounds.

The references [Cohesive](Cohesive.cs) and [conventional C#](Conventional.cs)
passed all 71 checks and cold reopen before dispatch. All eight unmodified
starters passed the inherited 65 checks and failed EV-20-1. The [seeded
defects](faults.json) cover live-first precedence, invalidation across
markets, after-only invalidation and a missed delete. The
[fixture](Equipment.cs.txt) independently enumerates owners and expected
values, including a failed last page, rollback, retry, equal-name corrections,
late delivery, a missing catalog row and a change to a masked fallback.
