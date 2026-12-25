# Shared samples by default for Load Search and Route Search

**All 16 first drafts and all 16 final applications passed 42 checks and fresh-process readback.** No author changed the application after sealing the draft. Cohesive required 44.8% fewer added and deleted lines but used 17.9% more charged tokens than conventional C#.

| Stage 15, eight GPT sessions per arm | Conventional C# | Cohesive |
|---|---:|---:|
| First drafts passing | 8/8 | 8/8 |
| Final applications passing | 8/8 | 8/8 |
| Added plus deleted lines | 143 | 79 |
| Changed regions per application | 3–9 | 4–5 |
| Median changed members | 2.5 | 4 |
| Drafting tokens | 94,895 | 100,693 |
| Verification tokens | 19,656 | 34,406 |
| Total charged tokens | 114,551 | 135,099 |
| Opening uncached input | 30,128 | 29,224 |
| Total excluding opening uncached input | 84,423 | 105,875 |

Conventional C# used fewer tokens in six of eight pairs. Verification accounted for 14,750 of the 20,548 extra tokens on Cohesive (71.8%). Every author ran one successful build. Five Cohesive authors also ran offline examples. No conventional author ran a corresponding example. The comparison includes that difference in verification effort. Smaller edits on Cohesive still touched more members at the median, so line count alone gives an incomplete picture of change scope.

## What happened during verification?

| Cohesive only | [Opt-in sharing](../shared/README.md) | Default sharing |
|---|---:|---:|
| Authors running previews | 6/8 | 5/8 |
| Authors who retried | 4/6 | 2/5 |
| Completed preview commands | 17 | 7 |
| Unknown-source errors | 3 | 0 |
| Source row-limit errors | 5 | 0 |
| Verification tokens | 45,215 | 34,406 |

All five preview users used the default constructor and eventually succeeded. One omitted required sample tables and another omitted the limits argument in temporary verification code. The environment rejected one shell command before execution. It is excluded from completed commands.

Cohesive verification cost fell 23.9% from the opt-in run, while its drafting cost rose by 14,565 tokens. Conventional cost also varied between cohorts. The guide and SDK changed together and preview use was voluntary. No author triggered the new limit diagnostic, so only the SDK tests demonstrate what happens at overflow. This small comparison cannot establish whether the message shortens recovery.

## What changed

The [new SDK](https://github.com/cohesivesystems/cohesive/commit/219beacd06674698cc36fccb55511fd7c3035ee2) accepts the union of both plans' sample tables by default. Each preview selects its own inputs. Duplicate registrations and missing required tables still fail. Use `RootedSamples.Strict()` to catch unused tables. `RootedSamples.Shared()` remains valid.

`SourceRows` bounds both physical matches and the rows produced along each relationship path. Two loads can reference one customer and produce two path rows. The diagnostic now identifies the table or path, the current limit and the minimum needed at the point of failure. Later rows can require more. The [guide](SDK.md) recommends starting with normal application limits.

## Design and limits

We repeated the [stage 15 protocol](../protocol.md) with four matched stage 14 starter pairs, twice each. Load Search hides cancelled stops. Route Search uses dispatch visibility independently of cancellation. Both references passed all 42 checks and fresh-process readback. All eight unchanged starters failed EV-15-1. The [manifest](manifest.json) fixes the projects, task, model, order, prior implementations, scorer and budgets. Only the Cohesive.Relations assembly, its XML documentation and the guide changed from the [opt-in comparison](../shared/README.md).

Each author had 60,000 charged tokens and 45 minutes across drafting and verification. The draft was sealed before any builds. The hidden grader assessed each draft and final application separately. The two observations per session and repetitions per starter are correlated. Charged tokens count uncached input plus output. Removing opening uncached input is a sensitivity check, not a cache-controlled estimate.

[Verification counters](preview-usage.json) use the [same classifier](../shared/preview_usage.py) as before. It counts completed commands containing `dotnet run` and uses exit status and diagnostic text. It cannot count commands the environment rejected before execution. A successful command alone does not establish correctness. The [hidden grades](results/results.json) assess application behavior separately.
## Reproduction

Use the [original visibility environment](../README.md#reproduction). Set MATCHED to the matched study directory, ORIGINAL to the original verified public-plan input tree, PREVIOUS to the original visibility run and BIN to the Release net10.0 output of Cohesive.Relations at the [SDK pin](https://github.com/cohesivesystems/cohesive/commit/219beacd06674698cc36fccb55511fd7c3035ee2). Use the trusted MATRIX and BINARY. Use fresh FEED, CONTROLS and RUN directories. The first command checks the archived results offline.

```sh
export PYTHONPATH="../shared:$PYTHONPATH"
python3.13 report_defaults.py
python3.13 ../shared/feed.py "$MATCHED" "$ORIGINAL" "$BIN" "$FEED"
python3.13 ../qualify_visibility.py "$MATCHED" "$FEED" "$MATRIX" "$CONTROLS"
python3.13 default_study.py prepare "$MATCHED" "$ORIGINAL" "$PREVIOUS" "$FEED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
python3.13 default_study.py validate "$MATCHED" "$ORIGINAL" "$PREVIOUS" "$FEED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
```

Validation requires the exact frozen bytes. Only use live with separate authorization. For a fresh run call default_study.py with the same arguments replacing validate with live, grade and export in order. The original run graded pairs as they finished. Build the existing quality profiler before export. Run ../shared/preview_usage.py on RUN with a new output file. Retain raw logs locally.
