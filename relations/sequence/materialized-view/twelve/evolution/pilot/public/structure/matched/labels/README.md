# Stage 16 · Can offline checks prevent escaped defects?

[Dispatch labels](requirement.md) add one relationship to Route Search. Its label can override an alias, survive a missing facility, or disappear and reveal the fallback. The other view must ignore the new source. Incremental delivery must retain older dependencies even when the displayed name masks them.

The [protocol](protocol.md) compares [build-only review](build.md) with [executable review](exercise.md) on each stack. Each of four matched stage 15 starter pairs receives both instructions in separate sessions. First-turn packets are identical within each starter. Each author gets a single review condition only after sealing the draft. An escape requires an observed behavioral failure in the final application. Compare drafts before attributing final differences to review.

## Qualification

The first fixture build failed on duplicate local names. After correction the conventional reference passed. The Cohesive reference failed at plan construction on SDK 35252c21 because nested result mapping handled only one null fallback. [SDK fix 33f1f162](https://github.com/cohesivesystems/cohesive/commit/33f1f16277863384a5a142cdd3202ae51a9c27ec) preserves the full fallback expression. The SDK suite passed 1,375 tests. The stage 15 guide is unchanged.

Both [reference adaptations](qualify_labels.py) passed 47 checks and fresh-process readback on the final feed. All eight unmodified starters passed 42 checks before failing EV-16-1 on the displayed route name. The [independent expectations](Labels.cs.txt) also caught all four [seeded partial implementations](faults.json).

| Omission | First failure | Expected owners | Observed |
|---|---|---|---|
| Ignore label arrival | EV-16-2 | C | None |
| Include a hidden stop | EV-16-2 | A, B, C | A, B, C, D |
| Ignore deletion | EV-16-3 | A, B, C | None |
| Ignore a move and retarget | EV-16-4 | C, D | None |

These controls establish scorer sensitivity. They do not measure author performance.

## Replay

Use the [prior environment](../visibility/inferred/README.md#reproduction), adding the visibility and prevention directories to PYTHONPATH. Use the stage 15 inferred run as PREVIOUS, a fresh RUN, and the new SDK Release directory as BIN. The project uses the stage 14 driver with stage 15 and 16 extensions. The manifest's stage number selects that driver.

```sh
python3.13 check_labels.py
python3.13 ../visibility/shared/feed.py "$MATCHED" "$ORIGINAL" "$BIN" "$FEED"
python3.13 qualify_labels.py "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 mutations.py "$FEED" "$MATRIX" "$RUN"
python3.13 label_study.py prepare "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
python3.13 label_study.py validate "$MATCHED" "$FEED" "$MATRIX" "$BINARY" "$PREVIOUS" "$RUN"
```

For an authorized author run, replace validate with live, grade and export in order. Build the existing quality profiler before export. Preserve raw sessions locally.
