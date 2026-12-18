# Fresh authoring on the partition SDK

Use the [#350 environment](../README.md#reproduce) with its original run folder `N`, including the unchanged starter, CLI and four reconstructed applications under `archived`. Keep the [ticket](../../task.md), [scoring rules](../../protocol.md), guide, controller, previous application, Docker image and private fixtures. Provide the original workflow's Python path. The commands below run from the repository root.

The published [SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-commitment-b5a4ae15) supplies application packages, exporter dependencies and the reader. The source arm can inspect the raw export. Only the two CLI slots have the CLI on PATH. No session receives examples from the replays, additional hints, MCP access or grader feedback.

```sh
work=$(mktemp -d)
U="$work/run"
args=("$U" "$N" "$DB" "$SRC" "$BIN")
gh release download eval-commitment-b5a4ae15 -R cohesivesystems/cohesive -D "$work/feed"
python3.13 "$Q/fresh_pause.py" stage "${args[@]}" --feed "$work/feed"
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$U" "$BASE" "$work/feed" "$DB" "$SRC" || exit 1
done
```

## Separate development run

Use a new evidence folder in a separate checkout. Retain the original results. The live qualification includes concurrent schedules whose permitted order can vary. Commit the new assignment before paid dispatch. Only `start` requests model sessions. It refuses to reuse a sessions directory. Grade each frozen application once. Do not repair incomplete work or replace a session.

```sh
python3.13 "$Q/fresh_pause.py" pin "${args[@]}"
# Record the new assignment before starting.
python3.13 "$Q/fresh_pause.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/fresh_pause.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/fresh_pause.py" report "${args[@]}"
```

## Regrade without a model

With the newly staged `U` and the same Python path, the committed patches reconstruct the frozen applications. The report records the full source tree hash and the hash of the original patch. Keep regrades outside the first results.

```sh
export U Q
python3.13 - <<'PYTHON'
import gzip
import os
from pathlib import Path
import shutil
from trial import apply, read_json, tool_digest

root = Path(os.environ["U"])
study = Path(os.environ["Q"]) / "fresh"
for row in read_json(study / "results.json"):
    app = root / "archived" / row["slot"]
    shutil.copytree(root / "starter", app)
    patch = study / "submissions" / (row["slot"] + ".patch")
    export = patch.with_suffix(".export.patch.gz")
    if export.exists():
        snapshot = app.with_suffix(".export.patch")
        snapshot.write_bytes(gzip.decompress(export.read_bytes()))
        apply(app, snapshot)
    apply(app, patch)
    assert tool_digest(app) == row["tree"]
PYTHON
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$P/verify_pause.py" "$U/archived/$slot" "$DB" "$SRC" "$U/regraded/$slot" || exit 1
done
```
