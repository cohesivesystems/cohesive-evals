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

The host checks seven things. It validates entity persistence once, maps two APIs, resolves two delivery workers and checks each worker's storage. Catalog validation reports the first mismatch per step. External read tables, delivery coverage, credential behavior and runtime business rules require separate checks. MCP still checks the exported workspace only.

## Holdout after SDK freeze

Four of five compiling mutations surfaced. A sixth mutation failed compilation. Both clean controls stayed green.

| Single mutation on the twice-repaired copy | Observation |
|---|---|
| Remove the partner service registration | Failed at `partner-api`. The exception message was generic. |
| Narrow a mapped text field | Named `proposed_by`, expected text and actual varchar(64) |
| Remove a scheduling column | Only the payment worker schema failed, naming `next_attempt` |
| Shorten a retry lease below the request timeout | Named both timing settings and the minimum lease |
| Remove one recovery route | **Missed.** The remaining routes still form a valid worker. |
| Bind a provider with an incompatible input type | Compiler CS0411 at the binding. Application checks skipped. |

The checker needs an independent declaration of which effects require delivery to detect omissions. A list derived solely from registered routes has the same blind spot.

These are developer-authored controls chosen after freezing [21f0bc3a](https://github.com/cohesivesystems/cohesive/commit/21f0bc3a491b4e7159d83506cc0ee8a24741d843). The first attempt to exercise delivery failed during the harness build. We retained it as the compiler control, ran the CLI on it and added the lease and omission cases. No SDK changes followed. The panel is exploratory and now known. Keep fresh cases for later comparisons.

## Reproduce

Follow [Regrade without provider access](../REPRODUCE.md#regrade-without-provider-access) through reconstruction of both submissions. Use the pinned PostgreSQL archive. Each case runs in a disconnected SDK container. A separate fixture process installs submitted DDL without resolving workers or backfilling keys. This separates migration setup from the diagnostic even when registration is broken. The check receives a connection with read-only transactions by default. No provider or web listener runs.

```sh
export PYTHONPATH="$PWD:$PWD/$f/driver:$PWD/$f/mcp:$PWD/$u:$PYTHONPATH"
gh release download eval-preflight-21f0bc3a -R cohesivesystems/cohesive -D "$scratch/preflight-feed"
python3.13 "$m/preflight/qualify.py" "$scratch" "$scratch/preflight-feed" \
  "$scratch/base/stage/evidence/cohesive/database.dump" "$scratch/report.json"
python3.13 -m unittest discover -s "$u" -p test_preflight.py
```

Add `--private DIRECTORY` to the qualification command for the six custodian-held [digest-pinned patches](holdouts.json). The scorer checks locations, dependencies and controls. An accepted planted defect is recorded as `missed`. A harness failure, wrong diagnostic or false alarm aborts qualification.
