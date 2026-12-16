# Blind diagnosis across six Load Search implementations

[Issue #240](https://github.com/cohesivesystems/cohesive-evals/issues/240) follows the [single-defect experiment](../repair/README.md). Can readers distinguish actual faults from unconfirmed reports, repair multiple faults in one build and leave clean code alone? The [task](task.md) gives all participants the same four leads. The [evidence](results.json) links inputs and submissions to answers, executable observations, verdicts, usage and line counts.

## Findings

**Both readers left all 12 clean files unchanged. They fully repaired 23 of 24 faulty files.** Across 36 sessions they confirmed 47 of 48 real reports, raised no false alarms on the other 96 and predicted 143 of 144 observations correctly. All sessions finished within budget and all submissions built. The first grading pass accepted 34 submissions. The [observer correction](#reverse-lookup-classification) brought that to 35.

[Claude on Cohesive v3, trial 3](3/claude-parent.cs) removed the facility insert guard but assumed the library handled visit sequence. The [input](inputs/3/parent.cs#L57) maps Sequence without ordering by it. The replay returned A, a, b. [GPT on the same file](3/gpt-parent.cs) restored the ordering call. Three successful repairs cited the collection declaration two lines above the field used as the strict location for the omitted call. That left 20/24 faulty sessions with every exact line and 23/24 with every correct diagnosis.

Each entry with two counts lists GPT first and Claude second. Exact diagnosis, final behavior and incident regression pass counts coincided in every cell. Each model saw two defective files and one clean file per arm. Coverage counts isolated faults detected out of 12 per model per arm.

| Implementation | Median input LOC | Exact / 3 each | Isolated coverage / 12 each | GPT median tokens | Claude median tokens | Combined tokens |
|---|---:|---:|---:|---:|---:|---:|
| Conventional C# | 270 | 3 / 3 | 8 / 12 | 21,883 | 12,011 | 104,209 |
| Cohesive v3 | 75 | 3 / 2 | 8 / 9 | 45,715 | 7,939 | 173,499 |
| Cohesive grouped v4 | 80 | 3 / 3 | 9 / 10 | 46,606 | 24,744 | 184,626 |
| Conventional TypeScript | 209 | 3 / 3 | 8 / 12 | 20,938 | 10,719 | 88,683 |
| Effect | 232 | 3 / 3 | 8 / 12 | 19,406 | 11,394 | 95,047 |
| Alchemy Domain | 245 | 3 / 3 | 8 / 10 | 24,793 | 12,143 | 132,768 |

GPT (gpt-6.2-sol) used 548,558 charged tokens and Claude (claude-sonnet-5-5) used 230,274. The combined 778,832 includes 695,264 uncached input and 83,568 output tokens. Cached input totaled 3,864,745 separately. The shortest implementations had the two highest GPT medians. All six GPT Cohesive sessions ran commands mentioning XML, as did one conventional C# session. This is evidence of exploration, without a causal estimate of its cost. Application LOC excludes library code. These small samples with different defect pairs cannot establish a stack ranking.

Claude's assertions caught 65/72 isolated faults and GPT's caught 49/72. The task required coverage of confirmed problems, so probing additional reports was optional. The large difference in additional coverage suggests testing for future regressions separately from fixing today's problem.

## Assignment

We reused the [reader study's 18 original files](../readers/README.md) and launch order. GPT and Claude independently received the same three inputs per arm in fresh, disconnected workspaces. One was byte-identical to a passing original. The other two each carried a different pair of faults. Readers saw no fault count, clean counterpart, prior session, assignment label, source history or grader feedback. They could inspect source and build offline. The experiment was blind to the participants. The evaluator knew the assignment.

| Arm | Trial 1 | Trial 2 | Trial 3 |
|---|---|---|---|
| Conventional C# | Move + rollback | Order + arrival | Clean |
| Cohesive v3 | Move + rollback | Clean | Order + arrival |
| Cohesive grouped v4 | Clean | Arrival + move | Order + rollback |
| Conventional TypeScript | Order + move | Arrival + rollback | Clean |
| Effect | Order + move | Clean | Arrival + rollback |
| Alchemy Domain | Clean | Order + rollback | Arrival + move |

[Seed 240](design.py) balances the clean slot across arms. Each family occurs once per arm for each model, and each of the six possible pairs occurs twice per model. The original assignment seed 238 still controls file selection and launch order. For each arm the two models share three sources, so six sessions represent only three distinct cases. The unconfirmed reports name the areas worth investigating. These leads narrow the search to triage of known symptoms.

## What the grader verifies

The [instrumented trace](Observe.cs.txt) records all four observations before checking them. This keeps an early mismatch from hiding a second fault. Both clean and assigned builds were run with real PostgreSQL and MongoDB before dispatch. All 18 clean baselines passed, the six clean inputs reproduced them, and all twelve faulty inputs produced exactly the two assigned symptoms.

| Report | Correct observation | Injected symptom |
|---|---|---|
| Order | A's visits are a, b, A | A, a, b. The SDK drops explicit sequence ordering. The other stacks sort by descending sequence. |
| Arrival | Stop a resolves to Pier when the facility appears | An insert guard leaves the name null |
| Move | A retains shipment 1 and Z gains 2 | The previous image is lost and A retains both shipments |
| Rollback | After B's rejected write, A retains both events, B has none and no write commits | Splitting a transfer into two transactions commits A's removal of event 1 |

The same symptom can require different code across architectures. For example, the move mutation can affect additional child types. We test these four observations for equivalence. After a successful trace the harness resets the fixture and completes the [16 independent checks](../repair/README.md#measurement), including recovery, replay, fan-out and row limits. Unrelated changes can fail those checks even if all four symptoms disappear.

Each participant submits a label set, four predicted values, fault line numbers, an explanation and declarative expected values. [Scoring](design.py) separates exact classification, missing or spurious reports, prediction accuracy, line accuracy, edits to clean files and behavioral success. A repair that satisfies the grader can still include unnecessary edits. We keep the explanations for review and score the structured fields mechanically. The answer and code are frozen together, so the grader cannot verify that participants wrote predictions first.

A regression suite must contain a correct nonempty set of assertions, fail on precisely the supplied build's real symptoms, and pass on the submitted build's observations. The grader evaluates expected values against captured database results. Each original was also executed with each fault in isolation, yielding 72 additional traces without model calls. The resulting detection count measures coverage of the four known faults on that source. Participants choose assertions for a fixed scenario. The grader supplies the inputs and executable test code.

### Reverse lookup classification

[Issue #241](https://github.com/cohesivesystems/cohesive-evals/issues/241) documents an initial false failure in [GPT's first conventional C# repair](1/gpt-csharp.cs). The implementation changed several reverse queries to use arrays. The original observer counted dependency keys passed to ANY as root document reads, failing the chain check. A [scoped observer change](Reverse.cs.txt) recognizes an array with a key predicate, matching cursor and ordering, and a parameterized page limit. It records that limit for the existing bound check. The frozen bounded query passed and a variant requesting one extra row failed at shared. We kept firstGrade and replayed all submissions with the same observer. The replay determines final behavior. Earlier published campaigns are unchanged.

## Reproduction

Use the [reader prerequisites](../readers/README.md#reproduce) with the same controller, Node runtime and SDK replay feeds. R, CAL, BIN and a new scratch path X must be absolute. The collector checks library hashes. Run from relations/sequence/materialized-view with Python 3.13 and cloc 2.08.

```sh
mkdir "$X"
for trial in 1 2 3; do
  python3.13 twelve/authors/blind_grade.py "$X" "$R" "$CAL" --calibrate "$trial"
  python3.13 twelve/authors/blind_grade.py "$X" "$R" "$CAL" --calibrate "$trial" --isolated
done
python3.13 twelve/authors/blind_run.py "$X" "$R" "$CAL" "$BIN"
python3.13 twelve/authors/blind_grade.py "$X" "$R" "$CAL" --lane 0 1
python3.13 twelve/authors/blind_replay.py "$X" "$R" "$CAL"
python3.13 twelve/authors/blind_replay.py "$X" "$R" "$CAL" --lane 0 1
python3.13 twelve/authors/blind_report.py "$X" "$R" "$CAL" "$X/results"
```

The launcher uses authenticated clients for 36 live attempts. Each session has 45 minutes or 60,000 uncached input plus output tokens, with the first reported overage retained. [LOC](../LOC.md) counts the implementation only. The independent graders can run on disjoint lanes as submissions arrive. This run used three lanes and ran isolated checks alongside authoring. Raw controller logs stay outside Git.

Running blind_replay.py without --lane verifies the two classifier controls using the archived C# submission. New live sessions may produce different repairs.
