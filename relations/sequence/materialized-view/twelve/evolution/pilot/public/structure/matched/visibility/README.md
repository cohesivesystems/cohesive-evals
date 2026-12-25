# When Load Search and Route Search disagree

**The shared relation survived the split.** Both stacks produced correct first drafts in all eight sessions per stack. Cohesive expressed each view's policy once and used 44.4% less application line churn. Conventional C# cost fewer charged tokens in all eight pairs. The narrowest difference was just 34 tokens.

| Across eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| First drafts passing all 42 checks and readback | 8/8 | 8/8 |
| Inherited first-draft checks passed | 304/304 | 304/304 |
| New first-draft checks passed | 32/32 | 32/32 |
| Final applications passing all checks and readback | 8/8 | 8/8 |
| Added plus deleted lines | 144 | 80 |
| Changed regions per application | 3–9 | 4–5 |
| Drafting tokens | 96,211 | 104,303 |
| Verification tokens | 21,308 | 42,980 |
| Total charged tokens | 117,519 | 147,283 |

All final submissions matched their own pre-build drafts byte for byte. The [archived evidence](results/results.json) contains each phase's cost, grade and change profile. There were no inherited regressions or observed differences in repair rates. These four starter pairs give limited evidence about future defect rates.

### Where the extra tokens went

Cohesive used **25.3% more charged tokens**. Verification accounted for 21,672 of the 29,764 additional tokens (72.8%). Every author successfully built Search.cs. All eight Cohesive authors also ran offline examples. Conventional authors issued no dotnet run commands. Four Cohesive authors needed retries. Across 16 preview commands there were eight successes, five unknown-source errors, two row-limit errors and one missing traversal registration. Every author who hit an error eventually got a successful preview. Those failures concerned temporary verification code.

The opening cache also affected the comparison. Conventional starter 4, repetition 2 opened with just 182 uncached tokens. Cohesive starter 3, repetition 2 opened with 9,797. Subtracting opening uncached input from all sessions leaves 66,083 drafting tokens for conventional C# and 65,351 for Cohesive. Across both turns the corresponding totals are 87,391 and 108,331. This sensitivity check does not remove later caching effects or establish what either stack would cost under a common verification strategy.

A practical follow-up is to check both compiled plans against a shared sample data set, supplying each only the sources it uses. Test whether this reduces preview retries without hiding missing inputs. The present results establish a difference in author effort, not a difference in observed correctness.

### Where the policies live

In [Cohesive starter 2, repetition 1](results/Cohesive-2-1-final.cs#L37), the two callers select their own predicates.

```csharp
// Route Search
var visits = Visits(loads, customer, s => !s.RouteHidden);

// Load Search
var visits = Visits(loads, customer, s => !s.Cancelled);
```

[The shared helper](results/Cohesive-2-1-final.cs#L90) uses the expression in the relation. Cohesive derives page acquisition and incremental ownership from this filtered collection.

```csharp
var stops = loads.Children<Stop>(s => s.LoadId).Where(isVisible);
```

Seven Cohesive authors used this pattern. [One](results/Cohesive-1-2-final.cs#L36) filtered at each caller and passed the collection to the shared helper. Each output's rule is declared once in both designs.

All eight conventional authors chose the same policy in SQL and again in C# for event images. [Starter 2, repetition 1](results/Conventional-2-1-final.cs#L314) used the following two expressions.

```csharp
readonly string visibleStops = useRouteVisibility ? " and not s.route_hidden" : " and not s.cancelled";

// In the stop event handler
.Where(s => useRouteVisibility ? !s.RouteHidden : !s.Cancelled)
```

The conventional implementations reused the SQL choice across the page query and both reverse lookups. The practical difference here is whether the author has to keep a second representation consistent for change events. Counting four independent SQL and event predicates as in the earlier cancellation cohort would overstate duplication in these submissions.

## What changed

[Dispatch now controls its own manifest](requirement.md). Load Search includes a stop when Cancelled is false. Route Search includes it when RouteHidden is false. The two flags are independent. For example, a driver can still see a cancelled pickup until dispatch acknowledges it. A planned stop can remain off the driver's manifest even when the customer sees it.

| Cancelled | RouteHidden | Load Search | Route Search |
|---|---|---|---|
| No | No | Visible | Visible |
| No | Yes | Visible | Hidden |
| Yes | No | Hidden | Visible |
| Yes | Yes | Hidden | Hidden |

Both outputs retain the load even if no stops are visible. The filter must run before the stop limit and dependent reads. A change to a visible image refreshes its owner even when the projected value does not change.

## Independent checks

The [driver](visibility.py) verifies the pinned stage 14 project before adding the new schema and [four checks](Visibility.cs.txt). The inherited route fixtures now set both flags together to preserve their original expectations. The new cases use explicit expected documents and refresh sets, independent of the candidate. All 42 checks and a fresh process reading the persisted documents without source access are required.

| Check | What would fail |
|---|---|
| EV-15-1 | Backfill disagrees with any cell of the visibility table |
| EV-15-2 | A facility rename or alias insertion refreshes the wrong loads, even if displayed values happen to be right |
| EV-15-3 | Dispatch acknowledgement, a move across owners with both flags changing, or restoring a cancelled visit to the manifest refreshes the wrong owner |
| EV-15-4 | Either view counts hidden rows or requests the other view's facility, or a 101st manifest stop corrupts the published documents on overflow |

[Qualification](qualify_visibility.py) used two small adaptations of starter 1 and all eight unchanged applications. An initial fixture used unequal SQL row widths. PostgreSQL rejected it before scoring. The corrected version passed both adaptations, including readback. Every unchanged starter passed the inherited 38 checks and then exposed a held stop in route A at EV-15-1.

Three [separate control mutations](omissions.json) in the conventional reference retained the correct forward query. Reverting just facility or alias routing refreshed A and C instead of B and C. Reverting stop-event routing skipped B on acknowledgement. The Cohesive reference derives these paths from the filtered child collection. These controls test scorer sensitivity and are excluded from the author results.

## Study design and limits

The [protocol](protocol.md) and [manifest](manifest.json) fix the task, input hashes and schedule. Four pairs of [stage 14 applications](../broad/results/) came from GPT authors extending reviewed stage 13 starters. Each had a primary pass on the earlier suite. This cohort deliberately starts from shared visit implementations. It is separate from the cumulative stage 11 starters used in the [cancellation study](../prevention/README.md). Differences between the studies cannot be attributed solely to the new requirement.

Two repetitions per pair reversed within-pair order. Each fresh gpt-6.2-sol session had a 60,000 charged-token and 45-minute budget shared across two turns. The controller sealed Search.cs and the first-turn transcript hash before releasing the verification prompt. Both checkpoints ran independently on isolated PostgreSQL and MongoDB stores after each pair finished, without feedback to authors. Concurrent grading and authoring make timing comparisons descriptive. A failed check stops the suite. Only executed checks count toward regression rates.

Charged tokens are uncached input plus output. Verification cost excludes first-turn usage. Line churn counts additions plus deletions against the actual starter. Regions are zero-context Git hunks ignoring whitespace and blank lines. The [Roslyn profiler](../quality/Program.cs) tracks changed members by signature and tokens, so signature changes can count as both removal and addition. These measures cover submitted application code. Host schema changes, SDK internals, generated files and temporary verification examples are outside the counts.

## Reproduction

Use the [public-plan environment](../../../README.md). From this directory set MATCHED to the parent directory and prepend this directory, ../prevention, ../defects and the parent to PYTHONPATH in that order. Use the trusted stage 14 MATRIX, LOCKED inputs and pinned BINARY. Use fresh scratch paths for CONTROLS, MUTATIONS and RUN. The first command checks the committed evidence offline.

```sh
python3.13 check_visibility.py
python3.13 qualify_visibility.py "$MATCHED" "$LOCKED" "$MATRIX" "$CONTROLS"
python3.13 omissions.py "$MATCHED" "$LOCKED" "$MATRIX" "$MUTATIONS"
python3.13 visibility_study.py prepare "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
python3.13 visibility_study.py validate "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
```

Only use live with separate cohort authorization. For a fresh replay, run grade after dispatch completes. Build the local profiler before export. Keep raw transcripts and command logs local.

```sh
python3.13 visibility_study.py live "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
python3.13 visibility_study.py grade "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
dotnet build ../quality/Profile.csproj
python3.13 visibility_study.py export "$MATCHED" "$LOCKED" "$MATRIX" "$BINARY" "$CONTROLS" "$RUN"
```
