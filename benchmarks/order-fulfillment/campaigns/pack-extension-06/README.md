# Does splitting the fulfillment domain reduce reading?

[Issue #321](https://github.com/cohesivesystems/cohesive-evals/issues/321) · [Frozen design](freeze.json) · [Trial results](trials.csv) · [Usage by trial](starter-usage.csv) · [Source reads by file](starter-files.csv) · [Replay](../../tasks/pack-extension/README.md#domain-layout-and-file-index)

**Keep the original starter without an index.** Every submission passed all 38 independent checks and its added tests. The original layout had the lowest median charged usage and was the only configuration where all five authors finished within budget. The index often saved input early, but those savings did not carry through to the end.

| Layout | Checks passed | Added tests passed | Finished | Charged | Gross | Seconds | Net production LOC | Net test LOC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | 5/5 | 5/5 | 5/5 | 48,804 | 858,400 | 254 | +130 | +186 |
| Split | 5/5 | 5/5 | 4/5 | 50,708 | 1,000,447 | 248 | +118 | +186 |
| Index | 5/5 | 5/5 | 4/5 | 55,482 | 1,203,750 | 306 | +112 | +199 |
| Both | 5/5 | 5/5 | 4/5 | 52,776 | 1,230,925 | 291 | +117 | +218 |

Costs, elapsed author time and changes in nonblank lines including comments are medians over all five attempts. Finished requires controller completion, both passing grades, added tests and a submission document. The controller stopped at the token cap for split repeat 5, index repeat 4 and both repeat 3. The last two lacked submission documents. The saved code passed in all three cases. Usage at cutoff underestimates any further work required to finish.

## Where the index saved input

[Paired differences](differences.csv) compare the same repeat with the other factor held fixed. For example, the index comparison includes index minus original and both minus split. Each cell contributes five observations. The ten pairs per factor share five blocks and the two factors reuse sessions.

| Change | Input before edit | Remaining input | Output | Charged | Lower charged usage |
|---|---:|---:|---:|---:|---:|
| Split the file | +1,091.5 | +232.5 | +612.5 | +363.5 | 4/10 |
| Add the index | −1,763.5 | +5,570 | +1,239.5 | +4,267 | 3/10 |

These are medians of individual differences. They need not add up or equal differences of group medians. The index reduced pre-edit input in eight pairs. Moving the boundary one usage update later still showed savings in seven pairs, with a median difference of −1,004.5. Remaining input increased in nine pairs at the original boundary. Later work includes implementation, compilation, testing and reporting. This experiment does not identify which activity caused the increase.

The split effect was mixed. For example, charged usage rose by 15,918 tokens in repeat 2 without the index and fell by 2,197 in repeat 1. With five repeats on one model and task, the small median difference gives little reason to change the default.

## What the authors read

All ten original-layout authors retrieved the entire domain file before their first production edit. All ten split-layout authors retrieved each of the three resulting files in full, including every author given the index. Five retrieved the whole process file twice. An index that identifies the right file still leaves authors looking for working examples and conventions across the application.

| Layout | Input before edit | Remaining input | Output | Matched source bytes | Repeated source bytes | Production files changed |
|---|---:|---:|---:|---:|---:|---:|
| Original | 24,808 | 12,718 | 9,153 | 62,583 | 13,959 | 4 |
| Split | 27,584 | 12,899 | 10,039 | 69,793 | 17,350 | 5 |
| Index | 24,266 | 19,132 | 11,587 | 75,546 | 25,636 | 6 |
| Both | 24,210 | 18,312 | 10,458 | 72,515 | 20,804 | 6 |

The table shows per-session medians. Across the ten indexed sessions, repeated domain source fell to 79,332 bytes from 94,583 without the index. Repeated query source rose from 10,084 to 35,294 bytes and mapping source from 6,736 to 23,576. Reducing repeated reads in one file did not reduce overall reading.

The [earlier audit](../pack-extension-05/starter-audit.md) motivated this test. Here five of the 20 authors retrieved every production file in full before editing. The complete-file measure counts exact strings in command output. The byte measure also counts contiguous matching source blocks of at least 100 bytes, assigning overlapping lines once to the longest match. A repeated byte comes from a line of the same file already returned in that session. Shared headers and truncated output can affect attribution. Output only tells us what the model received.

## Experimental controls

The [runner](../../tasks/pack-extension/layout_panel.py) randomized five complete blocks with seed 321. Each contained one fresh session per cell. Sessions ran concurrently in batches of eight, eight and four. All used gpt-6.2-sol through Codex CLI 0.177.3, the [same task](../../tasks/pack-extension/task.md), a 60,000 charged token budget and a 2,700 second limit. Charged usage counts uncached input and output. Gross usage includes cached input. The last usage report can cross the cap.

The [parent freeze](../pack-extension-05/freeze.json) pins SDK a8bfd322, CLI e55ce398, packages, starter, controller inputs and the inherited PostgreSQL database. The split preserves declarations and copies the header into two new files, increasing production size from 913 to 933 nonblank lines. Both starters have 131 test lines. The optional index adds six bullets to the instructions with file names adjusted for the layout. We checked every dispatch against the corresponding archived repeat and verified the split starter suite and the 38-check positive control before authoring.

The [audit](../../tasks/pack-extension/starter_audit.py) reconciles each private transcript with controller totals and reproduces production files from the submitted patch. Input before editing counts uncached input through the last usage update before the first completed production write. It includes instructions, CLI discovery and other tool output. A shell command can write files and then fail its build. The adjacent usage update is reported separately because tool and billing events can interleave.

## Separate SDK prototype

[Guarded inline mutations](https://github.com/cohesivesystems/cohesive/pull/989) used an isolated 28-package build at 569c85fa. None of the 20 sessions used this build. In a disposable copy of [the previous campaign](../pack-extension-05/trials.csv), repeat 1, I moved the order and reservation writes inside the process. The inventory transition stayed named because the participant used it directly in Assurance and Simulation tests.

```csharp
await process.Transition(domain.Reservations.Mutation<PackExtension>("fulfillment/reservation/extend-pack",
    static (reservation, input) => reservation.Quantity == input.CurrentQuantity
        && reservation.Quantity > 0 && reservation.Quantity < PackExtension.TargetQuantity,
    static t => t.Set(reservation => reservation.Quantity, PackExtension.TargetQuantity)),
    reservation.Row.Id, extension);
```

The port passed all 38 application checks and the unchanged participant tests on separate restores. Net production growth fell from 125 to 120 nonblank lines. Test growth stayed at 236. In the SDK cancellation example the named and inline variants produced identical process and dependency references. The focused SDK suite passed 208 tests, including PostgreSQL rollback on refusal. The port measures code size and compatibility only. Token cost and ease of discovery remain unmeasured for this API.
