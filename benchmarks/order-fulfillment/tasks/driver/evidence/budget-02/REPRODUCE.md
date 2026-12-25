# Reproduce the two calibration tasks

## Audit the saved observations

From the repository root, run the audit with Python 3.11 or later. No application or model runs are needed.

```sh
export PYTHONPATH=.
f=cross-layer/order-fulfillment/full-stack
d="$f/driver"
e="$d/evidence/budget-02"
python3 -m cohesive_evals fulfillment-history --graph "$f/../graph-v1.json" --output /tmp/fulfillment-history.json
python3 "$d/calibration.py" --followup "$e" /tmp/budget-02.json
cmp /tmp/budget-02.json "$e/report.json"
```

[Inputs](inputs.json) were committed at `2723049` before the first turn. They record the source files, database and packet hashes, dependency versions, tool binary hash and initial observations. The audit checks the exact dispatch against those files, the [shared instructions](guidance.txt), the [MCP refresh instructions](refresh.txt) and the prior model and controller settings. It replays cumulative counters and matches each stop. Each session directory contains dispatch and completion records, the compressed controller transcript, final synthetic database, source patch and independent results.

## Rebuild the workspaces

Use the [original paired checkpoint and tools](../../../mcp/README.md) and [cold author workspaces](../../README.md) at b38e6b49 as inputs. Set `out` to the preparation directory with the original `authoring` and `arms` folders. Set `binary` to the matching Linux exec-server. Use a new output directory per rehearsal.

```sh
gh release download eval-sdk-75fecb77 -R cohesivesystems/cohesive -D "$out/sdk75"
ready="$out/ready"
python3.13 "$d/calibration_checkpoints.py" "$out/authoring" "$out/arms/cohesive-mcp" "$out/sdk75" "$ready"
```

The builder reconstructs the earlier release and reference cancellation from the recorded patches. It upgrades the native dependencies once, rebuilds the semantic exporter and server, checks the ranked source against its existing digest manifest and cold-builds all six inputs. The same native dump is restored to separate databases in both native arms. No previous participant solution to the current task is visible.

For a fresh unscored turn set `task` to `remainder` or `ranked` and `arm` to `conventional`, `cohesive` or `cohesive-mcp`. Run each arm once per task. A fresh result can differ.

```sh
root="$ready/$task"
python3.13 "$d/author_session.py" "$arm" "$root" "$binary" "$out/runs/$task/$arm" \
  "$ready/tools/cohesive-mcp" "$ready/tools/host-only/cohesive-mcp.json" \
  --stage "$root" --calibration-budget
```

## Replay a frozen submission

Use a fresh copy of `$ready/$task/$arm/work` and apply the corresponding `submission.patch` with Git. The evaluator used disposable isolated Docker containers and the original checkpoint database for each grade. Never run participant code on the evaluator host.

- For cancellation run [grade.py](../../../remainder/grade.py) on the copy with `$ready/remainder/evidence/$arm`. Pass `--migration-arg=--migrate-only=true` for conventional and `--migration-arg=--migrate=true` for Cohesive. The latter was inferred from Program.cs. The MCP submission supplied no migration. Its failing startup was also reproduced on a second clean restore.
- For both stages run [offline_release.py](../../../remainder/offline_release.py) on the submitted domain. The independent oracle checks 468 bounded edges and 64 deterministic fuzz traces.
- Run submitted tests in a clean compiled host against a separate restore. Each `submitted-tests.json` records the commands, exit codes and diagnostic excerpts, or an explicit missing suite. These results are independent of the evaluator's HTTP checks.
- For [eligibility](../../../remainder/eligibility.py) and [rollback](../../../remainder/rollback.py) use the conventional application on its restored fixture. The Cohesive CLI migration must run twice on a disposable restore before passing that migrated archive to both helpers. Their SQL-only setup initially failed before the checks could run. No application code changed.
- For ranking run [qualify.py](../../../ranked/qualify.py) with the matching ranked archive. Use `--migration-arg=--migrate-only=true` for conventional, `--migration-arg=--migrate-only --migration-arg=true` for Cohesive and `--migration-arg=--migrate-picking` for Cohesive with MCP. The warehouse tables are already in the archive.
- For retained cancellation run the same cancellation grader against each ranked application on its original pre-cancellation archive. Use [the reference migration](../../../remainder/repairs/cohesive.sql) via `--sql` for both Cohesive arms. Conventional initializes on startup. This tests each ranked submission against the qualified parent independently of the new cancellation attempts.
