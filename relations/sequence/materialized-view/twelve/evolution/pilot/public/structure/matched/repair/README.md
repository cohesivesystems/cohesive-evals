# Stage 17 · Matched defect detection and repair

Can executable offline checks help reviewers find and correct the same behavioral defects more often than inspection and compilation alone? [Stage 16](../labels/README.md) produced no faulty first drafts. This follow-up deliberately supplies a faulty application or a clean control, and scores the [diagnosis](review.md) before giving the same author a [repair turn](repair.md). Reviewers receive the complete requirements without symptoms or fault names.

## Local qualification

Both unmodified applications passed all 50 checks and cold readback. Both stacks failed at the same first check with the same observed error for each of the five application faults. The [manifest](manifest.json) binds the schedule, source hashes, introducing lines, grade prefixes and scorer identities. These outcomes validate the inputs and scorer. They are **not author results**.

| Fault | First failed check | Expected | Observed on both stacks |
|---|---|---|---|
| Empty dispatch label excluded | EV-17-1 | Empty display name | Customer alias |
| Label arrival ignored | EV-16-2 | Refresh C | No refresh |
| Cancellation used for dispatch visibility | EV-17-0 | No refresh | Refreshed hidden A |
| Old stop image dropped | EV-14-2 | Refresh A and C | Only C |
| Masked facility change skipped | EV-17-2 | Refresh A and B | No refresh |

## What the comparison measures

The [protocol](protocol.md) specifies 48 sessions on one passing pair, two repetitions of six cases under two conditions on both stacks. This is a repair study with deliberately injected faults. It cannot estimate how frequently authors introduce these defects. A line hit is recorded separately from the quality of its explanation. A passing repair requires the full hidden suite even when the diagnosis missed the introducing line.

The [variants](variants.py) use application code only. The empty-label case filters the conventional SQL query and replaces Cohesive's generated label reader with a bounded public input callback that applies the same filter. The visibility case uses the wrong existing Boolean field. The other three mistakes are at event delivery. In particular, a redundant application query skips facility updates when all visible stops have label keys. Neither clean implementation needs this query. This guard can affect missing labels too. The SDK's derived reverse index is untouched. These changes have different visibility in code review and different reach in an offline preview. An in-memory plan check cannot establish whether a SQL reader or event adapter will do the right thing.

The first development fixture exposed some faults as display errors before ownership could be observed. A compound filter also failed Cohesive plan construction. The frozen comparison uses a supported single-field filter on both stacks and [three focused checks](Probe17.cs.txt) before stages 15 and 16. All ten faulty variants build and reach a named failure. A first failure blocks later checks.

## Reproduction

Use the [stage 16 environment](../labels/README.md#replay), with the labels directory on PYTHONPATH, its qualified feed as FEED and its completed run as PREVIOUS. Use a fresh RUN directory. No provider access is required for qualification.

```sh
python3.13 check_repair.py
python3.13 qualify17.py "$MATCHED" "$FEED" "$MATRIX" "$RUN"
python3.13 repair_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 repair_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For authorized authoring, replace validate with live, grade and export in sequence. Inspect review compliance and causal explanations separately. Keep transcripts and raw command output local. The archive check runs only when results are present.
