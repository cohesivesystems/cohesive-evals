"""Qualify P2 and retained compensation separately from each exact P1 application and cold handoff."""

import argparse
from contextlib import nullcontext
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "compensation"))
from qualify_compensation import checks, digest, native, p1
import verify_preferences

PARENTS = {
    "conventional": "../compensation/conventional-results.json",
    "cohesive": "../compensation/subjects/results.json",
    "alchemy": "../compensation/alchemy-recovery/results.json",
}


def grade(arm, app, handoff, pin, *, retained=False):
    """Reuse P1 restore and release accounts. Select the public schedule before starting the host."""
    archive = p1.TASKS / "payment/evidence" / arm
    if arm == "alchemy":
        archive = handoff.parent / "single"
    if retained:
        return checks.grade(app, archive, handoff, pin)
    with patch.object(checks, "exercise", verify_preferences.exercise):
        return checks.grade(app, archive, handoff, pin)


def runtime(arm):
    """Keep the inherited .NET host or use the historical offline Node image."""
    if arm == "alchemy":
        return native.native(p1.read_json(HERE.parent / "alchemy/results.json")["image"])
    return nullcontext()


def validate(arm, original, handoff):
    """Reject different applications, manifests or cold-restore identities before grading."""
    path = HERE / PARENTS[arm]
    report = p1.read_json(path)
    if digest(original) != report["application"] or p1.read_json(handoff / "pin.json") != report["handoff"]:
        raise ValueError("Expected the qualified P1 application and handoff")
    for name, expected in report["inputs"].items():
        if p1.sha(path.parent / name) != expected:
            raise ValueError("Changed parent input " + name)
    return report


def qualify(arm, original, handoff, output):
    """Detect the predecessor, stage the reference and require both independent live grades."""
    parent = validate(arm, original, handoff)
    pin = parent["handoff"]
    output.mkdir(parents=True)
    work = output / "work"
    delta = arm + ".patch"
    with runtime(arm):
        control = grade(arm, original, handoff, pin)
        p1.dump(output / "control.json", control)
        print(arm, "control", control, flush=True)
        if control.get("assertion") != "preferred/wrong-provider" or control["kind"] != "behavioral":
            raise RuntimeError(control)
        shutil.copytree(original, work)
        subprocess.run(["git", "apply", "--no-index", str(HERE / delta)], cwd=work, check=True)
        if arm == "alchemy":
            with p1.v1.compiled_host(work) as (host, build):
                native.build_tests(host, build)
        for name in ("preferences", "retained"):
            result = grade(arm, work, handoff, pin, retained=name == "retained")
            p1.dump(output / (name + ".json"), result)
            print(arm, name, result, flush=True)
            if result["kind"] != "passed":
                raise RuntimeError(result)
    inputs = [PARENTS[arm], delta, "task.md", "qualify_preferences.py", "verify_preferences.py",
              "../qualify_routing.py", "../compensation/verify_compensation.py", "../race/verify_race.py",
              "../compensation/release_provider.py", "../compensation/south_release.py",
              "../observed_provider.py", "../../partner-reservation/provider.py"]
    if arm == "alchemy":
        inputs.extend(["../alchemy/qualify_alchemy.py", "../alchemy/results.json"])
    report = dict(arm=arm, parent=parent["application"], application=digest(work), handoff=pin,
                  control=control, preferences=p1.read_json(output / "preferences.json"), retained=result,
                  inputs={name: p1.sha(HERE / name) for name in inputs})
    p1.dump(output / "results.json", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=PARENTS)
    for argument in ("original", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    qualify(options.arm, options.original.resolve(), options.handoff.resolve(), options.output.resolve())
