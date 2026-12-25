# Reproduce the integration run

Each arm continues its original [warehouse](../warehouse-01/README.md) application. The two new tasks use the same controller, image, tools, SDK and budget. Only the existing order ID varies in the payment prompt.

## Audit without authors

From the repository root, run the following with Python 3.13.

```sh
d=cross-layer/order-fulfillment/full-stack/driver
export PYTHONPATH="$PWD:$PWD/$d:$PWD/$d/../remainder:$PWD/$d/../ranked"
run="$d/evidence/integrations-01"
python3.13 "$d/warehouse_replay.py" /tmp/integrations.json --integrations
diff -u "$run/report.json" /tmp/integrations.json
```

The audit checks pre-dispatch pins, parent grades, source and task hashes, store digests, tool exposure, the usage trace and first budget crossing. For payment it also matches the provider's original order, SKU, quantity and receipt to the preceding grade. It reports the recorded outcomes. Running the applications again requires the steps below.

## Rebuild and grade

Prepare `ranked` and `elastic` as in the [warehouse instructions](../warehouse-01/REPRODUCE.md). Download the [Integrations supplement](https://github.com/cohesivesystems/cohesive/releases/tag/eval-integrations-bfed4d41) to a separate directory. Supply a new output directory. The rebuild applies each patch to its own checked parent, including the three earlier warehouse steps.

```sh
python3.13 "$d/warehouse_replay.py" /tmp/rebuilt.json --integrations \
  --rebuild "$ranked" "$elastic" "$output" --integration-feed "$integrations"
```

Use Docker with the previously admitted author image and fixture images. The grader reconstructs the application in a disposable container. The following example takes the reviewed migration arguments from the frozen run. Choose either task and any arm. Use a new results directory each time.

```sh
stage=payment
arm=cohesive-mcp
python3.13 - "$d" "$run" "$output" "$stage" "$arm" <<'PY'
"""Replay public behavior and independent fault controls without accessing the author's private database."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

driver, run, output = map(Path, sys.argv[1:4])
stage, arm = sys.argv[4:]
case = run / stage / arm
args = json.loads((case / "session/migration-args.json").read_text())
results = Path(tempfile.mkdtemp())
checks = {"grade": [], "wire": ["--fuzz"]}
if stage == "payment":
    checks["decline"] = ["--decline-fault"]
else:
    checks["grade"] = ["--carry", results / "handoff"]
for label, options in checks.items():
    report = results / f"{label}.json"
    subprocess.run([sys.executable, driver / "warehouse_grade.py", stage, output / stage / arm,
                    case / "input", report, *args, *options], check=True)
    print(label, report.read_text())
PY
```

Fresh application IDs, provider references and archive hashes can vary. For an exact payment replay use its committed input stores. The reservation handoff reopens PostgreSQL, Elasticsearch and the provider ledger, verifies the order, reference, three reviews, pages and document versions, then supplies the corresponding payment input. The session stores capture the author's scratch state only.

The [reservation](../../../partner-reservation/PartnerSimulation.cs) and [payment](../../../payment/PaymentSimulation.cs) protocol models are separate executable .NET 10 programs. Build each against the native arm's local feed with a framework reference to Microsoft.AspNetCore.App and a package reference to Cohesive.Simulation.Assurance at 0.1.0-eval.bfed4d41. Their bounded state exploration and deterministic schedules check protocol assumptions. The wire tests and the retained [offline lifecycle suite](../../../remainder/offline_release.py) exercise actual submitted code.

The typed replay reconstructs at `$output/typed/payment/cohesive-mcp`. Use the payment MCP input and migration unchanged and substitute this work directory in the example. Its altered worker never becomes a parent.

For the retained warehouse check, start each final payment app on its own [pre-reassignment input](../warehouse-01/reassignment/). Run the recorded migrations from reassignment, reservation and payment in that order, once per distinct command. Then run [the original move oracle](../../../reassignment/verify_moves.py) against the migrated stores and compare the result with that arm's original grade. The 112 and 114 wire seeds follow the respective task IDs. The protocol spells them out separately after the initial combined label.
