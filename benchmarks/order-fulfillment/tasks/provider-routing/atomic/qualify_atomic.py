"""Replay atomic service admission on the unchanged provider-routing checkpoint and fault panel."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from replay import qualify as replay

routing = replay.routing


def stage(original, work):
    """Refuse changes to the qualified SDK replay before applying the service declaration."""
    report = routing.read_json(replay.HERE / "results.json")
    if routing.files(original / routing.PROJECT) != report["application"]:
        raise ValueError("Unexpected SDK replay application")
    if routing.sha(original / "routing.sql") != report["inputs"]["routing.sql"]:
        raise ValueError("Unexpected migration")
    shutil.copytree(original, work)
    subprocess.run(["git", "apply", "--no-index", str(HERE / "binding.patch")], cwd=work, check=True)
    shutil.copyfile(HERE / "Admission.cs", work / routing.PROJECT / "Admission.cs")


def qualify(original, handoff, output):
    """Repeat the original cases against the same database, search snapshot and provider ledgers."""
    pin = routing.read_json(handoff / "pin.json")
    if pin != routing.read_json(replay.HERE / "results.json")["handoff"]:
        raise ValueError("Expected the archived Cohesive handoff")
    output.mkdir(parents=True)
    reference = output / "reference"
    stage(original, reference)
    cases = {}
    for name in ("reference", *replay.CONTROLS):
        work = output / name
        if name in replay.CONTROLS:
            path, anchor, change, assertion = replay.CONTROLS[name]
            shutil.copytree(reference, work)
            routing.replace(work / path, anchor, change)
        result = routing.grade(work, replay.ARCHIVE, handoff, pin)
        routing.dump(output / (name + ".json"), result)
        print(name, result["kind"], result.get("assertion", ""), flush=True)
        if name == "reference":
            if result["kind"] != "passed":
                raise RuntimeError(result)
        elif result["kind"] != "behavioral" or result["assertion"] != assertion:
            raise RuntimeError(result)
        cases[name] = result
    inputs = ("binding.patch", "Admission.cs", "qualify_atomic.py", "../qualify_routing.py", "../replay/results.json")
    routing.dump(output / "results.json", dict(sdk=replay.REVISION, handoff=pin, cases=cases,
        inputs={name: routing.sha(HERE / name) for name in inputs}, application=routing.files(reference / routing.PROJECT)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("original", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    qualify(options.original.resolve(), options.handoff.resolve(), options.output.resolve())
