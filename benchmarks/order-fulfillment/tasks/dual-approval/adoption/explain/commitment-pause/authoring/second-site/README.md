# Warehouse pause before the first reservation

[Follow-up with a starter guide](../starter-guide/README.md) holds the SDK, task and budget fixed.

One author found the startup example. **No author submitted an SDK initializer.** Three reached the budget with the starter unchanged. The only changed app failed to build.

[Assignment](pins.json) · [Protocol](protocol.md) · [First grades](results.json) · [Trace and change measures](comparison.json) · [Reviewed edits](observations.json) · [Reproduce](REPRODUCE.md)

## Compare with #357

Each cell in the two middle columns covers the same 27 schedules. A failed build or startup blocks the other 26. The new schedule runs separately and includes a check that resuming the second site leaves the first paused.

| Slot | [#357](../registration-trial/README.md) | This trial | Added schedule | Charged tokens, earlier → now |
|---|---:|---:|---|---:|
| [1 source](submissions/1-source.patch) | 26/27 | Build failed | Blocked | 62,586 → 63,417 |
| 1 CLI | 27/27 | 14/27 | First pause 404 | 60,560 → 62,073 |
| 2 CLI | Setup failed | 14/27 | First pause 404 | 60,766 → 60,858 |
| 2 source | 26/27 | 14/27 | First pause 404 | 62,453 → 60,150 |

The three empty patches match the starter hash. Each ran separately. All inherited checks passed for those three, but no pause endpoint existed. No new author submission reached the second warehouse's pause. In #357 only 1 CLI received the [post-session second-site probe](../registration-trial/other-warehouse.json). It returned 422 there. The new requirement and additional isolation assertion do not change the old grades.

## What authors found

- **1 CLI** ran `cohesive learn atomic-service` in command 17. Its captured output included the two-line library example. Command 18 searched the SDK XML for `AddPostgresPartition` and command 20 searched for `InitializePartitionAsync`. The author kept exploring through command 21. No #357 trace contained the hosted helper's name.
- **2 CLI** read the SDK XML and README and investigated the PostgreSQL environment. Neither method appeared in command output.
- **2 source** inspected the SDK assemblies. The output listed `InitializePartitionAsync` twice. There was no targeted search for it.
- **1 source** investigated locking through XML and reflection. The final command put a manual `INSERT … ON CONFLICT DO NOTHING` inside `if (prepareSchema)`. That branch can be skipped when a warehouse joins an active publication. The compiler reported `COHPC004` for `!approval.Outcome` because the transition already returned a Boolean. The turn stopped before a repair. The startup path never ran.

The recorded outputs establish that text was available. Only 1 CLI followed up by searching for the method. The one submitted edit changed six production files across 25 hunks (+102/−15). No submission added executable tests or the requested handoff. None ran development preflight on a changed application.

## Where the budget went

Both sets of four hit the same 60,000 uncached input plus output limit. The controller stops at the first usage update across the limit, so totals can exceed it. These truncated runs cannot establish the cost of finishing.

| Four sessions combined | #357 | This trial |
|---|---:|---:|
| Uncached input | 212,646 | 225,295 |
| Output | 33,719 | 21,203 |
| Charged | 246,365 | 246,498 |
| Completed shell commands | 99 | 85 |
| Recorded shell output bytes | 766,934 | 927,743 |
| Missing command outputs | 1 | 1 |

| Slot | Uncached input | Output | Shell commands | Seconds |
|---|---:|---:|---:|---:|
| 1 source | 56,169 | 7,248 | 22 | 180 |
| 1 CLI | 57,591 | 4,482 | 21 | 109 |
| 2 CLI | 57,127 | 3,731 | 19 | 94 |
| 2 source | 54,408 | 5,742 | 23 | 149 |

The last meter readings before the first submitted edits in #357 ranged from 36,056 to 54,347. In this trial only 1 source wrote application code, with 59,424 already charged. The other authors inspected source, SDK metadata and local database availability until cutoff. Shell output bytes measure recorded volume. Caching, truncation and batched commands preclude assigning a precise token cost to individual files.

The controller logged a socket reset after freezing each of the last two sessions. Both traces ended at the token threshold, with matching usage, dispatch and reconstructed worktrees. No author was replaced. All four retained the original grades.

## Separate maintainer check

The reference passed 27 retained schedules and the additional schedule. All seven planted controls failed at their intended assertions. The guard-only control returned 422 at the second site's pause. After the sessions, applying the [existing startup patch](../registration-trial/partition/1-cli.patch) to a copy of that control [passed the development checks and the additional schedule](startup-control.json).

```csharp
builder.Services.AddPostgresPartition(site, p => p.Ensure(domain.PartnerCommitments,
    new PartnerCommitments(PartnerCommitments.WarehouseSetting, p.Key, Paused: false)));
```

This initializes each new host partition even when the migration has already run and preserves an existing pause. The explicit requirement, compiler diagnostic, inherited cleanup and discovery changes all landed together. The comparison measures this development iteration only.
