# Published reads during PostgreSQL startup

[Eval #388](../partition-defaults/) recorded two edited submissions and two unchanged starters. Both edited apps exited at startup when PostgreSQL was unreachable, despite having a restored Elasticsearch publication. In this **post-session replay**, both served the published pages, refused a dependent command and recovered on the same process. No author ran again. The original scores and SDK pins remain intact.

| Frozen application | #388 first grade | Replay | Startup probe |
|---|---:|---:|---|
| 1 source | 14/28 | 28/28 | Passed |
| 1 CLI | 28/28 | 28/28 | Passed |

[Readiness replay outcomes](results.json) include all 27 original schedules and the additional second warehouse for each application. Neither copy required a repair or a regrade. The two empty submissions are excluded. These are implementation checks with reviewed patches, so they do not measure unaided adoption or authoring cost.

## What changed

Both copies use [Cohesive #1102](https://github.com/cohesivesystems/cohesive/pull/1102), which adds HTTP readiness policies to [#1096](https://github.com/cohesivesystems/cohesive/pull/1096). The shared hosted initializer retries transient failures. Each entity delivery worker opts in separately, before any claim. Mapping, schema and non-transient errors still surface. These options permit host startup after a failed connection attempt. They do not guarantee a startup deadline.

```csharp
builder.Services.AddPostgresPartition(site, retryTransientStartup: true);
// In each worker's existing options
new PostgresDeliveryOptions { RetryTransientStartup = true, Parallelism = 16 }
```

The [earlier replay](https://github.com/cohesivesystems/cohesive-evals/tree/38fa1e5e2569ac66a07db470d1ebe5b8757a2ecf/cross-layer/order-fulfillment/full-stack/dual-approval/adoption/explain/commitment-pause/authoring/independent-reads) resolved both workers by key, checked the partition and inspected a private endpoint marker on every request. Both copies now declare one exception after authorization.

```csharp
app.UseStartupReadiness();
var published = new StartupReadPolicy("warehouse-publication", () => publication.IsActive);
app.MapGet("/warehouse-publications", (WarehousePublication warehouse) => warehouse.Status())
    .AllowDuringStartup(published);
```

The pick-list GET shares this policy. The SDK discovers all hosted startup contributors once and returns an empty 503 for dependent requests while the partition transaction or either delivery schema is pending. The app still selects the read source and decides whether its publication is active. When all contributors are ready the normal pipeline runs. This is startup admission only. Inactive publication startup still requires PostgreSQL.

- [Source replay](1-source.patch) removes the converter and DTO that lost `IsEmpty`. The route now builds the command from the authenticated caller and requires exactly an empty JSON object. This preserves the author's intended wire constraint. No Process or transition changed.
- [CLI replay](1-cli.patch) removes the 40-line bootstrap worker and its registration. The author's actor-only binder still ignores extra JSON fields. The two copies therefore differ on extra properties, outside the scored contract. Both require a JSON object.

```csharp
.PostAs("pause-commitments", "/partner-commitments/pause", new SetCommitments(domain),
    caller => new SetPartnerCommitments(caller.Id, true),
    requireEmptyObject: true, write: new("fulfillment.control"))
```

## Separate startup probe

1. Restore only the sealed publication. On a cold start without an Orders listener, require Active and compare every item and its order with the published documents for A, B and H (50, 17 and 50 items). Check an empty location and an authorized pause attempt returning empty 503.
2. Restore and migrate the carried database. Give the reviewer only the control grant. Suspend this isolated PostgreSQL container before a second cold start. Repeat the same observations against a stalled connection. Always resume the fixture, including on failure.
3. Without restarting the application, require empty 204 on pause and resume and empty 403 for the operator. The probe bounds connection and command timeouts to one and two seconds and allows 25 seconds for recovery. Those are test settings. The historical 28 checks use their existing defaults.

The expected pages come from the restored target. This probes read availability and fidelity, not whether the original ranking was correct. The startup probe adds no points to the historical comparison.

## Reproduce

Use the [#388 setup](../partition-defaults/REPRODUCE.md) with the same checkpoint, prior application and Python search path. Set `candidates` to the sealed candidate directory. Alternatively reconstruct 1-source and 1-cli in separate copies of that starter by applying the decompressed export patch followed by the text patch from [submissions](../partition-defaults/submissions/). The [runner](../startup_replay.py) rejects different source trees before applying either replay patch. Supply a new output directory.

```sh
gh release download eval-commitment-404721a4 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/startup_replay.py" "$candidates" "$work/feed" "$DB" "$SRC" "$work/out"
```

The [SDK pin](sdk.json) includes both package manifests. [Preflight](preflight.json) was run separately using the registration trial's read-only validation sandbox and development export. Both applications passed partition, partner, payment and delivery-schema checks. Exports were generated in disposable containers. [Participant tests](participant-tests.json) ran separately with `dotnet run --project tests/Fulfillment.Tests` in both copies, plus `python3 tests/verify-partner-commitments.py` after `--migrate-only` in the CLI copy. All exited zero.
