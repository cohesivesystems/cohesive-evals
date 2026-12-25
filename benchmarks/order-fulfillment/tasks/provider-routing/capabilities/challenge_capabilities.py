"""Challenge P3 independently of the main grade and exercise the actual Cohesive registration."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from parent import HERE, checks, digest, grade, p1, p2
from challenge import checked, inspect_effects
import wire


def observe(arm, folder, handoff, output):
    """Reuse P2's private POST observer on a fresh P3 schedule, retaining P3 provenance."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "observations.json"
        with patch.object(p2.verify_preferences, "exercise", checks.exercise):
            wire.observe(arm, folder, handoff, path)
        record = p1.read_json(path)
    inputs = ["../preferences/wire.py", "../preferences/wire.patch", "../preferences/challenge.py",
              "challenge_capabilities.py", "verify_capabilities.py", arm + "-results.json"]
    record["inputs"] = {name: p1.sha(HERE / name) for name in inputs}
    p1.dump(output, record)


def challenge(conventional, cohesive, handoff, output):
    """Reject a partial match even when both providers together could cover the order."""
    app, parent = checked(conventional, "conventional")
    model, qualified = checked(cohesive, "cohesive")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copyfile(inspect_effects.HERE / "Inspect.cs", root / "Inspect.cs")
        for delta in (p2.HERE / "probe.patch", HERE / "probe.patch"):
            subprocess.run(["git", "apply", "--no-index", str(delta)], cwd=root, check=True)
        with patch.object(inspect_effects, "HERE", root):
            inspect_effects.inspect(model, qualified)

        broken = root / "partial"
        shutil.copytree(app, broken)
        # Preserve ordinary orders so the mutant reaches the multi-service case.
        p1.replace(broken / p1.PROJECT / "ReservationRoute.cs", "required.All(service =>",
                   "required.Length == 0 || required.Any(service =>")
        result = grade("conventional", broken, handoff, parent["handoff"])
        print(result)
        if result.get("assertion") != "split/denied" or result["kind"] != "behavioral":
            raise RuntimeError(result)
        inputs = ["challenge_capabilities.py", "probe.patch", "../preferences/probe.patch",
                  "../preferences/challenge.py", "../compensation/Inspect.cs", "../compensation/inspect_effects.py",
                  "conventional-results.json", "cohesive-results.json", "verify_capabilities.py"]
        p1.dump(output, dict(parent=parent["application"], application=digest(broken), partial=result,
                             offline=qualified["application"], providers=[p1.NORTH, p1.SOUTH],
                             inputs={name: p1.sha(HERE / name) for name in inputs}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(required=True)
    observe_parser = modes.add_parser("observe")
    observe_parser.set_defaults(run=observe)
    observe_parser.add_argument("arm", choices=p2.PARENTS)
    observe_parser.add_argument("folder", type=Path)
    challenge_parser = modes.add_parser("challenge")
    challenge_parser.set_defaults(run=challenge)
    challenge_parser.add_argument("conventional", type=Path)
    challenge_parser.add_argument("cohesive", type=Path)
    for mode in (observe_parser, challenge_parser):
        mode.add_argument("handoff", type=Path)
        mode.add_argument("output", type=Path)
    kwargs = vars(parser.parse_args())
    run = kwargs.pop("run")
    run(**{key: value.resolve() if isinstance(value, Path) else value for key, value in kwargs.items()})
