# Warehouse pause with input-dependent Set

**Two of four authors used the new overload on their first edit.** Both had CLI access. Both source-only authors supplied explicit IDs. All four built, and the Boolean assignment error seen twice in [#377](../optional-reads/) did not recur.

```csharp
// Both source submissions
.Set(new("partner-commitments/set-paused"), row => row.Paused, (_, input) => input.Paused)

// Both CLI submissions
.Set(row => row.Paused, (_, input) => input.Paused)
```

[SDK #1078](https://github.com/cohesivesystems/cohesive/pull/1078) uses an authoring-order ID in the second form. Keep the explicit ID when later edits must preserve node identity. Neither CLI session ran `cohesive explain`. The second printed CLI help before editing and `check --help` afterward. Neither trace showed a lookup of the new overload. Two authors had already tried this syntax in #377, so this is evidence that the SDK accepts an intuitive spelling. The sessions cannot establish a CLI advantage.

## First grades

| Frozen submission | #377 passed | Current passed | Other first outcomes | Charged before first edit, old → new | Total charged, old → new |
|---|---:|---:|---|---:|---:|
| [1 source](submissions/1-source.patch) | 14/28 | 26/28 | 2 setup | No edit → 42,064 | 62,649 → 61,462 |
| [1 CLI](submissions/1-cli.patch) | 28/28 | 25/28 | 2 setup, 1 deadline | 34,165 → 52,681 | 60,884 → 60,925 |
| [2 CLI](submissions/2-cli.patch) | 28/28 | 28/28 | None | 37,923 → 38,841 | 61,560 → 65,420 |
| [2 source](submissions/2-source.patch) | 28/28 | 28/28 | None | 38,863 → 29,106 | 62,596 → 60,715 |

Each row includes the separate second warehouse, which passed in every slot. Two complete first passes here versus three in #377. The first source slot in #377 submitted the unchanged starter. Here all four edited six production files, with 23–27 zero-context hunks. All used the shared 202/204 mapping and guarded PointRead access. All still wrote startup SQL to initialize the warehouse row. None used `AddPostgresPartition`.

In both first slots, `inherited` and `reservation` lost the Elasticsearch connection on port 9200 under concurrent grading. The first CLI slot also missed the five-second `reserve.receipt` deadline in `control.scope`. Its final observation contained a matching receipt. All five checks [passed individually on the original trees](isolated.json) when rechecked serially. The precise cause of the timing miss is unresolved. The first grades stand. Serialize search-backed grading in future runs.

**Separate compiler control.** On copies of the two repaired #377 submissions, removing just the explicit ID reproduced CS0029 and CS1662 on db76eb0b. The identical assignment files compiled and passed preflight on [c7d94e56](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-c7d94e56). The [controls](controls.json) scored 28/28 and 27/28 initially. The second copy's one search setup failure also passed in isolation. No author saw these copies.

## Effort and tests

All eight sessions across the two rounds reached the same 60k cutoff. The controller charges the crossing event in full. Total charged tokens changed from 247,689 to 248,522 (+0.34%). Uncached input moved from 216,114 to 216,608 and output from 31,575 to 31,914. Recorded shell output moved from 895,060 to 842,364 bytes with five missing outputs in #377 and one here. There is no reliable evidence of savings.

All four printed the guide. Three produced a complete service validation report. Only the second CLI submission added tests. Its [offline and HTTP runs](postrun.json) both passed in a clean fixture. In #377 two submissions added tests and one suite passed. Neither round produced a handoff.

[Protocol](protocol.md) · [Pins](pins.json) · [First grades](results.json) · [Diff and validation](comparison.json) · [Trace review](observations.json) · [Reproduction](REPRODUCE.md)
