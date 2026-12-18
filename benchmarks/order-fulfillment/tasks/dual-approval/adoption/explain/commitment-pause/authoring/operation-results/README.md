# Warehouse pause with shared 202 and 204 outcomes

**The blocked [#370 submission](../starter-guide/submissions/2-source.patch) passed all 28 checks unchanged on [SDK 6fb796f0](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-6fb796f0).** The [replay](replay.json) reconstructed the original tree hash before applying the same patch to the new starter. It also passed the development export. The original setup failure remains in [#370](../starter-guide/README.md).

## Four fresh authors

All four applications passed all 28 independent checks, up from three in #370. All four kept the same enum and declared both statuses. All four prior authors encountered `services.subjectSuccessConflict`. None of the new captured reports contained it. Three prior authors split the outcomes to get past registration.

```csharp
// From 2 source. Existing commands return Accepted. Pause and resume return SettingApplied.
.Subjects<PartnerAdmission>(new("fulfillment.write"), TimeSpan.FromSeconds(5), r => r
    .Accepted(PartnerAdmission.Accepted)
    .Conflict(PartnerAdmission.Conflict)
    .NoContent(PartnerAdmission.SettingApplied)
    .NotFound(PartnerAdmission.UnknownOrder)
    .Forbidden(PartnerAdmission.Forbidden),
    read: new("fulfillment.read"),
    access: new("demo", new(FulfillmentDomain.PartitionField), membership),
    inputs: InputValidator.Create(o => o.UseDataAnnotations()))
```

[Cohesive #1066](https://github.com/cohesivesystems/cohesive/pull/1066) selects the success from explicit Process returns at registration. Each route advertises one empty success. A Process that could return both, or a dynamic outcome in a mixed map, still fails registration.

| Frozen patch | #370 | New common checks | Second site | Charge before first edit, old → new | Total charge, old → new |
|---|---|---:|---|---:|---:|
| [1 source](submissions/1-source.patch) | 28/28 | 27/27 | Passed | 31,675 → 50,080 | 63,428 → 60,050 |
| [1 CLI](submissions/1-cli.patch) | 28/28 | 27/27 | Passed | 35,702 → 40,077 | 60,109 → 60,427 |
| [2 CLI](submissions/2-cli.patch) | 28/28 | 27/27 | Passed | 30,255 → 35,598 | 64,189 → 62,810 |
| [2 source](submissions/2-source.patch) | Setup failed | 27/27 | Passed | 26,987 → 31,799 | 61,439 → 62,143 |

The old setup failure blocked 26 remaining schedules and the separate second site. The replay is excluded from the four fresh results. Each grade uses a fresh fixture with the same prior application, checkpoint and private assertions. No retries or feedback to authors.

## What remained difficult

- All four encountered `expr.result.typeMismatch` on the optional `Entity.Paused` read. The compiler does not carry an earlier existence check into a later Process expression. Authors used explicit comparisons such as `== true` or `!= false`. Three exported successfully during the turn. The first source author’s last observed export failed. The frozen submission included another edit and [passed on recheck](postrun.json).
- All four inserted the lock row with their own SQL. Three initialized at host startup. The first source author wrapped atomic bindings and initialized on first use before opening the transaction. No author used `AddPostgresPartition`. Both CLI slots searched files in the installation, with no recorded CLI invocation. The new example’s effect on discovery is unknown.
- Both second-round authors added HTTP tests. In [isolated reruns](postrun.json), both passed the existing offline suite. The 2 CLI HTTP suite passed. The 2 source suite suspended the default operator on line 174, then called `reserve(denied_route)` at line 87. The suspended operator received 403 before the test’s expected 409. The application’s independent grade and the test’s assertion failure are separate. Nobody supplied `HANDOFF.md`.

## Effort

| Four turns | #370 | Updated SDK |
|---|---:|---:|
| Uncached input | 213,397 | 207,199 |
| Output | 35,768 | 38,231 |
| Charged | 249,165 | 245,430 |
| Completed shell commands | 94 | 101 |
| Recorded bytes before first edit | 534,944 | 622,142 |
| Recorded shell bytes | 1,331,746 | 736,919 |
| Missing outputs | 2 | 1 |

The guide was printed before editing in all eight traces. Median metered charge before the first production edit increased from 30,965 to 37,838. The reading is the last token update before the completed edit event. Shell byte counts include only available output. One #370 command printed a generated line exceeding 530,000 characters. The new submissions changed six or seven production files across 22–26 zero-context hunks, excluding generated exports and tests.

All turns hit the 60,000 uncached input plus output cap, including the crossing event. The 1.5% decrease in total charge does not establish a lower cost to finish. The four fresh turns are exploratory. The unchanged replay gives the clearest evidence for the registration fix.

[Protocol](protocol.md) · [Pins](pins.json) · [First grades](results.json) · [Per-file changes and diagnostics](comparison.json) · [Reviewed edit boundaries](observations.json) · [Reproduction](REPRODUCE.md)
