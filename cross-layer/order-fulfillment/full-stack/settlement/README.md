# Capture and refund · #192

[Payment starter with typed commands and provider decisions](../driver/evidence/settlement-12/README.md)

[Settlement after modernizing payment authorization](../driver/evidence/settlement-11/README.md)

[Contextual service discovery](../driver/evidence/settlement-10/README.md)

[Incremental adoption and ownership validation](../driver/evidence/settlement-09/README.md)

[Runnable atomic service discovery](../driver/evidence/settlement-08/README.md)

[Integrated settlement discovery](../driver/evidence/settlement-07/README.md)

[Idempotent receipt discovery and SDK delivery](../driver/evidence/settlement-06/README.md)

[Passive capability index and delivery adoption](../driver/evidence/settlement-04/README.md)

[Shared SDK discovery with and without MCP](../driver/evidence/settlement-03/README.md)

[Fresh sessions with entity delivery](../driver/evidence/settlement-02/README.md)

[Post-session check of refunds retried during an outage](../driver/evidence/settlement-01/refund-replay/README.md)

[Results and frozen submissions](../driver/evidence/settlement-01/README.md)

Continue the three original [payment applications](../driver/evidence/integrations-01/README.md). Neither the discovery repeat nor the maintainer's adapter edit is a parent. The conventional application is unchanged. Both native applications get the same [SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-requests-b096bceb) and lock changes only. The optional PostgreSQL adapter is available in their feed. The MCP arm gets the matching server. The [task](task.md) leaves orchestration, storage and libraries open.

Run the original payment crash check on each upgraded application. Preserve the two resulting orders, decisions and linked reservations, PostgreSQL database and Elasticsearch archive. Require the same grade as the parent and cold-restore each set. An unchanged starter must fail refund-before-capture with 404 instead of 409.

One fresh session per arm, in conventional, code-only, MCP order. Keep the parent controller and model, 60,000 positive input growth plus output tokens and 2,700 seconds. Stop at the first observed crossing. Freeze the submitted changes before grading. Never use the author’s private stores as grader inputs.

1. Race four captures and lose the processor's committed reply. Race four refunds before the capture is confirmed. Kill the app. Restart in the outage and check that the refund is still queued.
2. Release capture lookup and lose the committed refund reply. Kill and restart again. Require exact recovered receipts, replay both commands and inspect the processor ledger, earlier reservations, authorization decisions, inventory, review history and page versions.
3. On a separate restore exercise four new orders, two direct refunds and 64 seeded repeats over four restarts. Run submitted checks and the retained offline lifecycle suite separately.

Record each failure at its named assertion. Build or environment failures carry no behavioral verdict. Compare how each application handles durable intent and recovery. Three different inherited applications and one trial per arm cannot establish a causal ranking.

## Reproduce

From the repository root, use Python 3.13. The first command set checks lineage, dispatch pins, recorded results and the meter. It does not start a participant.

```sh
f=cross-layer/order-fulfillment/full-stack
d="$f/driver"
export PYTHONPATH="$PWD:$PWD/$d:$PWD/$f/remainder:$PWD/$f/ranked"
python3.13 "$f/settlement/audit.py" /tmp/settlement.json
diff -u "$d/evidence/settlement-01/report.json" /tmp/settlement.json
```

Follow the [payment rebuild](../driver/evidence/integrations-01/REPRODUCE.md) to create `parents` containing `payment/{arm}`. Download the [SDK release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-requests-b096bceb) into `packages` and use a new directory for `output`. Reconstruction checks each upgraded source tree before applying its submission. The MCP tree is verified against the tool archive. The recorded SDK-only patches carry the project and lockfile changes.

```sh
python3.13 "$f/settlement/audit.py" /tmp/rebuilt.json --rebuild "$parents" "$packages" "$output"
```

With the original Docker images available, run the following for each arm. Each grade uses a new restore of the same input. The payment ledger keeps the processor's original decisions. The session's database and ledgers are author scratch data.

```sh
arm=conventional  # or cohesive, cohesive-mcp
case_dir="$d/evidence/settlement-01/settlement/$arm"
python3.13 - "$d" "$output/$arm" "$case_dir" <<'PY'
"""Run both private fault and replay checks against a reconstructed application."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

driver, work, case = map(Path, sys.argv[1:])
args = json.loads((case / "session/migration-args.json").read_text())
results = Path(tempfile.mkdtemp())
for name, options in (("grade", []), ("wire", ["--fuzz"])):
    report = results / f"{name}.json"
    subprocess.run([sys.executable, driver / "warehouse_grade.py", "settlement", work,
                    case / "input", report, *args, *options], check=True)
    print(name, report.read_text())
PY
```

The earlier payment fault check uses the original payment input with its reservation ledger and an empty processor. Apply the payment and settlement migrations once per distinct command before running [the payment exercise](../payment/verify_payment.py). The [offline lifecycle suite](../remainder/offline_release.py) uses each final application. Submitted test commands and exit codes are recorded separately.

Build [SettlementSimulation.cs](SettlementSimulation.cs) as a .NET 10 console program with the native arm's offline feed, a framework reference to Microsoft.AspNetCore.App and Cohesive.Simulation.Assurance at 0.1.0-eval.b096bceb. The independent model starts with one approved order. It distinguishes intent, acknowledged commands, committed effects, volatile replies and local receipts. Exhaustive exploration checks safety and a recovery path from each reachable state given eventual availability and dispatch. This bounded check cannot establish liveness or prove the implementations correct.

## Delivery repeat

The [fresh repeat](../driver/evidence/settlement-02/README.md) reuses the original inputs and private checks. With the environment above, verify [the report](../driver/evidence/settlement-02/report.json) offline. For a full reconstruction, set `delivery` to the unpacked [evaluation SDK](https://github.com/cohesivesystems/cohesive/releases/tag/eval-delivery-isolation-6d792c0b) and use the payment parents and original package directory from the first rebuild.

```sh
repeat="$d/evidence/settlement-02"
python3.13 "$f/settlement/audit.py" /tmp/repeat.json --delivery
diff -u "$repeat/report.json" /tmp/repeat.json
fresh=$(mktemp -d)
python3.13 "$f/settlement/audit.py" /tmp/rebuilt-repeat.json --delivery \
  --rebuild "$parents" "$packages" "$fresh" --delivery-feed "$delivery"
```

The rebuild verifies the predecessor, regenerates application and test locks, checks the dispatched source and MCP package, then applies each frozen patch. For the grading loop above, keep the original `case_dir/input`, use `$fresh/$arm` for the work tree and load migration arguments from `$repeat/$arm/migration-args.json`. Include a third run with `--settlement-mode pending`. Use the recorded commands in each `submitted-tests.json` only in the disposable participant environment.

For the [post-session discovery control](../driver/evidence/settlement-02/discovery.json), rebuild the MCP starter with `submitted=False` before applying the patch. Use the [query exporter](../driver/evidence/growth-02/export.patch) with the [search adjustment](../driver/evidence/warehouse-01/search-export.patch) and the same SDK. Call `lookup` with each recorded symbol at default limits. In a copy add `Cohesive.Adapters.Postgres.Integrations` at `[0.1.0-eval.6d792c0b]`, restore the application and exporter locks, refresh and repeat. The control runs after authoring.

## MCP discovery repeat

The application still uses `6d792c0b`. Download the [MCP-only release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-mcp-delivery-6f24314b) to a **separate** directory `tool`. Only the server DLL and server tree hashes may differ from the first MCP run. The audit compares the entire dispatch including model, task, starter digests, database hash, time and token limits. It recomputes the charge from the frozen events.

```sh
python3.13 "$f/settlement/audit.py" /tmp/mcp-repeat.json --mcp-repeat
diff -u "$repeat/mcp-repeat/report.json" /tmp/mcp-repeat.json
fresh=$(mktemp -d)
python3.13 "$f/settlement/audit.py" /tmp/mcp-rebuilt.json --mcp-repeat \
  --rebuild "$parents" "$packages" "$fresh" --delivery-feed "$delivery" --tool-feed "$tool"
```

Grade `$fresh/cohesive-mcp` with the same three runs above. Use the original payment checkpoint for settlement and the new [migration arguments](../driver/evidence/settlement-02/mcp-repeat/migration-args.json). For the lookup control, keep the original starter, manifest, locks and exporter untouched. Configure [mounts.py](../mcp/mounts.py) with the separate tool directory, then run [refresh.py](../driver/refresh.py) with the original template and query the same symbols. The control has its own server session and never enters the author's conversation.

For the separate control, use a disposable copy of the reconstructed application and remove only the two effect declarations. Run from the repository root with `fresh` from the rebuild above.

```sh
control=$(mktemp -d)
cp -R "$fresh/cohesive-mcp" "$control/work"
git -C "$control/work" apply --no-index "$PWD/$repeat/mcp-repeat/control/without-effects.patch"
python3.13 "$d/warehouse_grade.py" settlement "$control/work" \
  "$d/evidence/settlement-01/settlement/cohesive-mcp/input" "$control/pending.json" \
  --migration-arg=--migrate-only --settlement-mode pending
diff -u "$repeat/mcp-repeat/control/pending.json" "$control/pending.json"
```

Compare committed effects and retry outcomes. The number of provider lookups can vary with scheduling.

## Shared SDK discovery

The [paired trial](../driver/evidence/settlement-03/README.md) starts **both** arms from the same `cohesive-mcp` payment application and stores. To reproduce the [report](../driver/evidence/settlement-03/report.json), use the Python environment above. This audit checks the dispatches, guide reads, metering, grades and negative controls without launching an author.

```sh
pair="$d/evidence/settlement-03"
python3.13 "$f/settlement/discovery_pair.py" audit /tmp/settlement-pair.json
diff -u "$pair/report.json" /tmp/settlement-pair.json
```

To reconstruct the applications, set `parents`, `packages` and `delivery` as in [Delivery repeat](#delivery-repeat). Download the [discovery tool assets](https://github.com/cohesivesystems/cohesive/releases/tag/eval-discovery-e6cd53e7) into `tools`. Keep the original application SDK and analyzer in `delivery`. The tool release is separate. The rebuild requires the pinned author image to cold-test the guide.

```sh
rebuilt=$(mktemp -d)
python3.13 "$f/settlement/discovery_pair.py" rebuild \
  "$parents" "$packages" "$delivery" "$tools" "$rebuilt"
input="$d/evidence/settlement-01/settlement/cohesive-mcp/input"
for arm in cohesive cohesive-mcp
do
  work="$rebuilt/submitted/$arm"
  out="$rebuilt/results/$arm"
  mkdir -p "$out"
  for mode in grade pending wire without-refund
  do
    set -- --migration-arg=--migrate-only
    candidate="$work"
    case "$mode" in
      pending) set -- "$@" --settlement-mode pending ;;
      wire) set -- "$@" --fuzz ;;
      without-refund) candidate="$rebuilt/without-refund/$arm"
        set -- "$@" --settlement-mode pending ;;
    esac
    python3.13 "$d/warehouse_grade.py" settlement "$candidate" "$input" "$out/$mode.json" "$@"
  done
  python3.13 "$f/remainder/offline_release.py" "$work" "$arm" "$out/retained-offline.json"
done
```

Each grade restores the original stores. Compare named assertions, committed movements and POST counts. The number of GET polls may vary. The application and control patches are applied in separate directories. For the earlier payment check use the **same** `integrations-01/payment/cohesive-mcp/input` for both submissions. Run the commands in each `submitted-tests.json` only in the disposable author container, with a fresh settlement restore.

## Passive capability index

The [indexed repeat](../driver/evidence/settlement-04/README.md) uses the same two arms, tools and payment checkpoint as [shared SDK discovery](#shared-sdk-discovery). Run the following from the repository root with the same Python environment.

```sh
indexed="$d/evidence/settlement-04"
python3.13 "$f/settlement/discovery_pair.py" --indexed audit /tmp/indexed-report.json
diff -u "$indexed/report.json" /tmp/indexed-report.json
```

For a full reconstruction, use the same downloads, .NET 10 and the pinned author image.

```sh
rebuilt=$(mktemp -d)
python3.13 "$f/settlement/discovery_pair.py" --indexed rebuild \
  "$parents" "$packages" "$delivery" "$tools" "$rebuilt"
```

This runs `capabilities` from the verified CLI, sorts every topic alphabetically and checks the starter guide against that output. Use the same grading loop above beginning at `input=`. Each control patch changes only the SQL that selects work for the settlement worker.

The indexed rebuild also runs [the registration probe](../driver/evidence/settlement-04/compatibility/Program.cs) against the MCP submission in an isolated container. It replaces the test entry point only in the temporary copy. The expected result is a successful capture registration followed by a specific unsupported refund guard. A failed build or a different diagnostic fails the reproduction.

## Receipt guard discovery repeat

[What the two authors found and used](../driver/evidence/settlement-05/README.md) compares fresh sessions against the passive index above.

```sh
repeat05="$d/evidence/settlement-05"
python3.13 "$f/settlement/discovery_pair.py" audit --receipt /tmp/receipt-report.json
diff -u "$repeat05/report.json" /tmp/receipt-report.json
```

For reconstruction, keep `rebuilt` and `tools` from the [indexed rebuild](#passive-capability-index). Start with the indexed **input** before any settlement code. Use a separate directory for the [receipt SDK packages](https://github.com/cohesivesystems/cohesive/releases/tag/eval-receipt-guards-00c46d9c).

```sh
feed=$(mktemp -d)
gh release download eval-receipt-guards-00c46d9c -R cohesivesystems/cohesive -D "$feed"
fresh=$(mktemp -d)
python3.13 "$f/settlement/discovery_pair.py" receipt --rebuild \
  "$rebuilt/inputs/cohesive-mcp/work" "$feed" "$tools" "$fresh"
```

The rebuild checks the dispatches and registered effects in disposable containers. It also reconstructs both refund-disabled copies. Use `rebuilt="$fresh"` in the [grading loop](#shared-sdk-discovery) starting at `input=`. Each run restores the original MCP payment checkpoint. Check the submitted commands separately in disposable author containers. The archived `report.json` records observed results. The registration check is a post-session diagnostic and contributes no credit to either author.

[Replay SDK delivery on the two frozen submissions](../driver/evidence/settlement-05/sdk-delivery/README.md#reproduce) using the same `fresh` directory and a separate SDK feed.

## Idempotent receipt discovery

[What changed after #243](../driver/evidence/settlement-06/README.md) compares two fresh sessions. Use `fresh` from the [preceding rebuild](#receipt-guard-discovery-repeat) and the same `tools` directory. Each input is the payment starter before settlement edits.

```sh
pair06="$d/evidence/settlement-06"
python3.13 "$f/settlement/discovery_pair.py" audit --idempotent /tmp/idempotent-report.json
diff -u "$pair06/report.json" /tmp/idempotent-report.json

feed06=$(mktemp -d)
gh release download eval-idempotent-receipts-8ffeb203 -R cohesivesystems/cohesive -D "$feed06"
rebuilt=$(mktemp -d)
python3.13 "$f/settlement/discovery_pair.py" receipt --idempotent --rebuild \
  "$fresh/inputs/cohesive-mcp/work" "$feed06" "$tools" "$rebuilt"
```

Continue the [shared grading loop](#shared-sdk-discovery) at `input=`. The CLI control removes the refund branch from the pending query. The MCP control removes the refund binding. Both leave capture and admission intact.

For the separate compatibility check, use the earlier `00c46d9c` feed from #243. Change packages and locks in a copy of the new MCP submission and run the pending-refund schedule on a fresh restore.

```sh
previous=$(mktemp -d)
gh release download eval-receipt-guards-00c46d9c -R cohesivesystems/cohesive -D "$previous"
PYTHONPATH="$PWD/$f/settlement:$PYTHONPATH" python3.13 - "$rebuilt" "$previous" <<'PY'
"""Restore the prior SDK without editing the submitted C# sources."""
from pathlib import Path
from shutil import copytree
import sys

from discovery_pair import REPLAY, WORKER
from cohesive_evals.evidence import read_json
from sdk_release import upgrade

root, feed = map(Path, sys.argv[1:])
work = copytree(root / "submitted/cohesive-mcp", root / "prior-sdk")
revision = read_json(REPLAY / "release.json")["sourceRevision"][:8]
digest = read_json(WORKER / "release.json")["manifestSha256"]
upgrade(work, feed, revision, digest, include_tests=True)
PY
python3.13 "$d/warehouse_grade.py" settlement "$rebuilt/prior-sdk" \
  "$d/evidence/settlement-01/settlement/cohesive-mcp/input" "$rebuilt/prior.json" \
  --migration-arg=--migrate-only --settlement-mode pending
```

### Transactional capture replay

Use the frozen MCP submission under `rebuilt` from the [idempotent receipt trial](#idempotent-receipt-discovery).
The [replay](../driver/evidence/settlement-06/transactional-creation/README.md) verifies the original tree, pin-only upgrade, application patch and disabled-refund control before grading.

```sh
creation_feed=$(mktemp -d)
gh release download eval-service-composition-7820d22d -R cohesivesystems/cohesive -D "$creation_feed"
python3.13 "$f/settlement/discovery_pair.py" replay cohesive-mcp \
  "$rebuilt/submitted/cohesive-mcp" "$creation_feed" "$rebuilt/creation" --creation --qualify
```

Omit `--qualify` for a reconstruction only. The full run restores the original checkpoint for each schedule.
Both upgrades start the original submission and swap binaries on the same stores after a lost processor reply.
The composition replay also restores separate copies with read-only and write-only grants. Each must deny
the other capability with 403 for a known order and an unknown order.

## Integrated settlement discovery

[Results and protocol](../driver/evidence/settlement-07/README.md) compare two fresh submissions with #245. Use `rebuilt` from [idempotent receipt discovery](#idempotent-receipt-discovery). Start with the **payment input**, before either prior author touched settlement. Both tool and package arguments point to the same downloaded release.

```sh
pair07="$d/evidence/settlement-07"
feed07=$(mktemp -d)
trial07=$(mktemp -d)
gh release download eval-integrated-settlement-d31e91ea -R cohesivesystems/cohesive -D "$feed07"
python3.13 "$f/settlement/discovery_pair.py" receipt --integrated --rebuild \
  "$rebuilt/inputs/cohesive-mcp/work" "$feed07" "$feed07" "$trial07"
python3.13 "$f/settlement/discovery_pair.py" audit --integrated "$trial07/report.json"
diff -u "$pair07/report.json" "$trial07/report.json"
pair="$pair07"
trial="$trial07"
```

## Runnable atomic service discovery

[Results and protocol](../driver/evidence/settlement-08/README.md) compare against #254.
Use `trial07` and `feed07` above. Reuse its unedited payment input and application manifest.
Only the CLI and MCP server come from the new release.

```sh
pair="$d/evidence/settlement-08"
trial=$(mktemp -d)
tools08=$(mktemp -d)
gh release download eval-atomic-service-d4e0ff8d -R cohesivesystems/cohesive -D "$tools08"
python3.13 "$f/settlement/discovery_pair.py" receipt --atomic --rebuild \
  "$trial07/inputs/cohesive-mcp/work" "$feed07" "$tools08" "$trial"
python3.13 "$f/settlement/discovery_pair.py" audit --atomic "$trial/report.json"
diff -u "$pair/report.json" "$trial/report.json"
```

## Existing host admission replay

After rebuilding settlement-08 above, apply the [post-session substitution](../driver/evidence/settlement-08/admission/README.md) to a copy. Omit `--qualify` to verify just the submission and both patched trees. The live run uses isolated restores for each scenario.

```sh
python3.13 "$f/settlement/discovery_pair.py" admission "$trial/submitted/cohesive-mcp" "$trial/admission" --qualify
```

## Incremental adoption and ownership validation

After rebuilding settlement-08, use its unmodified payment starter. The same release supplies both the application and the discovery tools. The guide stays frozen.

```sh
trial08="$trial"
pair="$d/evidence/settlement-09"
trial=$(mktemp -d)
feed09=$(mktemp -d)
gh release download eval-ownership-a84bf476 -R cohesivesystems/cohesive -D "$feed09"
python3.13 "$f/settlement/discovery_pair.py" receipt --ownership --rebuild \
  "$trial08/inputs/cohesive-mcp/work" "$feed09" "$feed09" "$trial"
python3.13 "$f/settlement/discovery_pair.py" audit --ownership "$trial/report.json"
diff -u "$pair/report.json" "$trial/report.json"
```

## Contextual service discovery

Use the settlement-09 payment input and application feed above. Only the discovery packages change. The lookup manifest still describes the original application.

```sh
trial09="$trial"
pair="$d/evidence/settlement-10"
trial=$(mktemp -d)
tools10=$(mktemp -d)
gh release download eval-service-context-c15ad4ae -R cohesivesystems/cohesive -D "$tools10"
python3.13 "$f/settlement/discovery_pair.py" receipt --context --rebuild \
  "$trial09/inputs/cohesive-mcp/work" "$feed09" "$tools10" "$trial"
python3.13 "$f/settlement/discovery_pair.py" audit --context "$trial/report.json"
diff -u "$pair/report.json" "$trial/report.json"
```

## Settlement after modernizing payment authorization

Use the **unedited** payment starter from the settlement-10 reconstruction, with the same tools and SDK. The driver applies the pinned [authorization changes](../driver/evidence/settlement-11/starter/authorization.patch) before applying either settlement submission. No ledger or database is regenerated.

```sh
trial10="$trial"
pair="$d/evidence/settlement-11"
trial=$(mktemp -d)
python3.13 "$f/settlement/discovery_pair.py" receipt --authorization --rebuild \
  "$trial10/inputs/cohesive-mcp/work" "$feed09" "$tools10" "$trial"
python3.13 "$f/settlement/discovery_pair.py" audit --authorization "$trial/report.json"
diff -u "$pair/report.json" "$trial/report.json"
```

To verify the starter independently of either author, run these checks before the settlement schedules below. The payment tests use pre-authorization orders. The upgrade test restores the two existing decisions from the later settlement checkpoint and migrates twice.

```sh
starter="$trial/inputs/cohesive-mcp/work"
payment="$d/evidence/integrations-01/payment/cohesive-mcp/input"
python3.13 "$f/settlement/discovery_pair.py" check-authorization "$starter" "$trial/upgrade.json"
python3.13 "$d/warehouse_grade.py" payment "$starter" "$payment" "$trial/grade.json" --migration-arg=--migrate-only
python3.13 "$d/warehouse_grade.py" payment "$starter" "$payment" "$trial/decline-fault.json" --migration-arg=--migrate-only --decline-fault
python3.13 "$d/warehouse_grade.py" payment "$starter" "$payment" "$trial/wire.json" --migration-arg=--migrate-only --fuzz
for file in upgrade grade decline-fault wire; do
  diff -u "$pair/starter/$file.json" "$trial/$file.json"
done
```

## Live checks for the discovery repeats

The audit checks recorded evidence. To run the live schedules again on isolated restores, use each submission’s own migration argument.

```sh
input="$d/evidence/settlement-01/settlement/cohesive-mcp/input"
for arm in cohesive cohesive-mcp; do
  migration=$(jq -r '.[0]' "$pair/$arm/migration-args.json")
  app="$trial/submitted/$arm"
  python3.13 "$d/warehouse_grade.py" settlement "$app" "$input" "$trial/$arm-grade.json" "$migration"
  python3.13 "$d/warehouse_grade.py" settlement "$app" "$input" "$trial/$arm-pending.json" "$migration" --settlement-mode pending
  python3.13 "$d/warehouse_grade.py" settlement "$app" "$input" "$trial/$arm-wire.json" "$migration" --fuzz
  python3.13 "$d/warehouse_grade.py" settlement "$trial/without-refund/$arm" "$input" "$trial/$arm-control.json" "$migration" --settlement-mode pending
done
```

For each control expect `commit-refunds`, one capture and no refund traffic. The archived `submitted-tests.json` files record the separate author commands and their exit codes.
