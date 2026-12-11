# Load Search change sequence

Compare idiomatic C# and Cohesive.Relations on successive Load Search changes. Each position has an identical agent task, matched starting behavior, one reference per condition, and a private scorer. The scorer runs the earlier obligations alongside the new ones. Keep the v0.1 `Make Equipment Optional` pilot and its reports reproducible under their original contract.

| Step | Task | Candidate boundary | Qualification defect |
| --- | --- | --- | --- |
| 1 | [Make Equipment optional](../cases/load-search-mapping/README.md) | In-process search and summary | Drop a load without equipment. |
| 2 | [Project optional EquipmentType](tasks/equipment-type.md) | In-process search and summary | Return null for every equipment type. |
| 3 | [Materialize ordered stops](tasks/stops.md) | In-process search and summary | Order stops by ID alone, ignoring sequence. |
| 4 | [Filter by customer region across two databases](tasks/customer-region.md) | Search backed by two database files | Keep only the first load per customer. |
| 5 | [Expose the region filter and pagination over HTTP](tasks/http-search.md) | Real HTTP requests | Page the unfiltered rows before applying the region filter. |
| 6 | [Persist dispatch note edits](tasks/dispatch-note.md) | Public write operation and independent storage read | Report success without writing the note. |
| Control | [Change the malformed page-size response](tasks/page-size-error.md) | Real HTTP requests on the step 5 reference checkpoint | Change the envelope for unrelated errors. |

## Application size

[Per-file counts](evidence/application-loc.json) compare the original sequence
(`b9270ac`), the forward-only SDK update (`8c8163f`) and the inverse traversal
update in [SDK PR #646](https://github.com/cohesivesystems/cohesive/pull/646).
The baseline is the prepared step 1 input. Later rows count each completed reference.
Savings are relative to the original Cohesive application.

| Checkpoint | Conventional | Original Cohesive | Forward only | Forward and inverse | Lines saved |
|---|---:|---:|---:|---:|---:|
| Baseline | 105 | 363 | 187 | 187 | 176 |
| Optional equipment | 106 | 385 | 205 | 205 | 180 |
| EquipmentType | 111 | 389 | 210 | 210 | 179 |
| Ordered stops | 128 | 422 | 422 | 220 | 202 |
| Customer region | 203 | 508 | 508 | 304 | 204 |
| HTTP pagination | 203 | 508 | 508 | 304 | 204 |
| Dispatch notes | 236 | 542 | 542 | 338 | 204 |

At baseline, binding customer and equipment collections removes the 160-line evidence
factory. The prepared mapping also replaces explicit compilation. The compiled plan
remains accessible to the independent treatment check. The new baseline passes both
equivalence tests, including all six public probe scenarios. The previous baseline
could reuse occurrence IDs for repeated references and raise REL3004. Indexed lookup
preserves separate occurrences for each owner.

Step 3 now binds stops by parent with `BindChildren`. The SDK assembles each
load's stop collection and the application sorts by sequence and ID. This adds
10 lines over step 2, down from 212 when the application rebuilt the evidence
adapter. The final reference uses 37.6% fewer lines than the original Cohesive
version and still has 102 more lines than conventional C#.

To reproduce, run the campaign replay below and prepare both step 1 inputs separately.
Run `cloc --by-file --skip-uniqueness --include-ext=cs --json src` with cloc 2.08 inside
each clean workspace before building. Count the code column only. This excludes tests,
tools (including the HTTP host), packages, generated build outputs, comments and blank lines.
These overlapping snapshots measure application size and do not estimate agent effort.

## Run design

1. **Independent checkpoints.** Both conditions start each task from reference solutions for the earlier steps and the same task-independent setup. Any database or host scaffolding supplied by the evaluator enters both snapshots before the task. Qualify the two starting snapshots for observable parity, both references for cumulative success, and matched seeded defects for named failures. Review both snapshots for comparable guidance and the conventional snapshot for idiomatic C#.
2. **Carried-forward sequence.** Use a separate cohort and keep each agent's output in its assigned condition. Supply the same task-independent setup at each step and score every checkpoint. Track current-task obligations, earlier regressions, cumulative completion, and failures explicitly attributable to an unavailable prerequisite. Do not substitute a reference solution when carrying a submission forward.
3. **Matched settings.** Pin the runtime, model, tool and instruction profiles, budgets, input snapshots and scorer. Keep the other condition, reference changes, private checks and future prompts outside the agent workspace. Distinguish setup/build, supported execution, behavioral failures, and treatment integrity in evidence. Record task success, elapsed time and usage by task and condition.
4. **Control and runtime measurement.** Run the HTTP control from the qualified step 5 reference in both conditions. Measure DTO mapping separately after correctness qualification, against equivalent preloaded inputs. Keep startup, transport and builds outside the timing window and retain the warm-up settings and raw samples.

## Qualification

Replay both conditions' starting snapshots, references and seeded defects with
new output directories:

```sh
python3 -m relations.sequence.qualify --step 2 /tmp/load-search-step-2
python3 -m relations.sequence.qualify --step 3 /tmp/load-search-step-3
python3 -m relations.sequence.qualify --step 4 /tmp/load-search-step-4
python3 -m relations.sequence.qualify --step 5 /tmp/load-search-step-5
python3 -m relations.sequence.qualify --step 6 /tmp/load-search-step-6
```

The replay exports the pinned v0.1 snapshot, applies the [indexed SDK setup](setup/01-indexed/)
to the Cohesive sequence only, applies each optional-equipment reference
followed by the step 2 patch, and scores both
sets of obligations. Check `LSM-TYPE-001` must detect each fault while the
remaining checks, step 1 obligations, and visible tests pass. Evidence includes
the reference chain hashes and the individual verdicts.

Step 3 first checks the step 2 reference snapshot in each condition. Both
paths keep the same SDK throughout. The reference assembles one collection per load with
the relation and applies the requested ordering to the assembled collection.
The ID-only fault must fail the two stop ordering checks and preserve the
rest, including the earlier obligations.

Step 4 adds the same SQLite reader to both starting snapshots and pins the
driver with locked restores. The private scorer seeds two database files and
uses the same search instance before and after an independent change to the
customer database. The Cohesive reference uses structural equality for the
nullable region fields because the pinned expression lowerer rejects direct
C# equality between those fields. Both first-load-per-customer defects fail
the multiplicity and refresh checks while retaining the earlier obligations.

Step 5 launches a real loopback ASP.NET Core host. A page-before-filter defect
fails the filtered page check. The page-size control and the shared error-code
defect run from the step 5 reference in each condition. The defect fails the
invalid-offset and repeated-region check. HTTP exchanges and host logs are
retained in the output directory.

Step 6 maps the nullable note to the existing SQLite write. The scorer
independently reads stored rows after setting, clearing, and setting an empty
string. It also checks the unchanged fields, other loads, and unknown-load
behavior. A disabled note assignment preserves a successful edit response but
fails all three note checks.

## Prepare and replay

The `campaign` command prepares a candidate workspace and writes its current
prompt and provenance beside the workspace. To carry an earlier submission
into the next checkpoint, pass the preceding prepared directory as
`--previous`. The command adds only the new evaluator scaffolding and fails
if a setup path or patch conflicts with the candidate.

```sh
python3 -m relations.sequence.campaign prepare /tmp/load-search-candidate --condition conventional --step 3
python3 -m relations.sequence.campaign prepare /tmp/load-search-control --condition conventional --step 5 --control
python3 -m relations.sequence.campaign replay /tmp/load-search-reference-replay
python3 -m relations.sequence.grade /tmp/load-search-candidate /tmp/load-search-grade
```

The [reference replay](evidence/reference-replay.json) verified that the
independent and carried-forward paths produce identical starting files and
reference submissions at all six steps in both conditions. The local grader
copies trusted submitted code into a separate scoring directory and preserves
individual earlier and current verdicts. The pre-upgrade [grading smoke
results](evidence/grading-smoke.json) include a carried-forward EquipmentType
regression with passing Stops checks, a compiler-rejected contract, and a
workspace rejected by the leakage audit.

## Offline session and scoring checks

The Docker session mounts the candidate and a read-only dependency cache.
The cache is restored from a trusted starting fixture before agent execution.
The model tool container has no external network, runs as a non-root user,
and has a read-only root. Its probes verify that the evaluator sentinel and
host environment canary are absent. The SDK image is pinned to 10.0.201 by digest.

```sh
docker pull mcr.microsoft.com/dotnet/sdk@sha256:127d7d4d601ae26b8e04c54efb37e9ce8766931bded0ee59fcd799afd21d6850
python3 -m relations.sequence.sandbox matrix /tmp/load-search-sandbox-matrix
python3 -m relations.sequence.responses_driver /tmp/load-search-control /tmp/load-search-replay \
  relations/sequence/evidence/scripted-driver-profile.json \
  --replay relations/sequence/evidence/scripted-driver-turns.json
score_image_id=$(python3 -m relations.sequence.container_grade image)
python3 -m relations.sequence.container_grade score /tmp/load-search-replay \
  /tmp/load-search-container-grade --image "$score_image_id"
```

The pre-upgrade [offline matrix](evidence/sandbox-matrix.json) covers all twelve task
snapshots and both control snapshots. The pre-upgrade [scripted tool
replay](evidence/scripted-driver-results.json) applies and grades the HTTP
control through the same tool boundary in both conditions. The command accepts
scripted Responses API turns. Its host-side transport is tested without an API
call, and the controller retains tool logs, a binary-safe patch, and the
submitted source manifest. The grader runs in a separate network-disabled
container against a copy of that source. It receives only the scorer bundle and
the pinned package cache.

The model protocol follows the [Responses function-calling
guide](https://developers.openai.com/api/docs/guides/function-calling) and
[stateless conversation
state](https://developers.openai.com/api/docs/guides/conversation-state).
The demonstration model and token records are synthetic. A live pilot still
needs a pinned serving profile and review of the exact admitted artifacts.
Linear marks the original pilot's baseline review done, while the Git audit and
attached PR record only the provisional maintainer review. The independent
sign-off is needed for scored live runs.

## Plan a live campaign

Select the exact served model ID and reasoning effort before reviewing the
plan. The profile JSON also sets the positive integer limits `wallSeconds`,
`commandSeconds`, `turns`, and `outputTokens`. Keep the profile and API key
on the evaluator host. Neither is mounted in a candidate container.

```sh
calibration_plan_sha=$(python3 -m relations.sequence.live plan /tmp/relations-calibration.json \
  --phase calibration --pairs 2 --seed 351 --profile /tmp/relations-profile.json --image "$score_image_id")
python3 -m relations.sequence.live run /tmp/relations-calibration.json /tmp/relations-calibration \
  --approved-sha256 "$calibration_plan_sha"
```

The plan records the Git revision, model profile, image IDs, seeded pair order,
and allowed invalid replacements. Review the committed artifacts and plan
digest before launch. The runner verifies the independent review section and
the approved plan before reading credentials. Calibration and pilot use the
original optional-equipment task. A `pilot` plan takes five pairs, uses
`--calibration PATH_TO_BATCH_JSON`, and requires mixed results from four
valid live calibrations on the same artifacts. It verifies the calibration
receipts against the saved agent records and grades. The ten valid pilot
starts must fall in one 24-hour window.

The `independent` phase pairs all six tasks and the HTTP control. The
`carried-forward` phase pairs the six steps as separate condition histories.
Choose replication counts in those plans before execution. A valid incomplete
submission is still carried forward. A missing audited predecessor is
recorded separately as an unavailable prerequisite. The runner retains
invalid attempts and records their reasons independently of named
behavioral failures.

## Runtime measurement

```sh
python3 -m relations.sequence.benchmark /tmp/load-search-step-6/qualification.json /tmp/load-search-mapping
```

The [Release benchmark](evidence/mapping-benchmark.json) retains raw elapsed
ticks from two fresh processes per condition, with the launch order reversed
on the second repetition. It measures the in-memory search mapper including
relationship resolution and DTO assembly. The run validates identical outputs
before and after timing each input size. The table shows the range of the
two process medians in rows per second. Each revision uses the same workload.
All indexed revisions have byte-identical application C# at every checkpoint.

| Implementation | 1 load | 64 loads | 512 loads |
|---|---:|---:|---:|
| Conventional C#, current | 1,006,307–1,045,075 | 2,409,412–2,570,178 | 2,419,140–2,494,519 |
| Cohesive [manual adapter](https://github.com/cohesivesystems/cohesive-evals/blob/8c8163f805d22760d0561d920477319cd3248022/relations/sequence/evidence/mapping-benchmark.json) | 5,002–5,125 | 4,840–4,877 | 747–749 |
| [Indexed traversal](https://github.com/cohesivesystems/cohesive-evals/blob/94ea47dcaf2595cec32e385c895af3cf1eba0a04/relations/sequence/evidence/mapping-benchmark.json) | 503–526 | 3,460–3,848 | 637–684 |
| [Plan reuse](https://github.com/cohesivesystems/cohesive-evals/blob/a6ca269aa4a53cd73949c81ce5f9d39e0ffb3b4a/relations/sequence/evidence/mapping-benchmark.json) | 2,387–2,523 | 3,929–3,941 | 643.7–644.1 |
| [Indexed decisions](https://github.com/cohesivesystems/cohesive-evals/blob/ac0e9858d2355b4e24f83102b85cfeb4b8feafd0/relations/sequence/evidence/mapping-benchmark.json) | 2,261–2,427 | 11,795–12,930 | 13,052–13,343 |
| [Batch and assembly reuse](https://github.com/cohesivesystems/cohesive-evals/blob/1f2b6b81ab89d09db3dcc6d72fb6dd595b8082d0/relations/sequence/evidence/mapping-benchmark.json) | 2,395–2,694 | 13,531–14,000 | 15,520–16,536 |
| [Compiled projection](https://github.com/cohesivesystems/cohesive-evals/blob/d1c9723e325d3f485b7b9264127f86146f8d4b9c/relations/sequence/evidence/mapping-benchmark.json) | 2,510–2,567 | 14,092–15,004 | 15,733–17,503 |
| Cohesive, reused evidence indexes | 2,426–2,584 | 15,713–17,258 | 18,685–19,427 |

The current SDK passes the field, traversal and occurrence indexes built during
full evidence validation to the prepared in-memory interpreter. When validation
covers only part of a prepared snapshot, execution builds a complete index.
[SDK revision](https://github.com/cohesivesystems/cohesive/commit/f320e8c3b728b1524df4ef20b2a6d460ab0e4312)

Compared with compiled projection alone, throughput changed by −1.3% at one load,
+13.3% at 64 and +14.7% at 512, using the means of the two process medians.
The single-load ranges overlap. Conventional C# processed about 129 times as
many rows per second at 512 loads on this host.

### Warm-up sensitivity

Earlier [single-load diagnostics](evidence/single-load-warmup.json) showed that
timings can change substantially with warm-up. The [matched comparison](evidence/mapping-warmup.json)
uses the previous and current Cohesive packages in fresh Release processes. The
only change to the temporary copy of [MappingBenchmark.cs](../oracle/load-search-mapping/src/LoadSearch.Oracle/MappingBenchmark.cs)
was increasing warm-up from 5 to 40 samples at each size. The second repetition
reversed the launch order. These measurements stay separate from the standard run.

| Loads per call | Previous rows/s | Current rows/s | Change in mean of process medians |
|---:|---:|---:|---:|
| 1 | 7,254–7,486 | 7,594–7,638 | +3.3% |
| 64 | 21,419–22,886 | 23,857–23,874 | +7.7% |
| 512 | 18,208–18,499 | 21,145–21,536 | +16.3% |

### Policy decision experiment

One optional equipment gap affects two fields, equipment number and type, through
three effects each. An experimental SDK build shared policy decision data across
roots. It allocated more memory under each of the three tested policies. The
published packages use validated-index reuse alone.
[Experiment, raw samples and reproduction steps](evidence/decision-sharing/README.md)
