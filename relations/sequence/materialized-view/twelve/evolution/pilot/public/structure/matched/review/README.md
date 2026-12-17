# Load Search comprehension and impact prediction

The comparison uses 16 fresh, read-only GPT sessions across four original cumulative chains per arm at stages 11 and 12. The new [default SDK guide](../SDK.md) matches the notes-only condition from the [guide comparison](../paths/README.md). It is the sole Cohesive-specific support material. Neither arm receives a runnable project, the runner, previous scores, author transcripts, source requirements, scorer or answer key. The comparison measures understanding with the supplied documentation. It does not separate stack familiarity from guide availability or measure human comprehension.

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
