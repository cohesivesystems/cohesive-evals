# Warehouse pause with the updated SDK

Repeat [#339](../README.md) with [Cohesive #1017](https://github.com/cohesivesystems/cohesive/pull/1017) and the repaired offline exporter. Each pair compares source access with access to the full CLI. The comparison with #339 measures the combined change. It cannot isolate any single API, the tooling or the exporter fix.

The [post-session SDK replay](replay/README.md) preserves these scores. Both required reads compile on #1020. One explicit rejection policy brings the separate 2-cli copy to 27/27.

The [partition initialization replay](partitions/README.md) runs all 27 checks on both required-read copies. Each passed 27/27 after replacing the policy insert with a typed declaration at host startup.

The [fresh sessions on the partition SDK](fresh/README.md) repeat the original four assignments without the post-session fixes.

The [unprompted preflight trial](check-discovery/README.md) repeats this assignment on the diagnostic SDK and separates author behavior from an offline replay.

The [development export trial](export-preflight/README.md) enables partner and payment checks in the starter and runs them before refreshing the snapshot.

The [registration and migration trial](registration-trial/README.md) tracks which diagnostics surfaced during authoring, what changed and which live failures remained.

## Historical database setup

Six sealed assignments from registration through set input recorded the
database helper before #427 added optional statistics collection for a separate
workload. The archive tests identify each complete `pins.json` by digest and
check its original helper hash. They read every other input from disk.
New or edited assignments must match the live helper too. Reproduce the
recorded hashes from the repository root with a full Git checkout.

```sh
revision=025b556f223435ae939a5e5e3ce74f6ed0c3ef45
tasks=benchmarks/order-fulfillment/tasks
study=$tasks/dual-approval/adoption/explain/commitment-pause/authoring
git show "$revision:$tasks/driver/author_database.py" | shasum -a 256
for trial in registration-trial second-site operation-results optional-reads partition-defaults set-input; do
  git show "$revision:$study/$trial/pins.json" | shasum -a 256
done
```

## What changed since [#339](../README.md)

**All three submissions with code used the new actor-only overload on both literal paths.** One came from the source-only arm. Neither CLI author invoked `cohesive explain` or another CLI command. The second CLI author read installed XML documentation. The new overload's summary was visible in shell output in both CLI sessions. This comparison cannot attribute adoption to CLI execution.

| Frozen turn | #339 → repeat charged tokens | Change | #339 result | Repeat result |
|---|---:|---:|---|---|
| [1 source](submissions/1-source.patch) | 60,571 → 62,065 | +1,494 | Build failed on `approval.Outcome` | Empty patch. 14 inherited passes, all 13 new schedules failed |
| [1 CLI](submissions/1-cli.patch) | 60,569 → 60,404 | −165 | Registration rejected the optional flag | Build failed on `RequireValue(control.Entity).Paused` |
| [2 CLI](submissions/2-cli.patch) | 62,381 → 61,341 | −1,040 | 25/27, two approval failures | 25/27, same two failures |
| [2 source](submissions/2-source.patch) | 62,769 → 61,025 | −1,744 | Registration rejected the zero-parameter route | Build failed on `current.Paused` after `RequireValue` |

Every turn in both studies crossed the 60,000-token cap. Charges include the final metering update. A lower overrun does not show a cheaper completed task. There were no new tests or handoffs in either study, so no submission earned a documented dependency point. For each build failure the first schedule records the failed prerequisite and the 26 others are blocked. No behavioral outcome was observed for those applications.

| Turn | Uncached input | Output | Shell bytes | Commands before edit / total | Visible C# files |
|---|---:|---:|---:|---:|---:|
| 1 source | 55,614 | 6,451 | 212,688 | No submitted edit / 23 | 11 |
| 1 CLI | 54,396 | 6,008 | 288,193 | 13 / 19 | 10 |
| 2 CLI | 53,521 | 7,820 | 189,813 | 11 / 24 | 13 |
| 2 source | 54,396 | 6,629 | 221,114 | 11 / 24 | 10 |

[Recorded outcomes](results.json) use the original [visible-source proxy](../REPRODUCE.md). The first source author inspected locking and participant authorization in compiled SDK assemblies using a scratch program. The submitted tree matched the starting tree. It still passed the old checks, while control requests returned 404.

### Binding and refusal handling

The two literal routes in 2-cli bind the site and caller directly. The separate service returns 204. Its reservation and replacement guards compare the point-read flag with `true`.

```csharp
.PostAs("pause", "/partner-commitments/pause", change,
    caller => new SetPartnerCommitments(site, caller.Id, true))
.PostAs("resume", "/partner-commitments/resume", change,
    caller => new SetPartnerCommitments(site, caller.Id, false))
```

Both 1-cli and 2-source used `TryTransition` and consumed its Boolean directly. Both then ran into a different compiler boundary. Accessing a property on the result of `RequireValue` gave `COHPC004`, including when 2-source first assigned the result to a local. These submissions demonstrate discovery but do not establish correct behavior.

2-cli used `Transition` and then checked the returned Boolean. The guard refused the paused approval, so execution stopped before the branch could return a conflict. Both `approval.paused` and `order.pause-first` saw 422 `services.process.incomplete` where the contract requires empty 409. These are the same two failed assertions as #339. The second schedule stopped before the overlap. In a separate, unscored copy, [changing just that call](approval-diagnostic.patch) to `TryTransition` let the process handle the refusal. [Both schedules passed](diagnostic.json). No other checks ran on the copy.

### Offline refresh

All three authors who edited the app ran the documented export command. Package restore succeeded in each case. Only 2-cli reached a successful export on edited code and ran the existing test suite successfully. Authoring errors during export are separate from the starter's former missing-package problem.

The six deliberately broken builds failed the same named assertions as in #339. Two parallel reference schedules initially lost their Elasticsearch connection. Docker reported out-of-memory exits on two search fixtures. [Both setup failures](setup.json) are retained. Repeating just those checks on one fresh search fixture brought the reference to 27/27 before authoring. The frozen submissions ran one at a time.

## Assignment

Keep the [ticket](../task.md), [scoring](../protocol.md), controller, application code, tests, guide and previous binary. Use four independent GPT 6.2 Sol sessions in the original order. Each gets 60,000 uncached input plus output tokens or 45 minutes. Run source then CLI, then CLI then source. No MCP, extra hints, retries or feedback. Report first outcomes and blocked checks separately. Inspect actual use of `explain`, command binding, guards, refusal handling and export refresh. Keep tool availability distinct from tool use.

Both arms use [28a1b614](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-28a1b614) for application packages and exporter. The CLI arm also gets the matching reader. The [exporter project](exporter.patch) references ASP.NET Core's shared framework to resolve configuration and logging from the SDK image without extra packages. The offline check builds the clean application, runs existing tests, refreshes the export, edits a source file in scratch and refreshes again. Both answers must be fresh with different snapshots. The unedited export must still work from a new container.

## Reproduce

Start from the [original prerequisites](../REPRODUCE.md) with the unannotated #334 case 2, old CLI, unchanged archive and pre-change source. The same private fixtures and ARM64 Docker image are required. Set `P`, `BASE`, `DB`, `SRC` and `BIN` as before. Leave the earlier runs intact.

```sh
Q="$P/authoring"
export PYTHONPATH="$PYTHONPATH:$PWD/$f/dual-approval/participant-grants"
O=$(mktemp -d)
N="$O/run"
H="$O/downloaded"
gh release download eval-commitment-28a1b614 -R cohesivesystems/cohesive -D "$H"
python3.13 -m unittest test_pause
python3.13 -m unittest discover -s "$Q"
for phase in stage 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$N" "$BASE" "$H" "$DB" "$SRC" || exit 1
done
```

Run the repeat tests in a separate discovery invocation. The frozen campaign and the earlier approval suite each have a local `prepare.py`. Keeping the campaign off the shared Python path prevents one from shadowing the other.

The reference and controls reuse the original patches. Each numbered phase runs a disjoint third of the original schedules. The old binary for the lost-reply upgrade remains unchanged. For a new development comparison, use a fresh evidence folder in a separate checkout. Run `repeat.py pin` with the arguments below and commit the new assignment before launch. The saved manifest includes actual live observations, so an alternate permitted race order may change it. Only `start` dispatches paid sessions.

```sh
args=("$N" "$DB" "$SRC" "$BIN")
python3.13 "$Q/repeat.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/repeat.py" grade "${args[@]}" --slot "$slot"
done
python3.13 "$Q/repeat.py" report "${args[@]}"
```

### Replay without model sessions

Use the staged starter, the [original verifier](../verify_pause.py) and the [submitted patches](submissions). Patches use the [#339 format](../REPRODUCE.md#frozen-applications). The first source patch is empty. The generated export diff for 2-cli is compressed separately.

```sh
export Q N
python3.13 - <<'PYTHON'
import gzip
import os
from pathlib import Path
import shutil
from trial import apply, read_json, tool_digest

campaign = Path(os.environ["Q"])
runs = Path(os.environ["N"])
for row in read_json(campaign / "results.json"):
    copy = runs / "archived" / row["slot"]
    shutil.copytree(runs / "starter", copy)
    patch = campaign / "submissions" / (row["slot"] + ".patch")
    export = patch.with_suffix(".export.patch.gz")
    if export.exists():
        generated = copy.with_suffix(".export.patch")
        generated.write_bytes(gzip.decompress(export.read_bytes()))
        apply(copy, generated)
    apply(copy, patch)
    assert tool_digest(copy) == row["tree"]
PYTHON
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$P/verify_pause.py" "$N/archived/$slot" "$DB" "$SRC" "$N/regraded/$slot"
done
cp -R "$N/archived/2-cli" "$N/try-transition"
git -C "$N/try-transition" apply --no-index < "$Q/approval-diagnostic.patch"
python3.13 "$P/verify_pause.py" "$N/try-transition" "$DB" "$SRC" "$N/diagnostic" pause.approve pause.order.approve
```
