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

[Per-file counts](evidence/application-loc.json) compare the previous PR revision
`b9270ac` with the sequence using [Cohesive #635](https://github.com/cohesivesystems/cohesive/pull/646).
The baseline is the prepared step 1 input. Each later row counts the completed reference.

| Checkpoint | Conventional | Previous Cohesive | Updated Cohesive | Lines removed |
|---|---:|---:|---:|---:|
| Baseline | 105 | 363 | 187 | 176 |
| Optional equipment | 106 | 385 | 205 | 180 |
| EquipmentType | 111 | 389 | 210 | 179 |
| Ordered stops | 128 | 422 | 422 | 0 |
| Customer region | 203 | 508 | 508 | 0 |
| HTTP pagination | 203 | 508 | 508 | 0 |
| Dispatch notes | 236 | 542 | 542 | 0 |

At baseline, binding customer and equipment collections removes the 160-line evidence
factory. The prepared mapping also replaces explicit compilation. The compiled plan
remains accessible to the independent treatment check. The new baseline passes both
equivalence tests, including all six public probe scenarios. The previous baseline
could reuse occurrence IDs for repeated references and raise REL3004. Indexed lookup
preserves separate occurrences for each owner.

Step 3 needs an inverse one-to-many relationship and nested assembly. The reference
solution reintroduces the manual evidence adapter at that point. This costs 212 net
application lines over step 2. The step 3–6 application sources match the previous
references byte for byte. The initial saving therefore does not carry through the sequence.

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
before and after timing each input size. For 64 loads per call, the two
process medians were 2.33–2.35 million rows/s for conventional C# and
4.84–4.88 thousand rows/s for the current Cohesive reference. These are
measurements of the pinned step 6 implementations on one host. This workload still
uses the nested manual adapter and cannot estimate the speed of the indexed step 1–2 path.
