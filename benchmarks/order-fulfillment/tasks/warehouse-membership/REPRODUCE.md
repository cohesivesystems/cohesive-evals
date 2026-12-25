# Reproduce the membership pilot

Run from the repository root with Python 3.13 and the historical [driver images](../driver/README.md) in Docker. Reconstruct the [payment inputs](../driver/evidence/integrations-01/REPRODUCE.md) under `$parents/payment/{arm}`. Use separate directories for the [settlement SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-requests-b096bceb) in `$old` and the [membership SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-current-membership-6f20eac5) in `$feed`. Include both manifests and the development tool checksums. Cache the external NuGet dependencies in the [exporter lock](Development/packages.lock.json).

## Grade without calling a model

Use the payment application **before** the settlement author edits. The starter patches add the matched expiry and claim-based access baseline. The two Cohesive starters and staffing databases are identical.

```sh
f=cross-layer/order-fulfillment/full-stack
v="$f/warehouse-membership"
export PYTHONPATH="$PWD:$PWD/$f/driver:$PWD/$f/remainder:$PWD/$f/ranked:$PWD/$f/settlement:$PWD/$f/expiry:$PWD/$f/partner-access:$PWD/$f/mcp"
run=$(mktemp -d)
python3.13 - "$parents" "$old" "$run/parents" <<'PY'
"""Reconstruct the two checked settlement inputs before their author edits."""
from pathlib import Path
import sys
from audit import rebuild

parents, packages, target = map(Path, sys.argv[1:])
for arm in ("conventional", "cohesive-mcp"):
    rebuild(arm, parents, packages, target, submitted=False)
PY
python3.13 "$v/rebuild.py" "$run" "$run/parents" "$feed"
python3.13 "$v/stage.py" "$run"
for arm in conventional cohesive cohesive-mcp; do
  python3.13 "$v/submission.py" "$run" "$arm" --replay
  opt=
  if [ "$arm" = conventional ]; then opt=--conventional; fi
  python3.13 "$v/verify_membership.py" "$run/submitted/$arm" "$run/stage/evidence/$arm" "$run/grades/$arm" $opt
  python3.13 "$v/author_tests.py" "$run" "$arm"
done
```

The verifier builds once per arm. Each scenario gets a fresh PostgreSQL restore and independent partner and payment ledgers. All share the same arm's unrelated warehouse search pages. A final positional scenario name runs a single check and makes the output argument a JSON file. Use the unchanged `inputs/cohesive/work` for the stale-claims controls. The [reference patch](results/reference.patch) applies to that same starter. Delivery attempt counts can vary. Success requires a single business commitment with the original key.

## Verify the exporter without an author

Use the reconstructed submissions above. Build the existing MCP client with .NET 10. The verifier works on isolated copies, including a [reconstruction of the original exporter](results/exporter/recorded.patch) and an [MCP application without its workaround](results/exporter/remove-fallback.patch).

```sh
dotnet build "$f/mcp/Admission" -p:RestoreLockedMode=true
python3.13 "$v/verify_export.py" "$run" "$run/export-check"
python3.13 "$v/verify_membership.py" "$run/export-check/without-fallback" \
  "$run/stage/evidence/cohesive-mcp" "$run/export-grades"
mkdir -p "$run/export-check/submitted"
cp -R "$run/export-check/without-fallback" "$run/export-check/submitted/cohesive-mcp"
ln -s "$run/stage" "$run/export-check/stage"
python3.13 "$v/author_tests.py" "$run/export-check" cohesive-mcp
```

The original exporter must fail on the frozen Cohesive submission. The new one must reject a [live directory read](LookupDuringExport.cs) during model construction. Both failures must leave the previous successful snapshot intact. The recorded author runs used the original exporter. New MCP cohorts seal the development project hash before dispatch.

## Replay just the fresh MCP session

Start after the rebuild and stage commands above, before reconstructing the original submissions. Use a separate directory to avoid overwriting an earlier replay.

```sh
python3.13 "$v/submission.py" "$run" cohesive-mcp --replay --evidence "$v/results/exporter/fresh"
python3.13 "$v/verify_membership.py" "$run/submitted/cohesive-mcp" "$run/stage/evidence/cohesive-mcp" "$run/grades"
python3.13 "$v/author_tests.py" "$run" cohesive-mcp
```

The published comparison uses one-based event positions in each private trace. The pre-edit figure is the last growth meter update before the first completed application edit event, including edits made by shell commands. Updates can lag actions. Output character counts use the driver transcript reader and do not represent tokens. Refresh counts exclude the initial snapshot. The unchanged dispatch and tool hashes are in [the original pins](pins/cohesive-mcp.json) and the new exporter digest is in [the repeat](results/exporter/fresh/public.json).

## Run a new author cohort

Use a clean directory and stop after staging above. Follow the [author protocol](PILOT.md). For each arm run `dispatch.py "$run" "$binary" "$arm" --seal` and review the new pins **before** authoring. The binary is the pinned Linux execution server. Rebuilding a PostgreSQL archive changes its physical hash. The original pins identify only the recorded cohort. Remove the seal option to start an author, then run `submission.py "$run" "$arm"` after shutdown. Keep raw transcripts and snapshots private. A failed final service snapshot can be recorded using `--source-only` after controller exit. This cannot create a resumable checkpoint.

After reviewing the delta, `--export-source` copies the patch and usage summary to the results directory. The public patch omits the single space on empty context lines. The private patch hash, public replay hash and reconstructed source tree hash are separate. Use `git apply --numstat` on the public patch to reproduce application, test and documentation counts.
