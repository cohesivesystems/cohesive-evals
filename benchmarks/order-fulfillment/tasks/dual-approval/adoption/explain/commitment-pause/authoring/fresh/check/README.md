# Warehouse pause preflight

[SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-6004aac1) · [SDK PR](https://github.com/cohesivesystems/cohesive/pull/1037) · [Frozen grades](../results.json) · [Runner](../../check_pause.py) · [Assertions](../../test_check_pause.py)

Both live failures reproduced on the updated SDK. Each diagnostic cleared after one targeted change, and the corresponding HTTP checks passed.

| Frozen source | CLI diagnostic | Independent observation | Separate control |
|---|---|---|---|
| [1 CLI](evidence/1-cli.json) | `postgres.partitionRowMissing` only at `policy-other` | The second warehouse refused a new reservation with 409 instead of 202 | [Initialize each warehouse](initialize.patch). [Both sites passed](evidence/initialize.json). |
| [2 source](evidence/2-source.json) | `processes.unreachableRejection` in `partner/approve-recovery` at `partner-recovery/approve` | Two paused approvals returned 422 `services.process.incomplete` instead of an empty 409 | [Return the rejection](handle.patch). [Both schedules passed](evidence/handle.json), including an observed overlap. |

The other applications failed setup. [1 source](evidence/1-source.json) hit SQLSTATE `42601` during migration. Its two repository probes reported `PostgresException`. [2 CLI](evidence/2-cli.json) rejected an optional Boolean during registration with `expr.result.typeMismatch` before the preflight entry point. The CLI could report only `check.protocol`. Neither counts as a diagnostic hit. The setup causes come from the migration command, independently of the CLI report.

## What the application must declare

The [1 CLI adapter](1-cli.patch) names the service and one required policy identity in each warehouse. The other adapters use each author's entity and key. A project flag enables the preflight entry point in the disposable build.

```csharp
plan.Service<PartnerApi>("partner");
foreach (var key in new[] { "local", "other" })
    plan.Validate<PostgresPersistenceRegistration>($"policy-{key}", (store, ct) =>
        store.ValidatePartitionRowAsync(domain.PartnerCommitmentPolicies, key, PartnerCommitmentPolicy.Key, ct));
```

The service check follows linked atomic commands automatically. It flags a direct Boolean test when only a rejection could produce that value and strict transition execution aborts on rejection. It skips computed outcomes and indirect branches.

Only the application knows which rows must exist. The runner exercises ordinary startup in both warehouses, then invokes the released CLI against that database with PostgreSQL writes disabled. The row probe checks the mapped repository. It neither infers required rows from SQL nor initializes them. A missing row tells the operator what is absent, not why it is absent.

## Reproduce without authoring

Follow [the frozen reconstruction](../REPRODUCE.md#regrade-without-a-model) through creation of `$U/archived`. Use the same private checkpoint, Docker image and Python path. From the repository root run

```sh
work=$(mktemp -d)
gh release download eval-commitment-6004aac1 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/check_pause.py" "$U/archived" "$work/feed" "$DB" "$work/out"
PAUSE_CHECK_OUTPUT="$work/out" python3.13 -m unittest discover -s "$Q" -p test_check_pause.py
```

The runner verifies the [pinned SDK](sdk.json), archive and original tree hashes before using scratch copies. Each record names the original tree and replay SDK. Only the two named controls change application behavior. The independent HTTP assertions come from the original [grader](../../../verify_pause.py). These are targeted checks on known failures. They do not regrade the 27 schedules or measure author adoption.
