# Retrying a refund with a missing receipt

A processor can issue the refund and lose the reply. Staff see **RefundPending** and press Refund again. The application must recover the original receipt even if it crashes again before the processor comes back.

The [additional check](../../../../settlement/verify_settlement.py) restores the original settlement input and follows the two-crash exercise. After the second crash it holds the processor offline, sends four concurrent refunds, checks four empty 202s, the pending state and the ledger, then kills the app a third time. Recovery must preserve both original processor rows including the keys, source references and receipts.

See the [entity-backed delivery replay](ENTITY-DELIVERY.md) for upgrades from both the original store and the [SQL worker](DISPATCH.md) with payments in flight.

[Portable request effects](EFFECTS.md) reuse the receipt guard for offline inspection and work selection. The report includes the six upgrade results and a submitted test that missed its deadline once.

## Results

The [recorded results](results.json) show one capture and one linked refund after 20 concurrent submissions in five groups, four of them during the refund outage. The conventional, Cohesive and Cohesive + MCP applications all recovered. So did the separate [atomic admission replay](../atomic-replay/README.md). Its transaction covers local admission. The existing worker still resolves the processor receipt asynchronously.

The conventional tree was unchanged. Both Cohesive trees received only SDK and lock updates. The atomic copy adds the same reviewed admission patch to the upgraded MCP tree. No new authoring session ran. The [original grades and budgets](../README.md) stand.

- The two-crash, 64-replay, prior payment, submitted-test and 3,452-observation lifecycle results matched each original. All five atomic authorization cases matched too.
- The independent model explored 24 states and 192 edges, ran 64 seeded schedules of 32 steps and caught three model defects. These checks cover a bounded model. The application evidence comes from the process kills and the independent processor ledger.
- Concurrent restores produced search readiness failures and Docker reported an Elasticsearch out-of-memory event. The affected runs received setup classifications and passed on separate restores with unchanged deadlines.

## Why add a check?

In a disposable conventional copy, the [one-line defect](rotate-key.patch) replaces the refund key when capture has been confirmed but refund has not. It passed the original two-crash exercise and all 64 seeded replays. The new check failed at `recovered-retry-ledger`. The [processor ledger](control.json) shows two different refund keys and receipts for one capture.

## Reproduce

Follow the [settlement rebuild](../../../../settlement/README.md#reproduce) through the frozen submissions. Use its environment and run one restore at a time. The [release](https://github.com/cohesivesystems/cohesive/releases/tag/eval-integrated-40ce9a2d) contains 34 packages. Each application uses only its existing package set.

```sh
trial=$(mktemp -d)
replay="$d/evidence/settlement-01"
gh release download eval-integrated-40ce9a2d -R cohesivesystems/cohesive -D "$trial/feed"
python3.13 - "$output" "$trial" "$replay" <<'PY'
"""Upgrade copies of the native applications and keep the atomic change separate."""
from pathlib import Path
from shutil import copytree
import sys
from sdk_release import upgrade
from warehouse_replay import apply

frozen, trial, replay = (Path(arg).resolve() for arg in sys.argv[1:])
manifest = "79b06dc4b2015079e9893b4e4f172ae677d3f31050ea5d525faf9a99d4bc48c9"
for arm in ("conventional", "cohesive", "cohesive-mcp"):
    app = copytree(frozen / arm, trial / arm)
    if arm != "conventional":
        upgrade(app, trial / "feed", "b096bceb", manifest, include_tests=True)
apply(copytree(trial / "cohesive-mcp", trial / "atomic"), replay / "atomic-replay/admission.patch")
apply(copytree(trial / "conventional", trial / "control"), replay / "refund-replay/rotate-key.patch")
PY
```

Run the [original grades](../../../../settlement/README.md#reproduce) on the copies. Use `$trial` for the application root. For the third crash, run the following from the same shell.

```sh
python3.13 - "$trial" "$d" <<'PY'
"""Run one independent restore per variant, reusing its own migration arguments."""
import json
from pathlib import Path
import subprocess
import sys

trial, driver = map(Path, sys.argv[1:])
parents = {"atomic": "cohesive-mcp", "control": "conventional"}
for name in ("conventional", "cohesive", "cohesive-mcp", "atomic", "control"):
    case = driver / "evidence/settlement-01/settlement" / parents.get(name, name)
    migration = json.loads((case / "session/migration-args.json").read_text())
    result = trial / f"{name}.json"
    subprocess.run([sys.executable, driver / "warehouse_grade.py", "settlement", trial / name,
                    case / "input", result, *migration, "--pending-refund-retry"], check=True)
    print(name, result.read_text())
PY
```

The control must fail at the named ledger check with a second refund for the same capture. A build or setup result is inconclusive. Use version `0.1.0-eval.40ce9a2d` for the [simulation](../../../../settlement/SettlementSimulation.cs) and the atomic application for the [authorization matrix](../atomic-replay/README.md#run-the-authorization-matrix).
