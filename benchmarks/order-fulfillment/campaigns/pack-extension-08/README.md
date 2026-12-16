# Does a shared command host reduce the work of extending a packed order?

[Issue #325](https://github.com/cohesivesystems/cohesive-evals/issues/325) · [Freeze](freeze.json) · [Trials](trials.csv) · [Paired differences](differences.csv) · [Usage](starter-usage.csv) · [Files](starter-files.csv) · [Replay](../../tasks/pack-extension/README.md#command-host-comparison)

**The host reduced editing and saved some tokens. Authors still read the surrounding application.** Both configurations finished 5/5 with all 38 independent checks and added tests passing in every trial. All five host authors used the shared Map and Prepare hooks without a prompt hint. The prototype is worth retaining for further comparisons. A second task would help establish whether the savings justify the larger starter.

## Results

Values are medians of five fresh sessions per configuration. LOC counts nonblank lines including comments. Existing files edited excludes new files. Total production includes the starter.

| Measure | Original with migration | Command host with migration |
|---|---:|---:|
| Charged tokens | 49,355 | 47,527 |
| Gross tokens including cache | 912,923 | 877,831 |
| Author seconds | 257 | 232 |
| Starter production LOC | 920 | 966 |
| Net production LOC added | 122 | 108 |
| Total production LOC | 1,042 | 1,074 |
| Net test LOC added | 177 | 219 |
| Existing production files edited | 3 | 1 |
| Production files changed including additions | 4 | 2 |
| Uncached input before first production edit | 24,709 | 25,183 |
| Uncached input after that boundary | 14,547 | 11,823 |
| Output tokens | 10,049 | 8,652 |
| Matched production bytes before editing | 62,786 | 74,831 |
| Repeated production bytes before editing | 12,557 | 26,507 |

Charged usage fell in every pair. Across all five, the host used 234,589 tokens against 247,255, saving 12,666 (5.1%). The median within-pair saving was 1,077 tokens. These summaries answer different questions because the middle session can differ by measure. Repeats 2 and 5 account for 88% of the aggregate savings. Both ran in the second batch. This small sample cannot distinguish a batch effect from ordinary variation.

| Repeat | Original charged | Host charged | Tokens saved | Change in existing files edited | Change in total production LOC |
|---|---:|---:|---:|---:|---:|
| 1 | 49,355 | 48,278 | 1,077 | −2 | +54 |
| 2 | 53,085 | 47,527 | 5,558 | −1 | +42 |
| 3 | 45,082 | 45,016 | 66 | −3 | +32 |
| 4 | 48,667 | 48,348 | 319 | +1 | +32 |
| 5 | 51,066 | 45,420 | 5,646 | −2 | +26 |

## What authors actually did

Each host author retrieved both suggested entry files in full. All five also retrieved the full domain, backend, query definitions, Program.cs and PostgreSQL mappings before the first production edit. Matched production output increased in every pair. Repeated reads account for 81,933 of the 98,915 additional matched bytes. The extra output is a reading proxy. It cannot identify which declarations a model understood or how many tokens an individual command cost.

Across the host sessions, early uncached input increased by 2,790 tokens, later uncached input fell by 11,433 and output fell by 4,023. Moving the boundary one usage update later gives an early increase of 4,157. The paired median early difference changes from −156 to +304. There is little evidence for a reduction in initial reading. Later input includes compilation, testing and reporting as well as implementation.

Manual review of the graded patches found the following patterns.

- All five host authors called Prepare with a specific query reference. Four left the backend unchanged. Repeat 4 passed an existing query container through the backend and host constructor. All five original authors edited the backend.
- All five host authors declared three named transitions in FulfillmentDomain.cs and directly exercised at least one transition in their tests. None reproduced the [manual one-file port](../pack-extension-07/README.md). Four edited only that existing production file alongside new files.
- One original author changed Program.cs. No host author changed it. The shared migration entry point removes an earlier reason for editing that file in both arms.
- Every host submission added more test lines than its matched original. The tests passed, but the line counts alone cannot establish stronger coverage.

The next experiment should preserve the shared host and compare a command-local, independently testable transition example against existing discovery on another command. Measure whether authors can avoid reopening the full domain while retaining direct transition tests.

## Controls and interruption

[The runner](../../tasks/pack-extension/command_panel.py) used five randomized blocks (seed 325) of two independent sessions. Repeats 4, 1 and 3 ran concurrently, followed by 2 and 5. Both arms used the same migration program, instructions, starter tests, offline packages, PostgreSQL archive, SDK a8bfd322, CLI e55ce398, gpt-6.2-sol through Codex CLI 0.177.3, 60,000 uncached-input-plus-output tokens and 2,700 seconds. The host treatment includes both the registration helper and moved state declarations. The experiment cannot separate their effects.

Before authoring, both starters passed baseline tests, returned 404 on the missing route after two migrations and passed the 38-check positive control with a simulated command. The [reference port](../../tasks/pack-extension/command-host/ExtendPack.cs) was excluded. The actual submissions ran on independent restores, with participant tests on separate databases. Finished requires controller completion, both passing grades, added tests and a submission document.

The temporary Linux execution helper was restored from release 0.177.1 by matching its archived SHA-256. A checkout change removed the local runner and freeze while the first batch was running. The input check stopped the second batch. The runner and freeze were reconstructed in an isolated worktree from the original revision, qualified sources, prior hashes and schedule. All six completed sessions were preserved. Only the four remaining slots were launched. The runner verified every dispatch against the same archived repeat with only the source manifest replaced. The audit reconciled transcript counters, saved patches and final production files using the [previous measurement method](../pack-extension-06/README.md#experimental-controls).
