# Stage 26 · Owner context and composite ordering

**All eight Cohesive authors used both new APIs in their first drafts.**
None built a temporary assignment array or a custom comparer. In every
matched pair Cohesive authors changed fewer lines in fewer regions.
All 16 drafts and 16 finals passed all 108 checks and reopened successfully.

[Requirement](../requirement.md) · [Protocol](protocol.md) · [SDK change](https://github.com/cohesivesystems/cohesive/commit/4f00ad8d94264132196e435bdf9791ac67af7467) · [Guide](guide.md) · [Index](index.md) · [Manifest](manifest.json) · [Delivery](delivery.json) · [Adoption](adoption.json) · [Submissions and scores](results/results.json) · [Measurements](measurements.json) · [Matched metrics](summary.json)

## Fresh paired comparison

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Passing drafts / passing finals | 8 / 8 | 8 / 8 |
| Inherited dashboard lines | 959 | 239 |
| Stage 26 additions / deletions | 728 / 115 | 172 / 8 |
| Stage 26 lines changed | 843 | 180 |
| Changed regions | 89 | 38 |
| Methods edited / added / dropped | 12 / 35 / 8 | 16 / 8 / 0 |
| Net application lines across stages 24–26 | 1,572 | 403 |
| Median KiB for 256 updates with all three reports | 1,422 | 1,229.8 |
| Writing tokens | 124,132 | 120,679 |
| Verification tokens | 42,639 | 34,864 |
| Charged tokens | 166,771 | 155,543 |
| Median charged per session | 19,434.5 | 19,804 |

Cohesive changed 79% fewer lines in 57% fewer regions. Net dashboard
growth was 74% smaller. Cohesive authors generally edited both the
constructor and Replace, accounting for the higher count of edited
methods. Allocation was lower in seven pairs, with a 14% lower median.
This interval measures changes and reports on an already populated
in-memory dashboard. It excludes backfill and database publication.

Lines changed sum additions and deletions relative to each stage 25
starter. Regions are diff hunks ignoring whitespace and blank lines.
Method signature changes can count as a removal and addition. The archive
checks cumulative net lines against each stage 23 source. These numbers
exclude SDK code and measure change scope, not human comprehension.

## How authors used the SDK

The [first Cohesive submission](results/Automatic-2-1-final.cs) separates
the stable load ID from the carrier that can change with each replacement.

```csharp
readonly IncrementalGroups<string, AssignedUnit, (string? Carrier, string? Pool)>.WithContext<string?> dispatchGroups =
    new((carrier, a) => (carrier, a.Pool));

static readonly GroupOrder<(string? Carrier, string? Pool)> dispatchOrder =
    GroupOrder<(string? Carrier, string? Pool)>.By(key => key.Carrier).ThenBy(key => key.Pool);
```

The eligibility check stays in the application. When a load loses
eligibility, passing null rows retracts the previously captured groups.

```csharp
dispatchGroups.Replace(loadId, current?.CarrierName,
    current is not null && current.Stops.Count >= 2 ? current.AdditionalEquipment : null);
```

All eight authors used native owner counts, conditional counts and the
distinct-owner threshold for unnamed units. The SDK preserves the
original assignment list as the input and captures selected keys and
values during replacement. The group order compares both fields
ordinally with nulls last. The [matched conventional solution](results/Conventional-2-1-final.cs)
retains carrier and eligibility with the previous assignments to undo
their contributions. Source review found no full-fleet reads in the new
update or report paths.

In the [earlier cohort](../README.md) every Cohesive author built a
temporary array and a comparer. Cohesive changed 311 lines then and 180
now, down 42%. The assembly, XML, guide and index changed together.
Separate cohorts cannot isolate the effect of the implementation from
the new documentation. The conventional totals also varied from 744 to
843 lines on identical packets.

## Cache reuse and effort

Cohesive used 6.7% fewer charged tokens overall, but each stack used
fewer in four pairs and the Cohesive median was slightly higher. Opening
requests cost Cohesive 21,232 more tokens, with lower cache reuse.
Later requests cost 32,460 fewer. Build-only sessions cost Cohesive
8,904 more and executable sessions cost 20,132 fewer. The eight pairs
share four underlying parents and run concurrently within a pair.
There is no consistent token advantage in this sample.

Reuse divides cached input by input for each interval. Charges are
uncached input plus output with no cache adjustment.
[First-request counters](initial_usage.json)

| Interval | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 139,808 | 130,048 | 93.02% | 9,760 | 640 | 10,400 |
| First | Cohesive | 140,456 | 109,568 | 78.01% | 30,888 | 744 | 31,632 |
| Later | Conventional | 2,325,477 | 2,192,736 | 94.29% | 132,741 | 23,630 | 156,371 |
| Later | Cohesive | 1,981,954 | 1,873,328 | 94.52% | 108,626 | 15,285 | 123,911 |
| All | Conventional | 2,465,285 | 2,322,784 | 94.22% | 142,501 | 24,270 | 166,771 |
| All | Cohesive | 2,122,410 | 1,982,896 | 93.43% | 139,514 | 16,029 | 155,543 |

## Individual pairs

Each cell shows charged tokens / lines changed / cumulative dashboard lines / changed regions.

| Parent / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 15,743 / 77 / 179 / 6 | 25,755 / 22 / 48 / 5 |
| 3 / 1 | build | 16,037 / 106 / 186 / 10 | 22,448 / 25 / 56 / 5 |
| 1 / 1 | exercise | 23,190 / 96 / 216 / 12 | 14,666 / 22 / 50 / 4 |
| 4 / 1 | build | 16,899 / 82 / 198 / 8 | 18,308 / 22 / 48 / 5 |
| 2 / 2 | build | 21,970 / 144 / 201 / 20 | 21,967 / 24 / 56 / 4 |
| 1 / 2 | build | 14,043 / 108 / 200 / 9 | 15,130 / 22 / 50 / 5 |
| 4 / 2 | exercise | 27,859 / 130 / 187 / 13 | 15,969 / 21 / 47 / 5 |
| 3 / 2 | exercise | 31,030 / 100 / 205 / 11 | 21,300 / 22 / 48 / 5 |

All eight executable reviews recorded a successful scratch run. One
author per stack corrected a scratch compilation failure. No production
code changed during verification. No sessions were replaced and no
checks were blocked. All eight Cohesive threads loaded only the staged
AGENTS.md. Conventional sessions had no project instructions.

## Qualification and reproduction

Both [references](references.json) passed and reopened. All 16 unchanged
starters stopped at the missing Dispatch method. The original four
[planted defects](faults.json) and two additional faults for ignored
context and reversed null placement failed at their intended checks.

Use the [stage 26 environment](../README.md) with this directory first on
the Python path. Use the original stage 26 run as previous and a fresh
copy of its feed with the Relations DLL and XML from the [SDK pin](sdk.txt).
Run contextual_controls.py with references, controls and faults. Compare
faults and references with the archive. Run contextual_study.py with
prepare, compare manifests, then run validate and probe. For a separately
authorized repeat use live, grade and export. Copy the exported results
to an analysis checkout. Run contextual_results.py with the run directory
and check_contextual.py to verify the archive. Raw logs and prompt packets
stay local.
