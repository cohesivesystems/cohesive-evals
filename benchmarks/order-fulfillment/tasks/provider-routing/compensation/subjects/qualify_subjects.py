"""Rerun compensation with the typed cancellation binding on a verified SDK feed."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from qualify_compensation import checks, digest, p1
from inspect_effects import inspect
from sdk_release import checked, upgrade

REVISION = "ec0fd87303d98491113375f31d614244e0860c2c"
MANIFEST = "b446018be23ff83a7ca72f142dfce7c9478aff26bea6fd86e8e0fadc701431ec"


def qualify(original, feed, handoff, output):
    """Preserve the parent and its grader, replacing only the binding and locked packages in a copy."""
    parent = p1.read_json(HERE.parent / "cohesive-results.json")
    if digest(original) != parent["application"] or p1.read_json(handoff / "pin.json") != parent["handoff"]:
        raise ValueError("Expected the qualified compensation application and its original handoff")
    for name, expected in parent["inputs"].items():
        checked(HERE.parent / name, expected)
    manifest = p1.read_json(checked(feed / "dependency-manifest.json", MANIFEST))
    if manifest["sourceRevision"] != REVISION:
        raise ValueError("Unexpected SDK revision")
    output.mkdir(parents=True)
    work = output / "work"
    shutil.copytree(original, work)
    subprocess.run(["git", "apply", "--no-index", str(HERE / "binding.patch")], cwd=work, check=True)
    upgrade(work, feed, "62d776db", MANIFEST)
    result = checks.grade(work, p1.TASKS / "payment/evidence/cohesive", handoff, parent["handoff"])
    p1.dump(output / "grade.json", result)
    if result["kind"] != "passed":
        raise RuntimeError(result)
    inputs = ["binding.patch", "qualify_subjects.py", "../cohesive-results.json", "../Inspect.cs",
              "../inspect_effects.py", "../../../driver/sdk_release.py"]
    report = dict(arm="cohesive", parent=parent["application"], application=digest(work),
                  sdk=REVISION, manifest=MANIFEST, handoff=parent["handoff"], result=result,
                  inputs={name: p1.sha(HERE / name) for name in inputs})
    inspect(work, report)
    report["offlineProviders"] = [p1.NORTH, p1.SOUTH]
    p1.dump(output / "results.json", report)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("original", "feed", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    qualify(options.original.resolve(), options.feed.resolve(), options.handoff.resolve(), options.output.resolve())
