# Reproducing the packet maintenance comparison

Use a disposable checkout. The input generation and collection steps write to this directory. Use the .NET and Docker prerequisites from the [author pilot](../README.md#reproduce), the matching Linux ARM64 images recorded in results.json, Python 3.13 and the NuGet cache for the locked exporter and application packages. The controller uses the original uncached-input budget from [the earlier pairs](../inspection/PROTOCOL.md).

From the repository root, set up the archived driver in a fresh scratch directory.

```sh
R=$(mktemp -d)
f=cross-layer/order-fulfillment/full-stack
git archive dffeb9c76a8ea5c13e38cba1479716d25069fad9 "$f/driver" | tar -x -C "$R" --strip-components=3
base="$PWD/relations/sequence/materialized-view"
export PYTHONPATH="$PWD:$R/driver:$base/pilot:$base/twelve:$base/twelve/authors:$PWD/$f/mcp"
cd "$base/twelve/authors"
python3.13 -m unittest test_inspection test_maintenance
```

The offline checks verify the inputs, prompts, supplied facts, sources, token accounting and scoring. To verify the SDK and run just the controls, use the following commands. The third positional path is unused by prepare and controls. The exporter opens no database. Only trusted original code is exported. Each verification builds a fresh project and runs on isolated PostgreSQL and MongoDB instances.

```sh
X="$R/packets"
FEED="$R/feed"
mkdir "$X"
gh release download eval-explain-483b79ba --repo cohesivesystems/cohesive --dir "$FEED"
python3.13 maintenance_run.py prepare "$X" "$FEED" "$R"
git diff --exit-code -- maintenance/inputs maintenance/libraries.json
python3.13 maintenance_run.py controls "$X" "$FEED" "$R"
```

To grade just the archived submissions, set up the feed as above and replay the files using the same isolated grader. Use a fresh output folder for each attempt.

```sh
python3.13 - "$X" <<'PY'
from pathlib import Path
import sys
from maintenance_run import HERE, read_json, verify

root = Path(sys.argv[1])
for row in read_json(HERE / "results.json")["runs"]:
    output = root / f"replay-{row['mode']}-{row['trial']}"
    result = verify(root, HERE / row["filename"], output)
    assert result["source"] == row["source"]
    assert result["kind"] == row["kind"]
    assert result.get("verdicts") == row["verdicts"]
PY
```

For eight new paid author sessions, set BIN to the original Linux ARM64 exec server whose digest is checked at preflight. Use an authenticated controller and an unused assignment directory after prepare and controls. Each session has its own offline workspace. Only the initial task and the public page for the treatment are supplied. The controller logs stay private.

```sh
python3.13 maintenance_run.py validate "$X" "$FEED" "$BIN"
python3.13 maintenance_run.py launch "$X" "$FEED" "$BIN"
python3.13 maintenance_run.py grade "$X" "$FEED" "$BIN"
python3.13 maintenance_run.py collect "$X" "$FEED" "$BIN"
python3.13 -m unittest test_maintenance
```
