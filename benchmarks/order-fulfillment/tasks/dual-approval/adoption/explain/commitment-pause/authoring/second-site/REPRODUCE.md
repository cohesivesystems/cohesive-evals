# Reproduce the second-warehouse trial

Start with the [#357 staging procedure](../registration-trial/REPRODUCE.md) and its clean starter and CLI in `U`. Use the same environment, private checkpoint, previous application and exec server. The raw prior traces and candidates are needed only for measurements. These paths must be absolute. Use a new scratch directory for `work`.

```sh
gh release download eval-commitment-a6bca477 -R cohesivesystems/cohesive -D "$work/feed"
T="$work/run"
args=("$T" "$U" "$DB" "$SRC" "$BIN")
python3.13 "$Q/second_site.py" stage "${args[@]}" --feed "$work/feed"
python3.13 "$Q/second_site.py" gate "${args[@]}"
for phase in 0 1 2 controls; do
  python3.13 "$Q/prepare.py" "$phase" "$T" "$U" "$work/feed" "$DB" "$SRC" || exit 1
done
python3.13 -m unittest test_session_services test_pause
python3.13 -m unittest discover -s "$Q"
```

The original campaign ran `second_site.py pin` with the same arguments before dispatch. Preserve the committed pins. The next command verifies them and launches four **paid** sessions. New author outputs can differ even with identical inputs.

```sh
python3.13 "$Q/second_site.py" start "${args[@]}"
for slot in 1-source 1-cli 2-cli 2-source; do
  python3.13 "$Q/second_site.py" grade "${args[@]}" --slot "$slot" || exit 1
done
python3.13 "$Q/second_site_results.py" "${args[@]}" "$work/reported"
```

To grade without new authors, copy the pinned starter for each slot. Apply the optional decompressed export patch and the source patch with `trial.apply`. Verify `trial.tool_digest` against the submitted tree before invoking `verify_pause.grade` with all schedules. For runnable hosts, call `registration_results.other_warehouse` on the same tree and a separate output directory with `recheck_first=True`. Keep historical outcomes and telemetry immutable.

## Separate maintainer check after authoring

This reuses the negative control from the gate. Copy it first, then apply the already published #366 startup patch. Only run the added schedule and the development export. These records never enter the author scores.

```sh
export T DB SRC
python3.13 - <<'PY'
import os
from pathlib import Path
import shutil
from partition_replay import validate
from second_site import PRIOR, apply, other_warehouse, sha
root = Path(os.environ["T"])
work = root / "positive"
change = PRIOR / "partition/1-cli.patch"
shutil.copytree(root / "guard-only", work)
apply(work, change)
record = validate(work)
record["patch"] = sha(change)
record["secondWarehouse"] = other_warehouse(
    work, Path(os.environ["DB"]), Path(os.environ["SRC"]), root / "other/positive", recheck_first=True)
print(record)
PY
```
