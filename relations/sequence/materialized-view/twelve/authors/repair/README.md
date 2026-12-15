# Diagnosing and repairing lost ownership updates

[Issue #239](https://github.com/cohesivesystems/cohesive-evals/issues/239) follows the [reader experiment](../readers/README.md). The [task](task.md) combines a production incident, a repair and an executable regression case. The [records](results.json) include structured answers, mutations, costs and independent grader outcomes. Paths under each trial lead to the submitted implementations.

## Findings

All 36 sessions completed within budget. All 36 repairs passed the 16 independent checks, and all 36 regression tests passed on clean and repaired code and detected the defect on broken code. Each test failed at its own assertion. No setup or compilation failure counted as detection.

Every reader located the exact faulty line, identified the discarded before image, gave the correct refresh set, and predicted both stale sets and both published states. 34/36 followed the requested two-snapshot format. Claude included the correct initial state as an extra first entry on grouped v4 trial 1 and conventional C# trial 2. Both were counted as semantic successes and strict format misses. The explanations describe how supplying only the destination leaves the old document unchanged.

The median implementation LOC was unchanged after repair in every cell. 34/36 diffs replaced one line. One GPT Effect session (trial 2) had an optional local check rejected by its controller because the shell command included a cleanup operation. The session completed, the usage was retained and all isolated grades passed.

The shortest implementations again had the lowest median charges for Claude and the highest for GPT. Both SDK arms needed a one-line correction at the point that passes images to the view. All six GPT SDK sessions issued shell commands mentioning `.xml`; none of the twelve other GPT sessions did. This exploratory measure captures documentation lookup attempts. It cannot isolate their token cost or establish why the models behaved differently. Claude's command text is redacted.

Medians cover three attempts per model per arm on the same three matched inputs as [the reader experiment](../readers/README.md). The charge includes writing an explanation and test. Both models received the same broken files and used the same test format.

| Arm | Input LOC | GPT tokens | Claude tokens |
|---|---:|---:|---:|
| Conventional C# | 264 | 18,750 | 10,464 |
| Cohesive v3 | 71 | 23,953 | 7,601 |
| Cohesive grouped v4 | 80 | 33,032 | 6,183 |
| Conventional TypeScript | 209 | 16,998 | 8,147 |
| Effect | 224 | 18,292 | 8,391 |
| Alchemy Domain | 245 | 20,741 | 10,173 |

Thirty-one repairs restored the original byte for byte. Five differed. For example, [GPT's second Alchemy repair](2/gpt-alchemy.ts) also changed direct-owner batching to yield one ID at a time. The grade checks read bounds and correctness but does not measure whether this changes latency. The 36 regression cases used 12 distinct sequences, with 17 three-step and 19 four-step cases.

The task gives readers an explicit incident, a constrained test vocabulary and a defect localized to one expression. With three trials per arm and a shared defect, the data have limited power to distinguish general debugging ability. A useful next comparison would present several plausible faults, including a clean control, without naming the fault category in the prompt.

## Incident and controls

We reused the reader study's 18 original files, paired by source across GPT and Claude. Starting from each qualified implementation, the [mutation](../repair_grade.py) keeps the current image on updates and drops the previous image at the point where the application determines owners or forwards changes to the SDK. Inserts still have their new image and deletions their old one. The change is one physical line in each file. It can affect different code paths in different architectures. We calibrated equivalent behavior on the incident.

A starts with shipments 1 and 2. Shipment 2 moves to B and then to C. A fresh backfill is correct in every implementation. After each delivery the broken implementation reads the new owner and leaves the prior owner stale.

| Delivery | Correct A, B, C | Observed A, B, C | Stale loads |
|---|---|---|---|
| A to B | 1, 2, ∅ | 12, 2, ∅ | A |
| B to C | 1, ∅, 2 | 12, 2, 2 | A and B |

Here 12 represents two shipment IDs. All 18 broken sources reproduced both rows on PostgreSQL and MongoDB before dispatch. All 18 unmodified sources passed the same probe. A variable name collision in the initial test harness caused three setup failures. The corrected harness was used for every calibration and trial.

## Measurement

- **Assignment.** Three different frozen sources per arm. Both models received identical files in each pair. The [reader schedule](../reader.py) uses seed 238 and six blocks of six fresh sessions. Each writer provided nine inputs. The offline build environment and replay libraries match the reader study, including the patched Relations assembly for both Cohesive adapters. The original files, defect labels, tests and grades were unavailable to the models.
- **Diagnosis.** Readers predict the two published snapshots, list stale owners, locate the faulty line, explain the cause, name the missing image and identify the correct first refresh set. The [scorer](scoring.py) keeps exact and semantic snapshot scores separate. The semantic score also accepts an extra correct initial snapshot preceding both correct predictions. This accommodation was added after observing that format. Explanations are retained for review. The answer and repair were collected together, so the protocol cannot prove a model answered before editing.
- **Repair.** An independent grader runs the original 11 checks, the [three holdouts](../Holdout.cs.txt) and [two new checks](Recovery.cs.txt). The latter inject a failure during an event move, check rollback and retry, redeliver the event, move it back and move a dispatch note. The scorer observes reads, writes and published documents. All 18 unmodified sources passed all 16 checks. Two deliberately incomplete C# variants retained the defect on events or notes alone. Both passed the prior 14 checks, then failed at owner-rollback or owner-return respectively.
- **Regression.** The model supplies one to four transfers and expected ordered shipment IDs for A, B and C after each. The [test runner](Test.cs.txt) executes validated data against three separate builds and fresh databases, including when repaired and clean source bytes coincide. A valid sequence must use real transfers and differ from the incident. Credit requires clean and repaired passes and a failure at a participant assertion on the broken source. The first mismatch is recorded together with every observed state. A failure elsewhere in the grader earns no detection credit. The regression replay resets the fixture and runs the existing 14 checks. Its result is separate from the independent 16-check grade.
- **Cost.** The charge covers uncached input and output across investigation, repair and test writing, with the reader study's 60,000 token and 45-minute limits. [LOC](../LOC.md) covers the implementation only. The regression data and explanations live in answer.json. Changed lines sum additions and deletions against the faulty input.

## Reproduce

Follow the [reader environment setup](../readers/README.md#reproduce) for the pinned controller, Node runtime, SDK feeds and Linux server. Use absolute paths and a fresh scratch directory X. From relations/sequence/materialized-view run

```sh
mkdir "$X"
for trial in 1 2 3; do
  python3.13 twelve/authors/repair_grade.py "$X" "$R" "$CAL" --calibrate "$trial"
  python3.13 twelve/authors/repair_grade.py "$X" "$R" "$CAL" --baseline "$trial"
done
python3.13 twelve/authors/repair_grade.py "$X" "$R" "$CAL" --partial
python3.13 twelve/authors/repair_run.py "$X" "$R" "$CAL" "$BIN"
python3.13 twelve/authors/repair_grade.py "$X" "$R" "$CAL" --lane 0 1
python3.13 twelve/authors/repair_report.py "$X" "$R" "$CAL" "$X/results"
```

The launcher uses authenticated clients for 36 live sessions. To overlap grading with authoring, run the grader repeatedly with disjoint zero-based lane numbers and a common lane count. This campaign used four lanes. Keep assignments and frozen answers immutable, and use new scratch directories when changing fixtures. The collector requires all cases and verifies both SDK library manifests against the prior experiment. Exact reproduction requires the same binaries. Raw controller transcripts remain private.
