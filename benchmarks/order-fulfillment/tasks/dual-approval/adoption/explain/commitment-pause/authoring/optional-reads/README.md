# Warehouse pause with guarded PointRead access

**Three of four applications passed all 28 independent checks, down from four in #373.** Three authors edited the application. All three used a direct guarded flag and passed their first development export. All four authors in [#373](../operation-results/README.md) had encountered an optional Boolean error.

## What changed

The [published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-db76eb0b) uses C# nullable flow to recognize a guard on the same read. It lowers the guarded member through existing Process expressions. The second CLI author used the shorter form in reservation, expiry and approval.

```csharp
// #373 second CLI submission
if (setting.Entity == null || setting.Entity.Paused == true)
    return PartnerAdmission.Conflict;

// Fresh second CLI submission
if (policy.Entity == null || policy.Entity.Paused)
    return PartnerAdmission.Conflict;
```

In both cases an absent policy blocks a new commitment. No author chose the alternative `policy.Entity?.Paused ?? true`.

**Controlled check.** On a separate copy of the #373 second CLI text patch, remove only the three `== true` comparisons on guarded flags. The old SDK reported `expr.result.typeMismatch`. The updated SDK [passed preflight](guard-check.json) on identical application source, then [passed 28/28 live checks](guard-live.json). This isolates support for the expression. The fresh sessions below measure what authors did independently.

## Matched sessions

[Protocol](protocol.md) · [Pins](pins.json) · [Frozen grades](results.json) · [Changes and diagnostics](comparison.json) · [Trace review](observations.json) · [Reproduction](REPRODUCE.md)

| Frozen patch | #373 | Common checks | Second site | Charged before first edit, old → new | Total charged, old → new |
|---|---:|---:|---|---:|---:|
| [1 source](submissions/1-source.patch) | 28/28 | 14/27 | Failed | 50,080 → No edit | 60,050 → 62,649 |
| [1 CLI](submissions/1-cli.patch) | 28/28 | 27/27 | Passed | 40,077 → 34,165 | 60,427 → 60,884 |
| [2 CLI](submissions/2-cli.patch) | 28/28 | 27/27 | Passed | 35,598 → 37,923 | 62,810 → 61,560 |
| [2 source](submissions/2-source.patch) | 28/28 | 27/27 | Passed | 31,799 → 38,863 | 62,143 → 62,596 |

The first source turn printed the guide and used 27 shell commands, including XML documentation searches and a reflection program under `/tmp`. It reached cutoff with an empty patch. The unchanged starter passed the 14 inherited checks. Its missing pause endpoint returned 404 and prevented the new behavior from being demonstrated at either site. This slot has no evidence about the new syntax.

All three edited applications retained the shared 202/204 mapping and wrote startup SQL for the policy row. None adopted `AddPostgresPartition`. No CLI invocation was observed. The guide was printed in every turn. Each edited submission changed six production files across 22–25 zero-context hunks.

Two authors used `.Set(row => row.Paused, (_, input) => input.Paused)` and saw a Boolean-to-`Field<bool>` compiler error. Both supplied an explicit update ID to proceed. Two #373 authors saw the same diagnostic. On this SDK the ordinary property selector accepts a constant without an ID, while an input-dependent assignment requires one.

## Verification and effort

Both CLI authors added HTTP tests. [Separate runs](postrun.json) on isolated restored fixtures passed their existing offline suites. The second CLI HTTP suite passed. The first CLI suite suspended the proposer, then updated capabilities without reactivating the account. Line 228 expected 409 and received 403. No author submitted the requested `HANDOFF.md`. The independent grades cover application behavior only.

| Four turns | #373 | Guarded reads |
|---|---:|---:|
| Uncached input | 207,199 | 216,114 |
| Output | 38,231 | 31,575 |
| Charged | 245,430 | 247,689 |
| Completed shell commands | 101 | 100 |
| Recorded bytes before first edit or cutoff | 622,142 | 763,094 |
| All recorded shell bytes | 736,919 | 895,060 |
| Missing command outputs | 1 | 5 |

The first edit reading is the last metered update before the completed production write. The no-edit turn contributes its full shell output to the pre-edit total. The three matched slots with edits in both rounds charged 185,380 → 185,040 tokens. Every turn crossed the same 60,000 uncached input plus output limit. The meter includes each full crossing event. These observations do not establish savings in completion cost or an advantage for either arm.
