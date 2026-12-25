# Can preflight find the two approval defects together?

**Yes.** The [CLI](https://github.com/cohesivesystems/cohesive/pull/996) identified both requests sharing `replacement_key` and the missing `observation_version` on `cohesive_partner_recoveries` in one invocation. [Evidence](evidence.json) · [Strategy](https://github.com/cohesivesystems/cohesive-evals/issues/327)

| #326 application copy | Exit | Result |
|---|---:|---|
| Claude | 1 | Both failures. Only the partner worker schema check skipped. |
| Claude with a separate recovery key | 1 | Missing version column only |
| Claude with both repairs | 0 | All seven checks passed |
| GPT | 0 | All seven checks passed |

The original [submissions and grades](../README.md) stand. These are development replays on an upgraded SDK with the same [opt-in host wiring](host.patch). Neon produced no submission. We did not repeat product or author tests.

## What the SDK could already check

| Existing capability | What preflight adds |
|---|---|
| .NET build, offline CLI discovery and MCP checks on exported documents | One opt-in project command that builds, runs declared live checks and reports failed prerequisites |
| Service binding and worker construction during startup | Independent checks for both service groups and both keyed workers. Duplicate delivery targets now identify both operations and the column. |
| Owned-schema validation and delivery checks at worker startup | Catalog validation of the bound entity mappings and worker columns before starting workers. Extra application columns are allowed for ordinary mappings. |

The host checks seven things. It validates entity persistence once, maps two APIs, resolves two delivery workers and checks each worker's storage. Catalog validation reports the first mismatch per step. External read tables, credential behavior and runtime business rules require separate checks. MCP still checks the exported workspace only.

## Where coverage comes from

The [host patch](host.patch) uses the same checks for both submissions. It declares the service types and worker keys it expects so missing registrations stay visible. The SDK owns lookup, worker schema prerequisites, reporting and disposal.

```csharp
if (await app.RunPreflightAsync(args, plan => plan
    .Validate<PostgresPersistenceRegistration>("persistence", (db, ct) => db.ValidateMappingsAsync(ct))
    .Service<PartnerApi>("partner-api")
    .Service<PaymentApi>("payment-api")
    .Workers<PostgresDeliveryWorker>([PartnerDelivery.ClientName, PaymentDelivery.ClientName],
        (worker, ct) => worker.ValidateSchemaAsync(ct))))
    return;
```

Each worker in this application owns one complete integration. We add `routes.RequireAll(inventory)` and `routes.RequireAll(processor)` alongside the normal bindings. These declarations use the model's request contracts, independent of the handlers the author happened to register. The earlier checker saw two valid routes after the recovery handler was removed. The model still declared three requests.

The comparison is per worker and checks identity, revision and fingerprint. It cannot see an obligation removed from both the integration and its bindings. Split integrations need a separate statement of which worker owns each request.

## Regression against the original holdout

[First run](https://github.com/cohesivesystems/cohesive-evals/blob/81b57c17644568ae81ccf1e170ff4557a4369f92/cross-layer/order-fulfillment/full-stack/dual-approval/adoption/preflight/evidence.json) · [Replay](evidence.json)

| One mutation on the twice-repaired copy | SDK `21f0bc3a` | SDK `766895ad` with coverage declared |
|---|---|---|
| Remove one recovery route | Missed | `delivery.missingHandler` names `partner-inventory/requests/recover@1` |
| Remove partner service registration | Generic exception at `partner-api` | `services.missingRegistration` names `PartnerApi` |
| Narrow mapped text | Named `proposed_by` and both types | Same |
| Remove the retry column | Named payment `next_attempt` | Same |
| Shorten retry lease | Named timeout and lease | Same |
| Bind incompatible provider input | CS0411 at the binding | Same |

All five compiling mutations triggered the expected checks, up from four. The sixth failed compilation and skipped host checks on both runs. Neither clean control raised an error.

The six patches were created after freezing the first SDK. They are known regression cases for this replay. The SDK and host wiring changed together, so this does not measure unguided adoption or generalization to fresh defects.

## Reproduce

Follow [Regrade without provider access](../REPRODUCE.md#regrade-without-provider-access) through reconstruction of both submissions. Use the pinned PostgreSQL archive. Each case runs in a disconnected SDK container. A separate fixture process installs submitted DDL without resolving workers or backfilling keys. This separates migration setup from the diagnostic even when registration is broken. The check receives a connection with read-only transactions by default. No provider or web listener runs.

```sh
export PYTHONPATH="$PWD:$PWD/$f/driver:$PWD/$f/mcp:$PWD/$u:$PYTHONPATH"
gh release download eval-preflight-766895ad -R cohesivesystems/cohesive -D "$scratch/preflight-feed"
python3.13 "$m/preflight/qualify.py" "$scratch" "$scratch/preflight-feed" \
  "$scratch/base/stage/evidence/cohesive/database.dump" "$scratch/report.json"
python3.13 -m unittest discover -s "$u" -p test_preflight.py
```

Add `--private DIRECTORY` to the qualification command for the six custodian-held [digest-pinned patches](holdouts.json). The scorer checks locations, dependencies and controls. An accepted planted defect is recorded as `missed` and fails qualification. A harness failure, wrong diagnostic or false alarm aborts qualification.
