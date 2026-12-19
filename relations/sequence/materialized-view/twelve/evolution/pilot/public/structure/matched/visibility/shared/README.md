# Shared offline previews for Load Search and Route Search

**Shared samples solved the unrelated-table error where used. Overall verification cost did not fall.** All 16 final applications passed 42 checks and fresh-process readback. Four Cohesive authors used the new factory, two ran previews without it and two only built their applications. Conventional authors all built and none ran dotnet run.

| Eight sessions per arm | Conventional C# | Cohesive |
|---|---:|---:|
| First drafts passing all checks | 8/8 | 7/8 |
| Final applications passing all checks | 8/8 | 8/8 |
| Added plus deleted lines | 176 | 78 |
| Changed regions per application | 6–9 | 4–5 |
| Drafting tokens | 112,152 | 86,128 |
| Verification tokens | 22,766 | 45,215 |
| Total charged tokens | 134,918 | 131,343 |
| Opening uncached input | 45,488 | 25,128 |
| Total excluding opening uncached input | 89,430 | 106,215 |

One [Cohesive draft](results/Cohesive-4-1-draft.cs#L90) gave the shared helper a RootedBranch of Stop. The compiler returned CS1503. The author corrected it to [RootedChildren of Load and Stop](results/Cohesive-4-1-final.cs#L90) and rebuilt successfully. The first build blocked all 42 checks for that draft. No executed behavioral check failed. The other 15 final submissions matched their own first drafts exactly.

The observed total favors Cohesive by 2.6%. Its opening cache advantage of 20,360 tokens exceeded the 3,575-token overall difference. Excluding opening uncached input, Cohesive used 8.5% fewer drafting tokens and 18.8% more total tokens. Neither figure estimates cost under identical caching. [Session results](results/results.json) include phase counters, scope and grade details.

## Did the preview change help?

| Cohesive verification | [Previous](../README.md) | Shared SDK rerun |
|---|---:|---:|
| Authors running previews | 8/8 | 6/8 |
| Authors needing retries | 4/8 | 4/6 preview users |
| Preview commands | 16 | 17 |
| Unknown-source errors | 5 | 3 |
| Row-limit errors | 2 | 5 |
| Verification tokens | 42,980 | 45,215 |

Both strict-mode preview users hit unknown-source errors. None of the four shared-mode users did. All six eventually got a successful preview. Two shared-mode users had to adjust their sample limits or fix temporary code. One strict-mode user took seven commands to succeed. The two users who previewed without the factory never had its literal example returned in recorded command output. These [observations](preview-usage.json) describe self-selected behavior. They do not establish an independent treatment effect.

Verification still cost 98.6% more than fresh conventional C# and 5.2% more than the previous Cohesive cohort. The next diagnostic target is a source-row limit error on the customer path while authors try to test stop visibility with tiny preview budgets. A useful diagnostic would show which path consumed the budget, how many rows it needed and which limit to change.

## What changed

[SDK PR #979](https://github.com/cohesivesystems/cohesive/pull/979) adds an opt-in dataset for multiple compiled relations. [The SDK implementation](https://github.com/cohesivesystems/cohesive/blob/10f93275049f7cca3546b9a4683289a332adc552/src/Cohesive.Relations/Authoring/RootedPreview.cs) selects tables separately on each invocation. Finish registering rows before running the previews.

```csharp
var samples = RootedSamples.Shared()
    .Add(carriers).Add(customers).Add(stops).Add(facilities).Add(aliases)
    .Add<Equipment>().Add<EquipmentType>().Add<EquipmentAssignment>()
    .Add<AccountManager>().Add<Preferences>().Add<Profile>()
    .Add<Shipment>().Add<TrackingEvent>().Add<DispatchNote>();

var loadPage = await LoadSearch.Plan.PreviewAsync(loads, samples, limits);
var routePage = await LoadSearch.RoutePlan.PreviewAsync(loads, samples, limits);
```

The main plan can match a carrier change. The route plan returns an empty affected set for the same registered carrier. Unregistered types still fail. Missing required tables still fail, even when the caller expects no matches. Use an explicit empty registration for an empty table. Duplicate registrations and row limits still apply. The original constructor remains strict.

The [disconnected consumer](Shared.cs.txt) exercised both plans using one dataset with opposite stop visibility, a customer alias and a main-only carrier. The [reference controls](../qualify_visibility.py) passed all 42 checks and cold readback on both stacks. Each of the eight unchanged starters passed the 38 inherited checks and failed EV-15-1, as before.

## Comparison design

The [original protocol](../protocol.md) applies. The [rerun](rerun.py) keeps both arms' stage 14 applications, instructions, projects, schemas, offline dependencies other than Cohesive.Relations, controller, budgets and grading code fixed. Only the Relations DLL, XML documentation and [Cohesive guide](SDK.md) changed. This evaluates the SDK and guide together. The treatment cannot isolate the API from its documentation. No application had to call the preview API in production.

Each of four starter pairs was repeated twice in fresh sessions. A session shared 60,000 charged tokens and 45 minutes across a sealed pre-build draft and verification. Charged tokens are uncached input plus output. Draft and final applications ran separately in isolated PostgreSQL and MongoDB fixtures. The two checkpoints within a session and the repetitions on each base are correlated.

[Preview observations](preview_usage.py) count completed commands containing dotnet run, using their exit status and diagnostic text. Explicit factory use means RootedSamples.Shared() appeared in a verification command or edit. Tool output, including the guide itself, cannot trigger that indicator. A successful command does not establish the coverage of an author's temporary checks. The independent grader determines correctness.

## Reproduction

Use the [original visibility environment](../README.md#reproduction). Set MATCHED to the matched study directory, ORIGINAL to the original verified public-plan input tree, PREVIOUS to the original visibility run and BIN to the Release net10.0 output of Cohesive.Relations at the [SDK pin](https://github.com/cohesivesystems/cohesive/commit/10f93275049f7cca3546b9a4683289a332adc552). Use the trusted MATRIX and BINARY. Use fresh FEED, CONTROLS and RUN directories. The first command checks the archived results offline.

```sh
python3.13 compare.py
python3.13 feed.py "$MATCHED" "$ORIGINAL" "$BIN" "$FEED"
python3.13 ../qualify_visibility.py "$MATCHED" "$FEED" "$MATRIX" "$CONTROLS"
python3.13 rerun.py prepare "$MATCHED" "$ORIGINAL" "$PREVIOUS" "$FEED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
python3.13 rerun.py validate "$MATCHED" "$ORIGINAL" "$PREVIOUS" "$FEED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
```

Validation requires the exact frozen bytes. Only use live with separate authorization. For a fresh run call rerun.py with the same arguments replacing validate with live, grade and export in order. The original run graded pairs as they finished. Build the existing quality profiler before export. Run preview_usage.py on RUN with a new output file. Retain raw logs locally.
