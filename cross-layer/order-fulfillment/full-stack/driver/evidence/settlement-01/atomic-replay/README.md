# Refund admission in one PostgreSQL transaction

This maintainer replay starts after the [MCP submission](../settlement/cohesive-mcp/session/submission.patch) was frozen. Its original grades and 50,328 charged tokens stand. The replay uses [Cohesive #669](https://github.com/cohesivesystems/cohesive/pull/669) and has no authoring score.

## What changed

The [application patch](admission.patch) replaces `AdmitRefund` and its HTTP handler with a generated `RefundAdmission` process. It reads the order and settlement using the shared mappings and calls the original `RequestRefund` transition. The SDK binds the route ID, opens a Read Committed transaction, authorizes each existing row against the demo partition, and projects the terminal enum.

| Condition | Decision before commit | Empty response |
|---|---|---|
| Unknown order | No write | 404 |
| Known order without capture intent | No write | 409 |
| Capture queued or recorded | Set or retain refund intent | 202 |

A 202 confirms intent. The capture reference may still be missing. The existing worker waits for that reference before using the stable refund key. Processor I/O never holds the database transaction open.

The app still owns capture admission, receipt recording, polling and the public read. The change adds 65 lines and removes 26 across four C# files, including service registration and response declarations. It removes transaction plumbing from the refund command. It does not eliminate the settlement store or establish a performance advantage.

## Reproduce

Follow the [settlement reconstruction](../../../../settlement/README.md#reproduce) through the frozen submissions. Keep its environment and use a new directory for the replay.

```sh
trial=$(mktemp -d)
replay="$d/evidence/settlement-01/atomic-replay"
gh release download eval-atomic-77a4c3d1 -R cohesivesystems/cohesive -D "$trial/sdk"
cp -R "$output/cohesive-mcp" "$trial/app"
python3.13 - "$trial/app" "$trial/sdk" "$replay" <<'PY'
"""Verify the SDK packages before applying the test pin and the refund admission changes."""
from pathlib import Path
import sys
from sdk_release import upgrade
from warehouse_replay import apply

app, feed, replay = (Path(arg).resolve() for arg in sys.argv[1:])
upgrade(app, feed, "b096bceb", "307d39d025eac7b8d78e08de3e4abbe8553307d204e9a79f2ef38fde4d5f1817")
apply(app, replay / "test-sdk.patch")
apply(app, replay / "admission.patch")
PY
case_dir="$d/evidence/settlement-01/settlement/cohesive-mcp"
python3.13 "$d/warehouse_grade.py" settlement "$trial/app" "$case_dir/input" "$trial/grade.json" --migration-arg=--migrate-only
python3.13 "$d/warehouse_grade.py" settlement "$trial/app" "$case_dir/input" "$trial/wire.json" --migration-arg=--migrate-only --fuzz
python3.13 "$f/remainder/offline_release.py" "$trial/app" cohesive-mcp "$trial/retained-offline.json"
for name in grade wire retained-offline; do
    diff -u "$replay/$name.json" "$trial/$name.json"
done
```

Use the same [retained checks](../../../../settlement/README.md#reproduce) with version `0.1.0-eval.77a4c3d1` for the simulation. Compare the [double crash](grade.json), [wire retries](wire.json), [earlier payment recovery](retained-payment.json), [offline lifecycle](retained-offline.json), [submitted tests](submitted-tests.json) and [independent simulation](simulation.json) with the frozen results. The simulation exercises the bounded model. The process kills and processor ledger exercise the application.
