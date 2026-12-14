# Reading and changing Load Search

[Issue #238](https://github.com/cohesivesystems/cohesive-evals/issues/238) tests whether a fresh reader can predict a frozen implementation's behavior, explain dependencies and make a small working change. The [trial records](results.json) link original and edited files and retain structured answers, independent scores, token counters, LOC and grades.

## Findings

All 36 readers finished within budget, correctly traced both paths and identified the reverse ownership mechanism. All 36 edits passed the fourteen checks. The prediction scenario passed on every original. GPT got all five predictions right in 18/18 sessions and Claude in 15/18. This task discriminated little between implementations.

Medians cover three matched files per arm. LOC counts the original implementation in the reader's workspace. Token columns include the whole session. Prediction columns count sessions with all five answers correct.

| Arm | Original LOC | GPT tokens | Claude tokens | GPT predictions | Claude predictions |
|---|---:|---:|---:|---:|---:|
| Conventional C# | 264 | 11,494 | 10,459 | 3/3 | 3/3 |
| Cohesive v3 | 71 | 26,221 | 6,181 | 3/3 | 3/3 |
| Cohesive grouped v4 | 80 | 36,128 | 5,826 | 3/3 | 1/3 |
| Conventional TypeScript | 209 | 15,789 | 8,550 | 3/3 | 3/3 |
| Effect | 224 | 22,691 | 9,111 | 3/3 | 2/3 |
| Alchemy Domain | 245 | 14,192 | 10,131 | 3/3 | 3/3 |

The two shortest implementations had the lowest median charges for Claude and the highest for GPT. All twelve Cohesive edits replaced a single line, as did all eighteen TypeScript edits. In 34/36 sessions the final diff added one line and removed one. Edit size alone explains little about the token spread.

An exploratory check counted GPT shell commands mentioning `.xml` after noticing documentation searches. Four of six GPT Cohesive readers issued such commands. Their charges ranged from 26,221 to 39,810, versus 12,301 and 19,921 in the other two. This is an association from a small sample. Readers chose whether to search, command text does not establish comprehension, and Claude's command text was unavailable for this comparison.

### Errors

- Claude reversed the first two tied stops on [grouped v4 trial 2](../repeated/2/claude-candidate.cs#L57-L60). The original produced a then b, even with b inserted first.
- On [grouped v4 trial 3](../repeated/3/gpt-candidate.cs) and [Effect trial 3](../repeated/3/gpt-effect.ts), Claude predicted only A after the type rename. C still references that type through a different equipment row. The affected set was A and C.
- Citation accuracy was 70/72. On [conventional C# trial 1](../repeated/1/claude-csharp.cs#L130-L162), Claude cited the SELECT lines at 133 and 160. The requested keys were on the following WHERE lines at 134 and 161. Both dependency paths were correct.

With three files per arm, a common scenario, and only one small edit, these results cannot establish a general readability ranking or attribute the two grouped misses to storage layout. A more discriminating follow-up would ask readers to repair an incorrect dependency route and predict its effect on recovery.

## Design

The [six-arm campaign](../repeated/README.md) produced two passing submissions per arm and trial index. We selected one at each index before reader dispatch. The seeded assignment alternates original authors within each arm, with nine GPT and nine Claude sources overall. Both models independently read the same 18 files in fresh sessions. That gives three matched sources per arm and 36 reader sessions. Six concurrent launch slots per block cover three paired arms. Each block finished before the next one began.

Readers received one source file with its offline build inputs. No prior transcript, catalog example, private grade or feedback was available. Each C# project included the contract. TypeScript documents its types in the source. The [task](task.md) differed only by filename. The two SDK arms retained the [prior replay](../repeated/README.md#extended-replay) libraries, the original v3 or grouped v4 adapter and the patched Relations assembly. Both readers in each pair saw identical inputs.

We scored four outcomes separately.

1. Five **predictions** cover tied stop ordering, a late facility, a shared rename, type fan-out after reassignment and movement between owners.
2. Three **dependency answers** identify both foreign-key paths and the reverse ownership mechanism. These structured answers can test factual understanding but cannot assess the quality of a free-form explanation.
3. Two **citations** require one-based original line numbers containing the respective final foreign keys. The [scorer](scoring.py) checks key tokens on those lines and excludes declarations. A line next to a correct predicate gets no credit. Line accuracy is sensitive to formatting.
4. The **edit** replaces a matched facility's display name with its ID, preserving null for missing targets. The evaluator checks the edited code against real PostgreSQL and MongoDB in a fresh disconnected grader. Only expected projected values change in the [14-check schedule](../reader_grade.py). All six edited references passed. All six unchanged references failed at collections. An extra C# control that copied the foreign key without checking target existence failed there too.

For a separate check of the answer key, we replayed the [prediction scenario](Scenario.cs.txt) on the 18 unedited sources. It inserts tied stops in reverse ID order, verifies the published documents and checks which roots are read and written after each event. The prediction replay uses the original eleven checks followed by this scenario. The edit grade retains the separate fourteen-check schedule.

Each trial's token charge includes reading, explanation, editing and any local checks in one session. We requested answers about the original before editing and collected both artifacts at the end. There is no timing boundary between the tasks. Costs include uncached input and output up to the first report crossing 60,000 or 45 minutes. Changed lines are Git additions plus deletions. [LOC](../LOC.md) excludes blank and comment-only lines in the implementation. It excludes answer.json, libraries and build inputs.

## Reproduce

Use the [author setup](../README.md#reproduce) through creation of the pinned controller, Linux Node runtime and modules under R. Use the [repeated campaign's calibration setup](../repeated/README.md#reproduce) for CAL/new-parent/lib and CAL/new-candidate/lib, with the Relations substitution. If using existing author build outputs, copy each corresponding read-only feed/lib and replace only Cohesive.Relations.dll from the pinned replay revision. Use cloc 2.08. Keep R, CAL, BIN and the new scratch path X absolute. From relations/sequence/materialized-view run

```sh
mkdir "$X"
python3.13 twelve/authors/reader_grade.py "$X" "$R" "$CAL" --calibrate
python3.13 twelve/authors/reader.py "$X" "$R" "$CAL" "$BIN"
python3.13 twelve/authors/reader_grade.py "$X" "$R" "$CAL"
for trial in 1 2 3; do
  python3.13 twelve/authors/reader_grade.py "$X" "$R" "$CAL" --replay "$trial"
done
python3.13 twelve/authors/reader_report.py "$X" "$R" "$CAL" "$X/results"
```

The reader launcher uses authenticated clients for 36 live sessions. The grader can run while authors are active and skips existing grades. Collection expects the complete assignment. Retain raw logs privately. A separately compiled SDK can have different assembly hashes, so use the recorded binaries for exact replay.
