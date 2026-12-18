# Warehouse initialization replay

[Cohesive #1025](https://github.com/cohesivesystems/cohesive/pull/1025) · [Published SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-b5a4ae15) · [Results](results.json) · [Original grades](../results.json)

Both copies passed all 27 schedules on the released SDK, with no retries. The earlier [setup-corrected copies](../replay/README.md) each passed 26/27. The earlier hand-written host fixes ran only the one remaining check.

| Replay | Pause and upgrade | Inherited | Second warehouse |
|---|---:|---:|---|
| 1-cli | 13/13 | 14/14 | Passed |
| 2-source | 13/13 | 14/14 | Passed |

Both copies preserved a pause across restarts and repeat migrations while another warehouse opened independently. The three concurrent schedules in each copy observed overlap and returned 409. Each lost-reply upgrade recorded one provider commit through two migrations.

## Change

The first reservation at a second warehouse returned 422 during the [previous replay](../replay/README.md). Schema preparation ran only at the original warehouse. Both authors required a policy row that was absent at the second warehouse.

The host now declares its initial row alongside the mapped store. For example, the 2-source copy uses

```csharp
builder.Services.AddPostgresPartition(site, p => p.Ensure(domain.PartnerCommitments,
    new(PartnerCommitmentPolicy.PolicyId, p.Key, Paused: false)));
```

The app still owns the policy type, mapping, table DDL, permissions and transitions. Both patches remove the migration-time policy insert and its parameters. The SDK uses the mapped identity and partition to create a missing row before HTTP serving and worker startup. A restart keeps the existing setting.

| Copy | Changes applied after reconstruction |
|---|---|
| 1-cli | [Separate 202 and 204 response groups](../replay/split.patch) and [declare initialization](1-cli.patch) |
| 2-source | [Declare initialization](2-source.patch) |

Neither copy includes the earlier handwritten seed or startup patches. No new authors ran. These results measure the edited applications and leave the original scores intact.

## Reproduce

Follow the [archive instructions](../README.md#replay-without-model-sessions) through reconstruction of `$N/archived`. Keep the same checkpoint, previous application and Python environment. Use a fresh scratch directory.

```sh
work=$(mktemp -d)
gh release download eval-commitment-b5a4ae15 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/replay_sdk.py" partitions "$work/run" "$N" "$work/feed" "$DB" "$SRC"
python3.13 -m unittest discover -s "$Q"
```

The [driver](../replay_sdk.py) verifies all four original trees and frozen grades, upgrades the starter and exporter to the [same pin](sdk.json), runs the offline refresh and checks each application's C# against its archive before applying the listed changes. It runs the unchanged grader sequentially on the two affected copies. Check `$work/run/results.json` for the tree hashes and all observed outcomes. Concurrent operations can finish in either permitted order.
