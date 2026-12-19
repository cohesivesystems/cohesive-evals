# Stage 25 · Native owner-aware aggregation

**Every Cohesive author used both new measures and left Replace unchanged.**
Across eight pairs, Cohesive authors changed 59 lines to conventional
C#'s 330, a reduction of 82%. They touched fewer regions in every pair.
All 16 drafts and 16 finals passed all 101 independent checks and reopened.

[Requirement](../requirement.md) · [Protocol](protocol.md) · [SDK change](https://github.com/cohesivesystems/cohesive/commit/3f605496b691ced2c1187d04d42865172cc58b5d) · [Guide](guide.md) · [Index](index.md) · [Manifest](manifest.json) · [Delivery](delivery.json) · [Adoption](adoption.json) · [Submissions and scores](results/results.json) · [Measurements](measurements.json) · [Matched summary](summary.json)

## What changed in the application

The [first Cohesive author](results/Automatic-2-1-final.cs) added two
measure fields, initialized them alongside the original counts and added
one snapshot projection. The existing accumulator already receives
complete replacements for one load at a time.

```csharp
loads = groups.CountOwners();
sharedUnits = groups.CountDistinctByOwnerThreshold(a => a.EquipmentId, minimumOwners: 2);
```

```csharp
public IReadOnlyList<(string? Pool, int Loads, int SharedUnits)> Contention() =>
    groups.Snapshot((pool, counts) => (Pool: pool, Loads: counts[loads], SharedUnits: counts[sharedUnits]));
```

Two assignments on one load contribute one owner. A second load sharing
that equipment in the same pool crosses the threshold. The SDK captures
one membership per owner, group, measure and selected value at replacement
time. Retraction uses those captured contributions. No Cohesive author
maintained a parallel membership index. The [matched conventional author](results/Conventional-2-1-final.cs)
deduplicated the pools and units in each load while adjusting existing
totals. Review of changed loops and queries found no full-fleet scans.

## Fresh matched comparison

| Eight sessions per stack | Conventional C# | Cohesive |
|---|---:|---:|
| Passing drafts / passing finals | 8 / 8 | 8 / 8 |
| Stage 24 lines inherited | 717 | 180 |
| Stage 25 additions / deletions | 286 / 44 | 59 / 0 |
| Stage 25 lines changed | 330 | 59 |
| Changed regions | 81 | 24 |
| Methods edited / added / dropped | 9 / 22 / 12 | 8 / 8 / 0 |
| Net application lines across both stages | 959 | 239 |
| Median KiB for both reads after 256 updates | 548 | 626 |
| Writing tokens | 104,897 | 95,203 |
| Verification tokens | 27,047 | 33,525 |
| Total charged tokens | 131,944 | 128,728 |
| Median charged per session | 16,612.5 | 16,802 |

The same eight stage 24 starter pairs, prompts and verification modes were
used as in the [previous comparison](../README.md). Four underlying stage
23 pairs each yielded two stage 24 implementations. All eight executable
reviews recorded successful scratch runs. No production source changed
between draft and final. There were no replacements, blocked checks or
observed escaped defects. The controller confirmed only the staged AGENTS.md
for all eight Cohesive authors and no project instructions for conventional C#.

Lines changed sum additions and deletions. Net lines compare the final
application to its stage 23 parent, excluding SDK internals. Regions are
diff hunks ignoring whitespace and blank lines. A signature change can
register as a removed method and an addition. These measures quantify the
scope of edits. Human comprehension was not tested.

In the earlier cohort all eight Cohesive authors built a second membership
index and changed 599 lines. This time they changed 59. The DLL, XML,
guide example and index entry changed together, so this historical contrast
cannot isolate the library change from its discovery aids.

The median allocation was 14% higher for Cohesive. It allocated fewer
bytes in two pairs. The parity check here is the 16 MiB ceiling for both
reports on 256 replacements in a fleet of 10,000 loads. It excludes
initial construction and database publication.

## Cache and effort

Cohesive used fewer charged tokens in six pairs and 2.4% fewer in total.
Opening requests cost 15,871 more in aggregate, with lower cache reuse.
Later requests cost 19,087 fewer. Reuse divides cached input by input for
the interval. Charged usage is uncached input plus output. No adjustment
was made for cache hits. With concurrent sessions, repeated parents and
a slightly higher Cohesive median, the token difference is inconclusive.

[First-request counters](initial_usage.json)

| Interval | Stack | Input | Cached | Reuse | Uncached | Output | Charged |
|---|---|---:|---:|---:|---:|---:|---:|
| First | Conventional | 137,128 | 122,880 | 89.61% | 14,248 | 613 | 14,861 |
| First | Cohesive | 137,584 | 107,520 | 78.15% | 30,064 | 668 | 30,732 |
| Later | Conventional | 1,874,230 | 1,772,457 | 94.57% | 101,773 | 15,310 | 117,083 |
| Later | Cohesive | 1,905,739 | 1,819,587 | 95.48% | 86,152 | 11,844 | 97,996 |
| All | Conventional | 2,011,358 | 1,895,337 | 94.23% | 116,021 | 15,923 | 131,944 |
| All | Cohesive | 2,043,323 | 1,927,107 | 94.31% | 116,216 | 12,512 | 128,728 |

## Individual pairs

Each cell shows charged tokens / lines changed / net lines across stages 24–25 / changed regions.

| Parent / repeat | Verification | Conventional C# | Cohesive |
|---|---|---:|---:|
| 2 / 1 | exercise | 16,070 / 31 / 108 / 8 | 20,494 / 7 / 28 / 3 |
| 3 / 1 | build | 13,873 / 40 / 116 / 13 | 11,394 / 7 / 33 / 3 |
| 1 / 1 | exercise | 21,443 / 49 / 130 / 10 | 20,849 / 8 / 30 / 3 |
| 4 / 1 | build | 19,776 / 46 / 122 / 10 | 19,426 / 7 / 28 / 3 |
| 2 / 2 | build | 12,935 / 42 / 125 / 11 | 19,430 / 8 / 34 / 3 |
| 1 / 2 | build | 12,970 / 43 / 118 / 11 | 10,851 / 8 / 30 / 3 |
| 4 / 2 | exercise | 17,722 / 35 / 115 / 7 | 12,106 / 7 / 28 / 3 |
| 3 / 2 | exercise | 17,155 / 44 / 125 / 11 | 14,178 / 7 / 28 / 3 |

## Qualification and reproduction

Both [references](references.json) passed and reopened. All 16 unmodified
starters reached EV-25-1, then failed on the missing method. All four
[seeded defects](faults.json) failed at their intended checks.

Prepend this directory to the [parent environment](../README.md) and use
the original stage 25 run as previous. Update only the Relations assembly
and XML in a copy of the feed using the [SDK pin](sdk.txt). Run
owner_controls.py with references, controls and faults. Compare faults
with the archive. Run owner_study.py with prepare, compare manifests,
then validate and probe. For a separately authorized repeat, run live,
grade and export. Copy exported results to an analysis checkout. Use
owner_results.py with the local run path and check_owners.py to validate.
Raw transcripts and prompt packets stay local.
