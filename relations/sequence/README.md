# Load Search change sequence

The [Lean/Rust reference qualification](lean-rust/README.md) replays steps
1–5 and the page-size control separately from the C# authoring campaigns.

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

## Materialized Load Search

See the [references, qualification results and obligations](materialized-view/README.md) for a separate
PostgreSQL and MongoDB workload. Both workloads use [the same SDK commit on main](https://github.com/cohesivesystems/cohesive/commit/90f30c6b76508fb2ea66ec524404e3a97407c6e2).
The [materialized feed](materialized-view/sdk/README.md) adds the PostgreSQL adapter, its dependencies and a scorer-only package to the two packages used in the [ordered sequence](setup/01-indexed/README.md).
The warm DTO results below describe in-memory mapping only.

## Application size

[Per-file counts](evidence/application-loc.json) compare the original sequence
(`b9270ac`), the forward-only SDK update (`8c8163f`) and the indexed mapping
update in [SDK PR #646](https://github.com/cohesivesystems/cohesive/pull/646) with [ordered results](https://github.com/cohesivesystems/cohesive/pull/651).
The baseline is the prepared step 1 input. Later rows count each completed reference.
Savings are relative to the original Cohesive application.

| Checkpoint | Conventional | Original Cohesive | Forward only | Indexed mapping | Lines saved |
|---|---:|---:|---:|---:|---:|
| Baseline | 105 | 363 | 187 | 187 | 176 |
| Optional equipment | 106 | 385 | 205 | 205 | 180 |
| EquipmentType | 111 | 389 | 210 | 210 | 179 |
| Ordered stops | 128 | 422 | 422 | 207 | 215 |
| Customer region | 203 | 508 | 508 | 290 | 218 |
| HTTP pagination | 203 | 508 | 508 | 290 | 218 |
| Dispatch notes | 236 | 542 | 542 | 324 | 218 |

At baseline, binding customer and equipment collections removes the 160-line evidence
factory. The prepared mapping also replaces explicit compilation. The compiled plan
remains accessible to the independent treatment check. The new baseline passes both
equivalence tests, including all six public probe scenarios. The previous baseline
could reuse occurrence IDs for repeated references and raise REL3004. Indexed lookup
preserves separate occurrences for each owner.

Beginning at step 3 the service requests input root order and stop sequence order from the SDK. Ordinal child ID breaks numeric ties. The service preserves the shared empty array used in DTO record equality. Mapping failures retain detailed canonical evidence.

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
From the Stops step onward, the reference declares child order in the collection mapping with `OrderBy(i => i.Sequence)`. The [ordered mapper](https://github.com/cohesivesystems/cohesive/commit/90f30c6b76508fb2ea66ec524404e3a97407c6e2) uses `MapInInputOrderAsync` to preserve root order. The materialized view uses the same child selector.

| Implementation | 1 load | 64 loads | 512 loads |
|---|---:|---:|---:|
| Conventional C#, current | 959,774–1,001,794 | 2,463,516–2,503,166 | 2,377,707–2,417,232 |
| Cohesive [manual adapter](https://github.com/cohesivesystems/cohesive-evals/blob/8c8163f805d22760d0561d920477319cd3248022/relations/sequence/evidence/mapping-benchmark.json) | 5,002–5,125 | 4,840–4,877 | 747–749 |
| [Indexed traversal](https://github.com/cohesivesystems/cohesive-evals/blob/94ea47dcaf2595cec32e385c895af3cf1eba0a04/relations/sequence/evidence/mapping-benchmark.json) | 503–526 | 3,460–3,848 | 637–684 |
| [Plan reuse](https://github.com/cohesivesystems/cohesive-evals/blob/a6ca269aa4a53cd73949c81ce5f9d39e0ffb3b4a/relations/sequence/evidence/mapping-benchmark.json) | 2,387–2,523 | 3,929–3,941 | 643.7–644.1 |
| [Indexed decisions](https://github.com/cohesivesystems/cohesive-evals/blob/ac0e9858d2355b4e24f83102b85cfeb4b8feafd0/relations/sequence/evidence/mapping-benchmark.json) | 2,261–2,427 | 11,795–12,930 | 13,052–13,343 |
| [Batch and assembly reuse](https://github.com/cohesivesystems/cohesive-evals/blob/1f2b6b81ab89d09db3dcc6d72fb6dd595b8082d0/relations/sequence/evidence/mapping-benchmark.json) | 2,395–2,694 | 13,531–14,000 | 15,520–16,536 |
| [Compiled projection](https://github.com/cohesivesystems/cohesive-evals/blob/d1c9723e325d3f485b7b9264127f86146f8d4b9c/relations/sequence/evidence/mapping-benchmark.json) | 2,510–2,567 | 14,092–15,004 | 15,733–17,503 |
| [Reused evidence indexes](https://github.com/cohesivesystems/cohesive-evals/blob/dd9bd6884d25ba1eb46429c8347652cb818aaa61/relations/sequence/evidence/mapping-benchmark.json) | 2,426–2,584 | 15,713–17,258 | 18,685–19,427 |
| [Direct mapping via nested observations](https://github.com/cohesivesystems/cohesive-evals/blob/b2d8030693d7f5d16901e1fe124b8391a0d972dd/relations/sequence/evidence/mapping-benchmark.json) | 26,461–26,500 | 96,831–99,876 | 99,565–105,031 |
| [Compiled typed construction](https://github.com/cohesivesystems/cohesive-evals/blob/682637170811f96beb35f2383eaa5cd03a65ab1c/relations/sequence/evidence/mapping-benchmark.json) | 32,406–32,433 | 243,322–256,947 | 295,811–302,139 |
| [Compiled integer input](https://github.com/cohesivesystems/cohesive-evals/blob/da06f9153a0c0314ad87b503b367ea97711f7828/relations/sequence/evidence/mapping-benchmark.json) | 36,953–37,192 | 329,968–333,451 | 422,551–423,702 |
| [Compiled input validation](https://github.com/cohesivesystems/cohesive-evals/blob/12e449d32852706c9266b986b0d3c3c436901c83/relations/sequence/evidence/mapping-benchmark.json) | 41,077–41,124 | 472,180–479,270 | 661,410–664,845 |
| [Opt-in result ordering](https://github.com/cohesivesystems/cohesive-evals/blob/819e673a5442d5e85d23232eb78685c20c9ca802/relations/sequence/evidence/mapping-benchmark.json) | 39,365–39,942 | 516,780–518,875 | 794,723–795,907 |
| [Compiled field reads](https://github.com/cohesivesystems/cohesive-evals/blob/cdfb4f150296d1067a7a09595ed3d6fc9bb1ecb2/relations/sequence/evidence/mapping-benchmark.json) | 40,705–40,775 | 580,636–584,308 | 890,886–901,772 |
| [Bound child index](https://github.com/cohesivesystems/cohesive-evals/blob/93b41341a7b99ab887e22c0ffd80e7228d45d233/relations/sequence/evidence/mapping-benchmark.json) | 39,405–39,874 | 577,471–583,338 | 883,235–896,837 |
| [Pre-sized root collections](https://github.com/cohesivesystems/cohesive-evals/blob/2ce34483d3e7c6ed0ab644c75775f240df1a0623/relations/sequence/evidence/mapping-benchmark.json) | 41,883–42,266 | 582,287–594,283 | 912,148–919,623 |
| [Compiled DTO scalar checks](https://github.com/cohesivesystems/cohesive-evals/blob/3f077861fa68a61c6020bfba691871f380740f23/relations/sequence/evidence/mapping-benchmark.json) | 42,525–43,072 | 676,875–700,650 | 1,070,617–1,117,446 |
| [Typed collection order before merge](https://github.com/cohesivesystems/cohesive-evals/blob/00485bf96a963c1343c410979afcb1ce71d64364/relations/sequence/evidence/mapping-benchmark.json) | 36,691–38,440 | 535,518–592,135 | 898,410–932,428 |
| Cohesive, main | 41,841–41,872 | 661,072–664,396 | 1,085,225–1,090,909 |

A [repeat](evidence/mapping-benchmark-repeat.json) at 512 loads yielded 982,922–1,085,560 rows/s for Cohesive and 2,363,302–2,433,026 for conventional C#. The two runs measure the same main build. The historical comparisons below retain their original pins.

### Compiled DTO scalar checks

The [prepared DTO validator](https://github.com/cohesivesystems/cohesive/commit/dd90c20983d7e85d94ca18d5c8a6f9c231cf5be0) compiles scalar kind and nullability checks per output field. It checks signed 32-bit bounds and well-formed UTF-16 for string fields before DTO construction. The previous and updated SDKs ran byte-identical Load Search application sources, including the reference validation and empty-stop pass.

The [warm benchmark](evidence/mapping-scalar-checks-results.json) rotated the two SDKs and conventional C# through 18 fresh Release processes each. The table gives means of process medians, with 40 warm-up samples followed by nine timed samples for each input size. The [four-stop fixture](evidence/mapping-scalar-checks-stress.json) used nine fresh processes per implementation. Both runs checked the result contents before and after timing.

| Implementation | 1 load (ms) | 64 loads (ms) | 512 loads (ms) | KiB per 512 loads | Four-stop fixture, 512 loads (ms) |
|---|---:|---:|---:|---:|---:|
| Previous SDK, pre-sized root collections | 0.0102 | 0.051 | 0.264 | 599.1 | 0.291 |
| Published SDK, compiled DTO scalar checks | 0.0104 | 0.049 | 0.248 | 599.2 | 0.279 |
| Conventional C# | 0.0009 | 0.026 | 0.205 | 294.7 | 0.237 |

At 512 loads the new SDK took 1.21× as long as conventional C#, compared with 1.29× for the previous SDK in this run. Mean latency fell by 16.1 µs (6.1%). Both SDK versions allocated about 599 KiB per search.
Across the 18 paired rounds the new SDK was faster in 13. Median process times were 0.262 ms for the previous SDK and 0.237 ms for the new SDK.

With four stops on every other load, the published SDK was faster in 6 of nine paired rounds. A paired bootstrap across process rounds (10,000 resamples) gives approximate 95% intervals for microseconds saved per search of -11.4 to +42.5 on the standard fixture and -5.2 to +30.5 on the four-stop fixture.

In a [longer warmup check](evidence/mapping-scalar-checks-steady.json), the previous SDK averaged 159.6 µs per search, the published SDK 145.2 µs, and conventional C# 58.5 µs. The published SDK was faster in 12 of 12 paired processes. This check interleaves the implementations in one process after 1,920 warmup calls per implementation.

### Pre-sized root collections

The [SDK](https://github.com/cohesivesystems/cohesive/commit/ab682e79dbf725a58db2068f9a3f4098fbed5251) pre-sizes the root snapshot and the ordinal identity set when the count is available without enumeration. The capacity is capped by the configured row limit. Iterators with unknown size grow both collections as rows arrive. The previous and updated SDKs ran byte-identical Load Search application sources, including the reference validation and empty-stop pass.

The [warm benchmark](evidence/mapping-root-capacity-results.json) rotated the two SDKs and conventional C# through 18 fresh Release processes each. The table gives means of process medians, with 40 warm-up samples followed by nine timed samples for each input size. The [four-stop fixture](evidence/mapping-root-capacity-stress.json) used nine fresh processes per implementation. Both runs checked the result contents before and after timing.

| Implementation | 1 load (ms) | 64 loads (ms) | 512 loads (ms) | KiB per 512 loads | Four-stop fixture, 512 loads (ms) |
|---|---:|---:|---:|---:|---:|
| Previous SDK, bound child index | 0.0098 | 0.051 | 0.266 | 630.6 | 0.317 |
| Published SDK, pre-sized root collections | 0.0096 | 0.051 | 0.266 | 599.2 | 0.303 |
| Conventional C# | 0.0009 | 0.026 | 0.199 | 294.7 | 0.234 |

At 512 loads the new SDK took 1.34× as long as conventional C#, compared with 1.33× for the previous SDK in this run. Its mean latency changed by +0.2% and its allocation by -5.0%.
Across the 18 paired rounds the new SDK was faster in 8. Median process times were 0.264 ms for the previous SDK and 0.266 ms for the new SDK.

Pre-sizing saved 31.5 KiB per search on the standard fixture and 31.5 KiB on the four-stop fixture. With four stops on every other load, the published SDK was faster in 6 of nine paired rounds. A paired bootstrap across process rounds (10,000 resamples) gives approximate 95% intervals for microseconds saved per search of -9.6 to +8.4 on the standard fixture and -5.0 to +34.1 on the four-stop fixture.

### Bound child index

The [SDK](https://github.com/cohesivesystems/cohesive/commit/88d777e6113400e701548d337e183d487527e5c7) indexes owner-scoped children as it binds the input. Direct mapping traverses the frozen groups. Detailed evaluation builds canonical evidence identities from the same snapshot in admission order. The previous and updated SDKs ran byte-identical Load Search application sources, including the reference validation and empty-stop pass.

The [warm benchmark](evidence/mapping-child-index-results.json) rotated the two SDKs and conventional C# through 18 fresh Release processes each. The table gives means of process medians, with 40 warm-up samples followed by nine timed samples for each input size. The [four-stop fixture](evidence/mapping-child-index-stress.json) used nine fresh processes per implementation. Both runs checked the result contents before and after timing.

| Implementation | 1 load (ms) | 64 loads (ms) | 512 loads (ms) | KiB per 512 loads | Four-stop fixture, 512 loads (ms) |
|---|---:|---:|---:|---:|---:|
| Previous SDK, compiled field reads | 0.0106 | 0.055 | 0.292 | 761.3 | 0.525 |
| Published SDK, bound child index | 0.0101 | 0.052 | 0.265 | 630.7 | 0.325 |
| Conventional C# | 0.0009 | 0.027 | 0.213 | 294.7 | 0.246 |

At 512 loads the new SDK took 1.24× as long as conventional C#, compared with 1.37× for the previous SDK in this run. Mean latency fell 9.1% and allocation fell 17.2%. The new SDK was faster in 14 of the 18 paired rounds. Median process times were 0.292 ms for the previous SDK and 0.267 ms for the new SDK.

### Compiled field reads

The [SDK](https://github.com/cohesivesystems/cohesive/commit/224877d1370fed2284dd26e138c5b11d30392aef) binds field names to positions in the canonical observation layout when it prepares the direct mapping kernel. The kernel reads by position for the exact layout and by wire name for other representations. The previous and updated SDKs ran byte-identical Load Search application sources, including the reference validation and empty-stop pass.

The [warm benchmark](evidence/mapping-layout-results.json) rotated the two SDKs and conventional C# through 18 fresh Release processes each. The table gives means of process medians, with 40 warm-up samples followed by nine timed samples for each input size. The [four-stop fixture](evidence/mapping-layout-stress.json) used nine fresh processes per implementation. Both runs checked the result contents before and after timing.

| Implementation | 1 load (ms) | 64 loads (ms) | 512 loads (ms) | KiB per 512 loads | Four-stop fixture, 512 loads (ms) |
|---|---:|---:|---:|---:|---:|
| Previous SDK, ordered results | 0.0115 | 0.061 | 0.350 | 763.5 | 0.578 |
| Published SDK, compiled field reads | 0.0100 | 0.051 | 0.280 | 762.5 | 0.536 |
| Conventional C# | 0.0009 | 0.026 | 0.213 | 294.7 | 0.233 |

At 512 loads the new SDK took 1.31× as long as conventional C#, compared with 1.64× for the previous SDK in this run. Mean latency fell 20.1% and allocated bytes fell 0.1%. Four previous-SDK process medians were between 0.487 and 0.497 ms. Taking the median across processes gives 0.309 ms for the previous SDK and 0.281 ms for the new SDK, a 9.2% reduction. The new SDK was faster in 17 of 18 paired rounds.

### Opt-in result ordering

From step 3 onward, Load Search requests input root order and stop sequence order from the [SDK](https://github.com/cohesivesystems/cohesive/commit/1ab886e95828053a3152cbdb4d4f3cf14904ad8c). The application consumes the ordered DTOs on direct and fallback paths. It normalizes empty stop collections to the shared array used by its existing record equality contract. The unchanged visible tests exposed this requirement when the first integration returned empty lists.

The [standard fixture](evidence/mapping-ordered-results.json) ran each implementation in 18 fresh Release processes. Each size received 40 warm-up samples and nine timed samples per process. Launch position rotated and alternate cycles reversed. The table reports mean process medians for the preloaded in-memory service. The [four-stop fixture](evidence/mapping-ordered-stress.json) used nine processes per implementation and checks sequence ties where ID and numeric order differ.

| Implementation | 1 load (ms) | 64 loads (ms) | 512 loads (ms) | KiB per 512 loads | Four-stop fixture, 512 loads (ms) |
|---|---:|---:|---:|---:|---:|
| Previous SDK and application reorder | 0.0105 | 0.070 | 0.431 | 979 | 0.781 |
| Published SDK and ordered call site | 0.0108 | 0.057 | 0.323 | 761 | 0.549 |
| Conventional C# | 0.0009 | 0.026 | 0.209 | 295 | 0.240 |

At 512 loads the updated service reduced mean latency by 25.0% and allocation by 22.3%. It took 1.54× as long as conventional C#, compared with 2.06× for the previous service in the same run. The earlier prototype passed the mapper's rows straight through and omitted empty-collection normalization.

### Compiled input-shape validation

The [published SDK](https://github.com/cohesivesystems/cohesive/commit/720fb894c61ea57972f5ef9ebdf956dc68edf309) prepares a validation guard for each complete layout of unconstrained string and integer fields. All four Load Search input layouts qualify. Alternate representations and failed checks use canonical validation. A package probe compared ten scalar admission outcomes with the preceding release and verified direct and deferred mapping for three region selections.

The [warm measurements](evidence/mapping-shape-validation.json) cover the preloaded in-memory service, including relationship resolution and result ordering. Each implementation ran in 18 fresh Release processes, rotating launch position and reversing alternate cycles. Each process took 40 warm-up samples and nine timed samples per size. The table reports mean process medians. Both SDKs ran byte-identical application C#.

| Implementation | 1 load (ms) | 64 loads (ms) | 512 loads (ms) | KiB per 512-load call |
|---|---:|---:|---:|---:|
| Previous SDK, compiled integer reader | 0.0100 | 0.074 | 0.474 | 972 |
| Published SDK, compiled input validation | 0.0103 | 0.069 | 0.426 | 981 |
| Conventional C# | 0.0009 | 0.026 | 0.202 | 295 |

At 512 loads, mean latency fell 10.1% and measured allocation rose 1.0% from the previous SDK. The published SDK took 2.12× as long as conventional C#, compared with 2.35× for the previous SDK in this run. Per-process medians for the published SDK ranged from 0.397 to 0.515 ms.

### Published integer input reader

The [published SDK](https://github.com/cohesivesystems/cohesive/commit/df538c1cb4b0c8d598839dcd1600a98ad63eff63) reads
non-nullable CLR `int` properties directly into the validated scalar slots as signed 64-bit
observation values. Load Search uses this path for `Stop.Sequence`. A package-level
probe compared five signed boundary values with canonical observations and verified
direct and deferred results for three region selections after replacing a source stop.

The [warm benchmark](evidence/mapping-int-input.json) rotated each implementation through
three launch positions in fresh Release processes. Each process warmed up for 40 samples
and timed nine samples per size. The warm columns give the range of the three process medians.
Allocation is the mean of the process medians for the full service call. The
[first-call benchmark](evidence/mapping-int-first-call.json) timed one call in each fresh
process after input creation, including lazy initialization and JIT on the execution path.

| Implementation | Warm ms, 1 load | Warm ms, 64 loads | Warm ms, 512 loads | KiB per 512 loads | First call median ms, 512 loads |
|---|---:|---:|---:|---:|---:|
| Previous Cohesive SDK | 0.0139–0.0169 | 0.119–0.139 | 0.794–0.942 | 1,202 | 374.25 |
| Published integer reader | 0.0096–0.0119 | 0.068–0.081 | 0.462–0.512 | 974 | 374.71 |
| Conventional C# | 0.0009–0.0010 | 0.025–0.026 | 0.197–0.207 | 295 | 2.13 |

At 512 loads the published reader reduced mean warm call time by 43.7%
and allocated 19.0% fewer bytes than the preceding
SDK with byte-identical application C#. Conventional delivered 2.36× the warm
throughput of the new SDK. Each timed call maps preloaded data with an unset region,
optional equipment and ordered stops. Database and HTTP operations and requests for
detailed evidence are outside the timed interval.

### Compiled DTO construction

These earlier measurements compare the typed DTO compiler at `5e32033a` with the preceding nested-observation mapper.

The [matched comparison](evidence/mapping-typed-construction.json) ran three fresh Release
processes per implementation, rotating each through all three launch positions. Each process
warmed up for 40 samples at each input size, then timed nine samples. The table shows the
range of process medians. Allocation is the mean of the three process medians in KiB per
512-load call and includes the whole in-memory application mapping operation. Both Cohesive
versions used byte-identical application C#. A separate probe verified typed construction
for the Load Search plan and direct mapping for every input size.

| Mapper | 1 load, rows/s | 64 loads, rows/s | 512 loads, rows/s | ms per 512 loads | KiB per 512 loads |
|---|---:|---:|---:|---:|---:|
| Conventional C# | 1,041,798–1,094,017 | 2,309,344–2,519,065 | 2,401,642–2,505,199 | 0.204–0.213 | 295 |
| Previous Cohesive, nested observations | 23,151–24,134 | 188,103–195,187 | 235,211–249,619 | 2.051–2.177 | 2,650 |
| Cohesive, typed construction at `5e32033a` | 70,869–76,992 | 522,649–552,990 | 624,311–651,210 | 0.786–0.820 | 1,202 |

At 512 loads, typed construction improved warm throughput by 2.63× and reduced
whole-call allocations by 54.6%. Conventional delivered 3.9× the throughput of
the new mapper. These inputs exercise optional equipment and ordered stops with an unset
region. The timed interval excludes database access, HTTP and detailed evidence requests.

The SDK compiles the field assignments and scalar checks for complete supported parent and child DTOs.
It verifies the entire batch before invoking constructors. Source snapshots, lookup indexes, child sorting
and application ordering still run. Custom JSON converters and unsupported output shapes retain their
existing materialization path. [SDK revision](https://github.com/cohesivesystems/cohesive/commit/5e32033ac367a4c44e02426f3848827a03455138)

A [stage profile and integer-reader experiment](evidence/stop-input-projection/README.md)
traced the largest remaining cost to binding stops. Compiling the integer
`Stop.Sequence` input let the SDK use its existing validated scalar snapshot path.
In the isolated prototype, warm time per 512 loads fell from 0.817 to 0.485 ms
against its same-build control. Conventional took 0.202 ms in the same comparison.

#### First call in a fresh process

For one-off calls, the [cold benchmark](evidence/mapping-first-call.json) times a
single `Execute` after preparing the input. The timer includes lazy relation
initialization, JIT compilation on the execution path and mapping. Each cell is
the median of three fresh processes. Each process checked the returned rows and
stops after stopping the timer. Raw first-call ticks and allocations are retained.

| Mapper | 1 load, ms | 64 loads, ms | 512 loads, ms |
|---|---:|---:|---:|
| Conventional C# | 1.89 | 1.91 | 2.11 |
| Previous Cohesive | 359.5 | 360.9 | 366.5 |
| Cohesive at `5e32033a` | 368.6 | 371.6 | 362.6 |

At 512 loads, the previous and current SDK first-call ranges overlap. Most of the
new mapper’s measured benefit appears on repeated calls. The cold measurement
combines relation setup, runtime initialization and execution in one interval.

### Earlier measurement of deferred evidence

On SDK `c46bce67`, a [matched diagnostic](evidence/mapping-deferred-evidence.json) used 40 warm-up
samples at each size in two fresh Release processes per mode, reversing the
order on the second pass. It used the same SDK package, input, oracle and
application result checks. The artifact includes the exact service diffs and
raw ticks. Both direct modes checked that each call used direct mapping.
The evidence mode also requested the canonical evaluation and checked its
success and identity on every call. The canonical control used
`EvaluateInMemoryAsync` and materialized its rows.

| Mode | 1 load, rows/s | 64 loads, rows/s | 512 loads, rows/s | ms per 512 loads |
|---|---:|---:|---:|---:|
| Conventional C# | 813,182–1,106,627 | 2,225,681–2,377,713 | 2,302,847–2,494,009 | 0.205–0.222 |
| Cohesive, rows only | 23,067–24,707 | 117,326–156,475 | 239,029–258,561 | 1.980–2.142 |
| Cohesive, rows then detailed evidence | 8,087–8,732 | 27,768–29,456 | 23,697–25,172 | 20.340–21.606 |
| Cohesive, canonical evaluation and rows | 8,746–8,796 | 27,362–27,537 | 23,502–23,721 | 21.584–21.785 |

At 512 loads, warm rows-only mapping delivered 10.5 times the throughput of
canonical evaluation. Conventional delivered 9.6 times the throughput of the
rows-only SDK. Calling `GetEvaluationAsync()` on every result brought elapsed
time back to the canonical range. At one load the fixed cost of calling the SDK
still dominates. These timings cover in-memory mapping. They exclude database
I/O, HTTP, model tokens and agent time.

That SDK compiled indexed lookups, the optional region filter and nested projection
for eligible plans. It captured typed inputs as validated observations, constructed
the nested values, checked their shape and materialized the DTOs. Detailed evidence uses the same frozen
inputs and evaluation ID. Custom gap policies and instrumented executions use the
canonical path. [SDK implementation](https://github.com/cohesivesystems/cohesive/commit/c46bce67ee1b036316124fbaedff6edc63993a0b)

A separate [instrumented profile](evidence/mapping-stage-profile.json) split
the rows-only SDK time for 512 loads across four stages. The table shows
mean milliseconds and current-thread allocations per call across the timed
calls in each of two processes. Application prechecks and final ordering
are outside the instrumented region.

| SDK stage | ms per call | KiB allocated per call |
|---|---:|---:|
| Bind related sources and prepare the evaluator | 0.427–0.436 | 480 |
| Admit and sort the roots | 0.178–0.198 | 202 |
| Index, project nested observations and validate their output shape | 0.746–0.781 | 1,183 |
| Materialize typed DTOs and create the mapping result | 0.536–0.541 | 556 |

Projection, validation and DTO conversion together consumed about 68% of
the measured time on that SDK revision. This result motivated the typed construction comparison above.

### Earlier warm-up measurements

Earlier [single-load diagnostics](evidence/single-load-warmup.json) showed that
timings can change substantially with warm-up. The [matched comparison](evidence/mapping-warmup.json)
used the compiled-projection and reused-index packages in fresh Release processes. The
only change to the temporary copy of [MappingBenchmark.cs](../oracle/load-search-mapping/src/LoadSearch.Oracle/MappingBenchmark.cs)
was increasing warm-up from 5 to 40 samples at each size. The second repetition
reversed the launch order. These measurements stay separate from the standard run.

| Loads per call | Compiled projection, rows/s | Reused indexes, rows/s | Change in mean of process medians |
|---:|---:|---:|---:|
| 1 | 7,254–7,486 | 7,594–7,638 | +3.3% |
| 64 | 21,419–22,886 | 23,857–23,874 | +7.7% |
| 512 | 18,208–18,499 | 21,145–21,536 | +16.3% |

### Policy decision experiment

One optional equipment gap affects two fields, equipment number and type, through
three effects each. An experimental SDK build shared policy decision data across
roots. It allocated more memory under each of the three tested policies. The indexed SDK revision tested in that experiment used validated-index reuse alone.
[Experiment, raw samples and reproduction steps](evidence/decision-sharing/README.md)
