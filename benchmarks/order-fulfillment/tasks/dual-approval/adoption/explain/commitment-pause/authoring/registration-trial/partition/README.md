# Warehouse initialization and Process markers

This is a maintainer replay of [#357](../README.md) on [Cohesive #1054](https://github.com/cohesivesystems/cohesive/pull/1054). No new author turns. The [original scores](../results.json) are unchanged.

## Compile the submitted source first

The [evaluation SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-15d366b0) rejects a reachable `return process.Unreachable<T>()` with `COHPC003`. A marker can only satisfy definite-return analysis after every Process path already terminates. The generator erases it. A subsequent `CS0534` reflects the missing generated implementation.

The starter and every submission inherited one such branch in stock reservation. The [common patch](starter.patch) removes it. The next line already handles every non-reserved result. Both CLI submissions added four more reachable markers each, on reserve, expiry, approval and control. Neither source-only author added one.

## What the application needs

[1 CLI](required.patch) now consumes a required policy explicitly. The other two runnable applications already handle missing rows as conflicts.

```csharp
var setting = await process.PointRead(domain.PartnerCommitments, PartnerCommitments.WarehouseSetting);
var policy = process.RequireValue(setting.Entity);
if (policy.Paused == true)
    return PartnerAdmission.Conflict;
```

A required read cannot initialize a row. All three hosts previously inserted the policy during schema preparation, which can be skipped after publication becomes active. Leave the table definition in the migration. Declare the initial row on the trusted site at host startup.

```csharp
builder.Services.AddPostgresPartition(site, p => p.Ensure(domain.PartnerCommitments,
    new PartnerCommitments(PartnerCommitments.WarehouseSetting, p.Key, Paused: false)));
```

This existing PostgreSQL lifecycle hook runs before listeners and workers start. An existing policy keeps its value, including a pause. Migration-only runs do not start the host.

## Qualification

| Submitted source | Original first grade | Original panel after repair | Second warehouse after repair |
|---|---|---|---|
| 1 source | 26/27 | 27/27 | Passed |
| 1 CLI | 27/27, failed the extra pause | 27/27 | Passed |
| 2 CLI | Setup failed | Diagnostic only | Unrun |
| 2 source | 26/27 | 27/27 | Passed |

**Control.** On 1 CLI, changing the missing-row guards to required reads while retaining the migration-only insert passed development preflight. The second site still returned 422 `services.process.incomplete` on pause instead of 204. Changing the initialization lifecycle cleared that failure. All three repaired apps paused the second site, refused a new reservation, resumed and accepted the reservation. Their earlier scores remain unchanged.

The 2 CLI submission stopped at registration in #357. It omitted storage wiring and combined two success responses. We compiled the unchanged source on the new SDK to test the analyzer. Completing that implementation would introduce changes beyond the two repairs tested here.

All nine concurrent admission observations returned 409 for the competing action. These executions cover the pause winning the race. The separate drain and replay scenarios check previously accepted work. This maintenance replay establishes feasibility, not autonomous adoption or a token comparison.

[1 source](1-source.patch) · [1 CLI](1-cli.patch) · [2 source](2-source.patch) · [Report](report.json)

## Reproduce

Use the [#357 environment](../REPRODUCE.md) and its pristine starter, pinned PostgreSQL, search and pre-upgrade fixtures. From the repository root run the following with the authoring directory on the existing Python path. No model credentials are required.

```sh
work=$(mktemp -d)
gh release download eval-commitment-15d366b0 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/partition_replay.py" "$U/starter" "$work/feed" "$work/replay" "$DB" "$SRC"
python3.13 -m unittest discover -s "$Q"
```

The runner verifies the four archived patches and any compressed export against the sealed submissions. It discards generated exports before compiling the same source against the new pin. It runs the original 27 schedules unchanged and [the extra second-site probe](../REPRODUCE.md#unscored-second-warehouse-probe) separately on each repaired copy. Concurrent orderings may vary. The diagnostic control keeps the CLI guard repair and the original migration-only insert.
