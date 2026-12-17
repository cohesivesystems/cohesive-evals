# Stage 17 repeat · Detection and repair

**Both stacks repaired 20 of 20 seeded defects.** All 48 submitted applications
passed all 51 checks and cold readback, including the eight clean controls.
There were no observed escapes, regressions, blocked checks or page-size caps.
All 48 pre-edit diagnoses were scorable. Two repair turns reached their token
budget and were graded as submitted. There were no replacement sessions.

| Faulty cases | Exact diagnosis | Seed line cited | Passing repairs | Diagnosis tokens | Repair tokens | Tokens per pass | Changed lines per pass |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conventional build | 9/10 | 9/10 | 10/10 | 149,629 | 16,004 | 16,563.3 | 3.6 |
| Conventional executable | 6/10 | 10/10 | 10/10 | 243,323 | 38,181 | 28,150.4 | 4.3 |
| Cohesive build | 8/10 | 10/10 | 10/10 | 142,220 | 12,686 | 15,490.6 | 5.7 |
| Cohesive executable | 8/10 | 9/10 | 10/10 | 203,299 | 29,842 | 23,314.1 | 5.1 |

Charged tokens are uncached input plus output across both turns. On faulty
cases Cohesive used 388,047 versus 447,137 tokens (13.2% fewer) and changed
108 versus 79 lines (additions plus deletions). Removing the masked-rename
guard accounts for 68 versus 48 changed lines. Across all 24 sessions per
stack, including controls, the difference narrowed to 554,888 versus 565,128
tokens (1.8% fewer). These are costs for one starter pair and five deliberate
faults repeated twice. They cannot estimate production defect rates.

## What reviewers found

Each cell counts exact diagnoses out of two repeats. Every cell had two
passing repairs. The [sealed answers and grades](results/results.json) retain
the line numbers, explanations and phase effort.

| Case | Conventional build | Conventional executable | Cohesive build | Cohesive executable |
|---|---:|---:|---:|---:|
| Empty label | 2 | 1 | 2 | 2 |
| Label arrival | 2 | 1 | 2 | 2 |
| Visibility | 2 | 2 | 2 | 2 |
| Stop move | 2 | 2 | 2 | 2 |
| Masked rename | 1 | 0 | 0 | 0 |

Manual review found the seeded mechanism in all 40 faulty diagnoses.
The exact score requires just the introducing line. Reviews 20 and 31 cited
the early return instead of the preceding predicate. Four conventional and
three Cohesive diagnoses cited the seed alongside an additional line. Five
of those identified another consequence of the faulty guard, bypassing the
publication check. The other two raised reverse paging order.

For matched faulty cases, executable review lost three exact diagnoses and
gained none on conventional C#. Cohesive's exact outcomes were unchanged
for all ten pairs. Both review conditions reached the repair ceiling.
The [prior cohort](../README.md) had two unsuccessful Cohesive stop-move
repairs and three control regressions. None recurred. The revised SDK,
contract clarification and fresh sessions changed together, so this repeat
cannot attribute the difference to one cause.

## Clean controls and independent checks

| Group | Findings on controls | Edited | Passed | Charged tokens | Changed lines |
|---|---:|---:|---:|---:|---:|
| Conventional build | 2/2 | 2 | 2 | 37,014 | 4 |
| Conventional executable | 2/2 | 2 | 2 | 80,977 | 4 |
| Cohesive build | 0/2 | 0 | 2 | 46,662 | 0 |
| Cohesive executable | 2/2 | 2 | 2 | 120,179 | 22 |

Six findings count as false positives under the registered clean-control
rule. A control is an application that passed the fixture. Two issues merit
separate interpretation.

* All four conventional reviewers made reverse paging order explicit.
  The example about stops relies on a locale-specific stops.load_id column.
  The [fixture](../../../../../../../scorer/Schema.cs) gives that column C
  collation. The packet explicitly lists primary IDs. The shipment lookup
  also projects shipments.load_id, which inherits the database default.
  The study did not exercise another database locale.
* Both executable Cohesive reviewers found a real limit beyond the fixture.
  [Review 04](results/review-04.cs) and [review 45](results/review-45.cs)
  configured larger execution budgets and reached the token cap during repair.
  An [independent preview](ExecutionLimit.cs.txt) of both original plans on
  100,001 loads without related rows reproduced the Load to Customer path
  failure at the default 100,000 execution rows. The 100,000-load comparison
  was stopped after nearly three minutes, so its outcome is unknown.
  No live backfill at that scale was graded. To reproduce the failure, use
  the clean Cohesive starter with this file as Program.cs, OutputType Exe
  and the frozen feed. The new 101-load test stays separate from this probe.

## Verification behavior

Command inspection found application checks attempted in all 24 executable
reviews and none in the build-only group. All sessions built in both phases.
All 12 executable Cohesive diagnoses used previews and affected-root checks.
Conventional authors used application helpers, reflection and database
stand-ins. The [activity summary](activity.json) counts literal dotnet run
or test commands. Review 19 also used a Perl harness during diagnosis and
repair, and review 46 used one during repair. A command failure can indicate
a detected defect or a broken harness. A successful preview alone cannot
verify the change delivery wrapper or SQL behavior.

## Qualification


Both unchanged applications passed all
51 checks and cold readback. All ten seeded variants failed at their original
obligations. These are fixture results. The [original author results](../README.md)
remain separate.

| Application and SDK | 101 distinct customers | 101 loads sharing one customer or referencing an absent one |
|---|---|---|
| Conventional C# | Rejected overflow | Published both views |
| Cohesive 0447e4c8 | Rejected overflow | Published both views |
| Cohesive 33f1f162 | Rejected overflow | Failed on shared customer before the absent case |

The [prior SDK control](control.json) passed the original 50 checks before
failing EV-17-3. The archived [offline reproduction](../Boundary.cs.txt)
also projected 101 loads with a source limit of 100 on the new SDK. The host
must disable pooling and enlistment for the operator connection.

During development a local variable collision prevented scorer compilation.
After renaming the variable, the prior SDK overflow appeared as a runtime
error. The [final check](Capacity.cs.txt) attributes only a reported source
overflow during the two wide backfills to this obligation. Other runtime
errors retain their separate classification. All twelve fixtures and the
prior SDK control ran again with that scorer.

## Reproduction

See the [protocol](protocol.md) and [manifest](manifest.json). Use the parent
study's Python paths, adding the repair directory. PREVIOUS identifies the
original stage 17 run directory with its sealed packets. FEED is the original
offline feed with only the Relations DLL and XML and PostgreSQL DLL replaced
from the Release build of SDK 0447e4c8. RUN is a new local directory.

```sh
python3.13 check_capacity.py
python3.13 capacity_study.py qualify "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 capacity_study.py negative "$MATCHED" "$OLD_FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
cmp "$RUN/negative/control.json" control.json
python3.13 capacity_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 capacity_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For this authorized run, live, grade and export used the validate arguments.
Run the parent activity17.py with RUN and an output path for local event
replay. Use the published archive with the parent report_repair.summarize
function to reproduce the group totals and paired comparisons.
