"""Stage exact race successors and distinguish setup problems from release protocol failures."""

import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import qualify_routing as p1
from alchemy import qualify_alchemy as native
from race import verify_race as race
from compensation import verify_compensation as checks

PARENTS = {
    "cohesive": "498bcb7f8bc5843d9de596d6f68b8e13e1179d2e1b9f1d01d320f79c18726704",
    "conventional": "7e53726747c6ed182cd8dc6367c064cf8fc59c57a29b5f5e6dc9b1a42b4625ed",
    "alchemy": "71144cc51fc43a42fb8c385eb44b35c0595e8d6433ca160ece9117525fae1344",
}


def digest(work):
    """Hash the full starter tree including locks, local package feed and migrations."""
    return hashlib.sha256(json.dumps(p1.files(work), sort_keys=True).encode()).hexdigest()


def control(host, nodes, north, prior):
    """Require the predecessor's precise refusal on a previously settled draft."""
    p1.configure(host, p1.SOUTH, p1.NORTH)
    with p1.v1.serve(host, site="A"):
        p1.resolved(host, north[0], "legacy")
        reply = race.cancel(host, north[0][1])
        p1.v1.equal("old-refusal", race.BLOCKED, reply)
        race.state(host, north[0][1], "Draft")
        return dict(kind="detected", status=reply[0], code=reply[1]["code"])


def qualify(arm, original, handoff, output):
    """Run the prior behavior and new reference against separately restored synthetic stores."""
    parent = f"../race/{arm}-results.json"
    pin = p1.read_json(handoff / "pin.json")
    if p1.read_json(HERE / parent)["handoff"] != pin or digest(original) != PARENTS[arm]:
        raise ValueError("Unexpected application or cold restore")
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(original, work)
    delta = arm + ".patch"
    subprocess.run(["git", "apply", "--no-index", str(HERE / delta)], cwd=work, check=True)
    inputs = ["task.md", delta, "qualify_compensation.py", "verify_compensation.py", "release_provider.py",
              "south_release.py", parent, "../race/verify_race.py", "../observed_provider.py",
              "../qualify_routing.py", "../../partner-reservation/provider.py"]
    archive = p1.TASKS / "payment/evidence" / arm
    runtime = nullcontext()
    if arm == "alchemy":
        inputs.extend(["../alchemy/results.json", "../alchemy/qualify_alchemy.py"])
        image = p1.read_json(HERE / "../alchemy/results.json")["image"]
        archive = handoff.parent / "single"
        native.previous(archive, image)
        runtime = native.native(image)
    with runtime:
        if arm == "alchemy":
            with p1.v1.compiled_host(work) as (host, build):
                native.build_tests(host, build)
        with patch.object(checks, "exercise", control):
            old = checks.grade(original, archive, handoff, pin)
        p1.dump(output / "control.json", old)
        if old["kind"] != "detected":
            raise RuntimeError(old)
        print(arm, old, flush=True)
        result = checks.grade(work, archive, handoff, pin)
        p1.dump(output / "grade.json", result)
        if result["kind"] != "passed":
            raise RuntimeError(result)
    p1.dump(output / "results.json", dict(arm=arm, parent=PARENTS[arm], application=digest(work),
        handoff=pin, control=old, result=result, inputs={name: p1.sha(HERE / name) for name in inputs}))
    print(arm, result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=PARENTS)
    for argument in ("original", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    qualify(options.arm, options.original.resolve(), options.handoff.resolve(), options.output.resolve())
