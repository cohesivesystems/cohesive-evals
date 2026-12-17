# Load Search comprehension and impact prediction

The comparison uses 16 fresh, read-only GPT sessions across four original cumulative chains per arm at stages 11 and 12. The new [default SDK guide](../SDK.md) matches the notes-only condition from the [guide comparison](../paths/README.md). It is the sole Cohesive-specific support material. Neither arm receives a runnable project, the runner, previous scores, author transcripts, source requirements, scorer or answer key. The comparison measures understanding with the supplied documentation. It does not separate stack familiarity from guide availability or measure human comprehension.

## Results

**GPT identified every affected load set and every impact of the proposed alias rule in both arms.** The only error was one displayed name. These tasks were too easy to distinguish comprehension reliably. Four paired chains contributed two related checkpoints apiece. This is a comparison of GPT with supplied materials, with no evidence about human comprehension.

| Stage | Arm | Exact displays | Exact refresh sets | Exact impact sets | Entire review correct | Impact TP / FP / FN |
|---|---|---:|---:|---:|---:|---:|
| 11 | Conventional | 28/28 | 24/24 | 4/4 | 4/4 | 20 / 0 / 0 |
| 11 | Cohesive | 28/28 | 24/24 | 4/4 | 4/4 | 20 / 0 / 0 |
| 12 | Conventional | 28/28 | 24/24 | 4/4 | 4/4 | 12 / 0 / 0 |
| 12 | Cohesive | 27/28 | 24/24 | 4/4 | 3/4 | 12 / 0 / 0 |

Each arm identified all 32 changed observations and correctly excluded the other 48 across 80 proposed-change probes. Micro precision and recall were both 100% for each arm. Display accuracy and all-correct status tied in seven pairs and favored conventional C# in one. All eight pairs tied on exact refresh and impact sets. All 16 sessions returned valid answers without abstentions, retries, provider interruptions or budget stops.

**Stage 12, trial 2, question g.** The Cohesive reviewer predicted `["Depot"]` for F when facility Z arrived. The customer and alias already existed. Resolving the facility enables the [composite alias lookup](../chains/results/gpt-Cohesive-cumulative-12-2.cs#L45-L49), so the visit displays `["Annex"]`. The same session correctly predicted null before arrival. Its confidence was 100/100. All confidence reports were 99 or 100, too concentrated for meaningful calibration.

### Review effort

| Stage | Arm | Charged tokens | Median tokens | Median seconds | Commands | Shell output bytes |
|---|---|---:|---:|---:|---:|---:|
| 11 | Conventional | 29,711 | 7,394.5 | 11.75 | 19 | 82,291 |
| 11 | Cohesive | 25,427 | 6,385 | 12.82 | 24 | 78,958 |
| 12 | Conventional | 27,735 | 7,509 | 12.24 | 19 | 83,910 |
| 12 | Cohesive | 30,127 | 7,509 | 11.21 | 22 | 79,500 |
| Both | Conventional | 57,446 | 7,460 | 11.85 | 38 | 166,201 |
| Both | Cohesive | 55,554 | 7,466.5 | 12.03 | 46 | 158,458 |

Cohesive used 3.3% fewer charged tokens in total. Each arm used fewer tokens in four pairs and finished faster in four. Opening uncached input totaled 16,768 tokens for conventional C# and 14,464 for Cohesive. As a sensitivity check, subtracting just that opening input yields 40,678 versus 41,090 tokens, a 1.0% Cohesive premium. The opening cache difference exceeds the entire raw gap. There is no clear cost advantage here.

Every session retrieved all provided files. The eight conventional implementations totaled 140,191 bytes, versus 35,304 bytes for Cohesive. Each Cohesive session also read the entire 12,127-byte guide, adding 97,016 bytes across eight sessions. This helps explain why a 74.8% reduction in application bytes translated into only 4.7% less shell output. Cohesive returned fewer bytes in all eight pairs. Full retrieval measures exposure, not attention or the minimum context required.

Every container lacked `rg`. Each session incurred one failed search command and recovered using ordinary file listing and reading. These commands and their costs are included. The controller also logged three system-skill installation errors during concurrent startup. The isolated reviews completed with no application execution or file edits. Raw command logs stay local.

**Observer sensitivity.** Dropping both sides of stage 12 trial 1, whose conventional implementation needed the historical observer correction, leaves conventional C# at 7/7 fully correct and Cohesive at 6/7. Both retain 42/42 refresh sets, 7/7 impact sets and 29 true positives with zero false positives or negatives. Totals are 49,926 versus 48,065 tokens. Cohesive costs less in three of the seven pairs.

### Reproduction and next test

[Normalized replies](answers.json) and [per-session counters and scores](results.json) are linked to the [frozen schedule and hashes](manifest.json). From this directory with the repository root on PYTHONPATH, run `python3.13 check_review.py` and `python3.13 summarize_review.py` to verify the business controls, original source hashes, each response and paired comparisons. Local reconciliation also compared each terminal usage record against summed per-request token deltas and confirmed that command responses contained the packet contents.

For the next experiment, ask fresh agents to locate and repair seeded inconsistencies between forward projection and reverse refresh under a fixed inspection budget. Require a prediction before revealing the changed requirement. Check whether each seed is expressible in each stack and separate prevented defects from detected defects. The current results cannot tell whether a maintainer can find or safely edit all relevant sites.

## Frozen design

* Match on stage and trial. Each session inspects one implementation. Order alternates across the schedule, and each group of four starts both paired tasks concurrently. Repeated stages from one chain are correlated. Task order inside each packet is fixed, and the proposed change can cue a current answer.
* Both arms receive byte-identical questions, contract and schema at each stage. Their read-only containers have no network access. Only source inspection is requested. Use the original controller and model, 60,000 uncached input plus output tokens and 45 minutes per session. No repair feedback or retries. Do not send raw provider logs to the archive.
* [Questions](questions.md) include seven display predictions, six affected-root sets and ten independent before/after probes about allowing an alias when the customer record is absent. The new rule is hypothetical. It has no supplied implementation. The [oracle](oracle.py) computes observations from the domain fixture. [Independent controls](check_review.py) pin both answer keys manually.
* Report exact display arrays, exact refresh sets, exact impact sets and all-correct sessions separately. Also report micro precision and recall across probe predictions, and paired direction counts. Empty arrays are answers. Null in place of an array abstains and earns no exact-match credit. Count omitted positive impacts as false negatives. A zero denominator yields no rate. List malformed answers, budget stops and provider errors separately. Report charged tokens, elapsed seconds, commands and shell output bytes alongside accuracy. Bytes returned are a proxy for requested context. Confidence is a self-report.
* Report stage-specific results and flag the diagnostic conventional stage 12 trial 1. Include a paired sensitivity check excluding that pair. Keep all historical grades unchanged.

## Local qualification

The [extra data fixture](Fixture.cs.txt) was inserted into disposable copies of the existing independent PostgreSQL and MongoDB scorer. It verifies the seven current projections and six refresh sets using observed writes and reads after a clean backfill. [All 16 replays](replay.json) also passed their existing checks and fresh-process readback. Conventional stage 12 trial 1 uses the existing bounded JSON observer correction from [the original diagnostic](../chains/alias12.json). The new rule is verified by hand-enumerated controls, separately from current-code execution.

With the original isolated pilot environment, put the matched, chains and infrastructure directories on PYTHONPATH alongside the driver and evolution packages. Set MATCHED to the parent of this directory, LOCKED to the sealed public-plan pilot inputs, MATRIX to the trusted qualification output and BINARY to the pinned execution helper. Use new scratch directories for each generated output.

```sh
python3.13 check_review.py
python3.13 qualify_read.py "$LOCKED" "$MATRIX" "$MATCHED" "$SCRATCH/controls"
python3.13 prepare_review.py "$MATCHED" "$LOCKED" "$SCRATCH/packets"
python3.13 run_review.py "$SCRATCH/packets" "$BINARY" "$SCRATCH/live"
```

The last command checks the inputs offline. Live dispatch requires explicit cohort authorization and the additional `--live` flag. The program mounts only the work directory and passes the question text to the model. Keep the scoring environment separate.
