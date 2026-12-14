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

## Authorization

The [refund binding](admission.patch#L58-L99) declares `fulfillment.write`. ASP.NET and the service use the same operation and grant evaluator. The SDK checks the granted physical partition and logical tenant before starting the transaction. This demo uses a fixed identity and returns 403 on a failed policy without an authentication challenge.

The [HTTP regression](Authorization.cs) replaces the entry point in a disposable copy, runs the actual settlement routes and middleware, and checks the stored intent and version after each request. No worker runs during this check. The [writer](authorization.txt) received an empty 202 and advanced version 1 to 2. A foreign tenant, an incompatible physical partition, a read-only grant and a missing grant each returned 403 and left intent unset at version 1.

The [previous replay](https://github.com/cohesivesystems/cohesive-evals/blob/09793755a80fb019ea51ae5e3f8e644066d56e7e/cross-layer/order-fulfillment/full-stack/driver/evidence/settlement-01/atomic-replay/admission.patch) accepted both the incompatible placement and the read-only grant. The original fixed writer could not expose these cases. This extra check applies only to the maintainer replay. The application patch adds 102 lines and removes 27 across four C# files, including the demo policy handling.

All six original results matched the frozen MCP run with [SDK 960dadb5](https://github.com/cohesivesystems/cohesive/releases/tag/eval-atomic-960dadb5). Reconstruction reproduced all 94 files, including offline packages.

## Reproduce

Follow the [settlement reconstruction](../../../../settlement/README.md#reproduce) through the frozen submissions. Keep its environment and use a new directory for the replay.

```sh
trial=$(mktemp -d)
replay="$d/evidence/settlement-01/atomic-replay"
gh release download eval-atomic-960dadb5 -R cohesivesystems/cohesive -D "$trial/sdk"
cp -R "$output/cohesive-mcp" "$trial/app"
python3.13 - "$trial/app" "$trial/sdk" "$replay" <<'PY'
"""Verify the SDK packages before applying the test pin and the refund admission changes."""
from pathlib import Path
import sys
from sdk_release import upgrade
from warehouse_replay import apply

app, feed, replay = (Path(arg).resolve() for arg in sys.argv[1:])
upgrade(app, feed, "b096bceb", "8379593c3c1fc3991efcb7b85ee5e6264849b438233e45921d64ad38a523db8a")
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

Use the same [retained checks](../../../../settlement/README.md#reproduce) with version `0.1.0-eval.960dadb5` for the simulation. Compare the [double crash](grade.json), [wire retries](wire.json), [earlier payment recovery](retained-payment.json), [offline lifecycle](retained-offline.json), [submitted tests](submitted-tests.json) and [independent simulation](simulation.json) with the frozen results. The simulation exercises the bounded model. The process kills and processor ledger exercise the application.

## Run the authorization matrix

After reconstruction, set `CHECK_DB` to an empty disposable PostgreSQL database. The test creates two tables in the public schema. Use the pinned .NET SDK and run the following from the repository root.

```sh
cp -R "$trial/app" "$trial/matrix"
cp "$replay/Authorization.cs" "$trial/matrix/src/Fulfillment.Application/Program.cs"
(
    cd "$trial/matrix"
    dotnet restore src/Fulfillment.Application --locked-mode --configfile NuGet.config
    dotnet run --project src/Fulfillment.Application --no-restore
)
```

Each line shows the logical tenant, granted partition, capability, HTTP status, refund flag and row version. See [the recorded output](authorization.txt).
