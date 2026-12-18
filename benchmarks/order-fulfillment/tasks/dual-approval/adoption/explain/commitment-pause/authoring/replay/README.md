# Required reads and rejection policy

[SDK #1020](https://github.com/cohesivesystems/cohesive/pull/1020) · [Published packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-80e641bb) · [Replay observations](results.json) · [Frozen grades](../results.json)

**The explicit approval policy passed all 27 checks.** Both applications using `RequireValue` compiled on the new SDK with their original C# but hit separate setup errors. These are post-session diagnostics. The four original submissions, charges and scores remain fixed. No new author ran. The empty 1-source submission had no affected code.

| Copy | Change from the frozen application | Observation |
|---|---|---|
| 2-cli | SDK only, two original failing checks | Both still returned 422 instead of empty 409 |
| 2-cli-explicit | SDK and [one argument](explicit.patch) | 27/27 including observed overlap and empty 409 |
| 1-cli | SDK only, inline required read | Built, then failed service registration |
| 2-source | SDK only, local alias | Built, then failed migration |

## Why approval changed

```csharp
var recorded = await process.Transition(domain.ApprovePartnerRecovery, input.IncidentId,
    new RecordPartnerRecoveryApproval(input.Actor, setting.Entity.Paused == true),
    onRejection: TransitionRejection.ReturnOutcome);
if (!recorded)
    return PartnerAdmission.Conflict;
```

The default aborts the Process on refusal before the Boolean check runs. The explicit choice has the same atomic behavior as `TryTransition`. It returns a non-writing refusal as the declared outcome. It leaves missing subjects, authorization errors and refusals requiring a commit on the abort path. The existing Boolean branch now decides the response. Both corrected approval schedules passed on the same SDK that reproduced the 422s.

## What the two compiler errors hid

Both `process.RequireValue(control.Entity).Paused` and `var current = process.RequireValue(policy.Entity)` followed by `current.Paused` now check the receiver before reading the member. The SDK cannot supply an absent policy.

- **1-cli** mapped 202 and 204 in one command group. The disconnected migration command reported `Declare one empty success kind and only supported business rejections.` [Splitting the group](split.patch) exposed the same migration failure as 2-source.
- **Both migrations** used positional parameters inside multi-statement SQL. PostgreSQL reported `42601`, “cannot insert multiple commands into a prepared statement”. The [inline](1-cli-seed.patch) and [local](2-source-seed.patch) copies use named parameters. These changes leave every Process guard intact.

Each setup-corrected copy passed **26/27**. Both passed all 14 inherited schedules, including the two search checks rerun after a fixture outage. Both passed the lost-reply upgrade, which observed one provider commit and two migrations. Both failed `control.scope` at `reserve.202`. A second warehouse's first valid reservation got 422 instead of 202.

Both applications seeded a lockable policy row only during schema preparation. A later warehouse can skip that step. The [inline](1-cli-site.patch) and [local](2-source-site.patch) follow-ups inserted the warehouse's initial open policy on startup when preparation was skipped. Each passed **only the targeted scope rerun**. Neither final copy was graded over the entire panel.

The reference passed 27/27 and all six planted defects hit their named assertions. This replay measures what the SDK can execute. It gives no new evidence about whether an author will choose the policy or how much it costs to find.

## Reproduce

Follow the [original staging and archive instructions](../README.md#reproduce) through reconstruction of `$N/archived`. Skip the author sessions and original grading. Use the same environment, previous binary source and checkpoint. No controller or API key is needed for the replay.

```sh
E=$(mktemp -d)
H2="$E/release"
gh release download eval-commitment-80e641bb -R cohesivesystems/cohesive -D "$H2"
args=("$E" "$N" "$H2" "$DB" "$SRC")
for step in stage reference controls 1-cli 2-source 2-cli 2-cli-explicit \
    diagnostics 1-cli-split 1-cli-ready 2-source-ready 1-cli-site 2-source-site retry-search report; do
  python3.13 "$Q/replay_sdk.py" "$step" "${args[@]}" || exit 1
done
python3.13 -m unittest discover -s "$Q"
```

Run the phases sequentially. Two initial 2-source-ready cases, `inherited` and `reservation`, lost Elasticsearch when Docker killed its container for memory pressure. `initialSetup` retains both first observations. `retry-search` runs only those cases on a fresh fixture when the first observation is a connection setup error. A clean run skips this step automatically.

The [driver](../replay_sdk.py) verifies the old grades, four archived trees, starter, CLI and grader inputs. It upgrades the application, tests and exporter, refreshes the starter snapshot offline twice and verifies the edited snapshot changes. It applies the submitted patches in scratch and compares every C# file with the archived version before any diagnostic change. Edited applications are graded without development snapshots. Each check restores isolated state. The lost-reply upgrade keeps the same old application.

`$E/results.json` reports the full panel for each application that starts, except the explicitly targeted controls. A failed startup blocks the remaining schedules. Successful concurrent schedules may produce different permitted orderings. The [SDK pin](sdk.json) and [evidence](results.json) include package and source hashes.
