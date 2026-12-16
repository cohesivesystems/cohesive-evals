# Warehouse pause with the updated SDK

Repeat [#339](../README.md) with [Cohesive #1017](https://github.com/cohesivesystems/cohesive/pull/1017) and the repaired offline exporter. Each pair compares source access with access to the full CLI. The comparison with #339 measures the combined change. It cannot isolate any single API, the tooling or the exporter fix.

## Assignment

Keep the [ticket](../task.md), [scoring](../protocol.md), controller, application code, tests, guide and previous binary. Use four independent GPT 6.2 Sol sessions in the original order. Each gets 60,000 uncached input plus output tokens or 45 minutes. Run source then CLI, then CLI then source. No MCP, extra hints, retries or feedback. Report first outcomes and blocked checks separately. Inspect actual use of `explain`, command binding, guards, refusal handling and export refresh. Keep tool availability distinct from tool use.

Both arms use [28a1b614](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-28a1b614) for application packages and exporter. The CLI arm also gets the matching reader. The [exporter project](exporter.patch) references ASP.NET Core's shared framework to resolve configuration and logging from the SDK image without extra packages. The offline check builds the clean application, runs existing tests, refreshes the export, edits a source file in scratch and refreshes again. Both answers must be fresh with different snapshots. The unedited export must still work from a new container.

## Reproduce

Start from the [original prerequisites](../REPRODUCE.md) with the unannotated #334 case 2, old CLI, unchanged archive and pre-change source. The same private fixtures and ARM64 Docker image are required. Set `P`, `BASE`, `DB`, `SRC` and `BIN` as before. Leave the earlier runs intact.

```sh
Q="$P/authoring"
export PYTHONPATH="$PWD/$Q:$PYTHONPATH:$PWD/$f/dual-approval/participant-grants"
O=$(mktemp -d)
N="$O/run"
H="$O/downloaded"
gh release download eval-commitment-28a1b614 -R cohesivesystems/cohesive -D "$H"
python3.13 -m unittest test_repeat test_pause
for phase in stage 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$N" "$BASE" "$H" "$DB" "$SRC" || exit 1
done
```

The reference and controls reuse the original patches. Each numbered phase runs a disjoint third of the original schedules. The old binary for the lost-reply upgrade remains unchanged. For a new development comparison, use a fresh evidence folder in a separate checkout. Run `repeat.py pin` with the arguments below and commit the new assignment before launch. The saved manifest includes actual live observations, so an alternate permitted race order may change it. Only `start` dispatches paid sessions.

```sh
args=("$N" "$DB" "$SRC" "$BIN")
python3.13 "$Q/repeat.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/repeat.py" grade "${args[@]}" --slot "$slot"
done
python3.13 "$Q/repeat.py" report "${args[@]}"
```
