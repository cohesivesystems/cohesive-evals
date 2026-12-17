# Stage 16 · Can offline checks prevent escaped defects?

**No escaped defects were observed in any of the four groups.** All 16 sealed drafts passed all 47 checks and fresh-process readback before review. All 16 final applications passed too. There were no blocked outcomes, repairs or observed regressions. This study cannot establish whether executable review reduces escapes. The scorer detected seeded defects during qualification, but none appeared in the graded drafts.

| Stack and assigned review | Draft passes | Final passes | Application edits after draft | Draft tokens | Review tokens | Total tokens | Lines added + deleted |
|---|---:|---:|---:|---:|---:|---:|---:|
| Conventional, build | 4/4 | 4/4 | 1/4 | 61,984 | 20,173 | 82,157 | 132 |
| Conventional, executable | 4/4 | 4/4 | 4/4 | 55,064 | 29,528 | 84,592 | 149 |
| Cohesive, build | 4/4 | 4/4 | 0/4 | 71,498 | 16,196 | 87,694 | 75 |
| Cohesive, executable | 4/4 | 4/4 | 0/4 | 55,112 | 24,347 | 79,459 | 68 |

[Verified session records](results/results.json) include both application hashes, scope, phase counters and grades. Across both conditions Cohesive changed 143 lines versus 281 (49.1% fewer) and used 167,153 charged tokens versus 166,749 (0.2% more). Charged tokens count uncached input plus output. Opening uncached input was 41,136 versus 37,688. The final change was smaller on Cohesive in all eight matched pairs. Line count alone cannot measure comprehension or maintainability.

## Review effort and evidence

| Starter | Conventional build | Conventional executable | Cohesive build | Cohesive executable |
|---|---:|---:|---:|---:|
| 1 | 4,395 | 8,130 | 2,439 | 6,095 |
| 2 | 3,683 | 4,692 | 3,700 | 7,025 |
| 3 | 8,254 | 7,161 | 5,094 | 4,892 |
| 4 | 3,841 | 9,545 | 4,963 | 6,335 |

These are review-phase charged tokens. Executable review cost more on three of four starters within each stack. Cohesive used 17.5% fewer review tokens than conventional C# in the executable condition, with lower costs on starters 1, 3 and 4. Draft costs varied before authors received the review instruction. The independent sessions and four starters per cell limit generalization.

All eight build-only sessions built the application without running examples. All eight executable-review sessions ran checks successfully. Manual review of the temporary checks found the following differences.

* All four Cohesive authors exercised both compiled plans with sample data and checked affected roots. Starters 3 and 4 used reflection to obtain the private route plan. Starter 3 also checked view binding and ignored events on a closed connection.
* Conventional authors on starters 1, 2 and 3 used reflection to call application helpers for name selection and stop ownership. Starter 4 ran an adapted application copy with stand-ins for source reads and owner queries. The double could exercise paging logic but could not verify the production SQL against live data.
* All four conventional executable-review authors edited production code. For example, starter 2 extracted a name-selection helper between [draft](results/Conventional-2-1-draft.cs) and [final](results/Conventional-2-1-final.cs). No Cohesive author changed their submitted application after drafting. A passing draft followed by a passing edit supplies no evidence of a behavioral repair.

Only the independent grader exercised real PostgreSQL and MongoDB fixtures. To test detection and repair next, assign the same prequalified faulty implementation to both review conditions within each stack, include clean controls, and distinguish errors observable offline from provider-only errors. That would measure recovery from known defects separately from naturally occurring defect rates.

## Design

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
