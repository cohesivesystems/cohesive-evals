"""Challenge P2 warehouse restrictions and inspect the registered Cohesive effects offline."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from qualify_preferences import HERE, digest, grade, p1
import inspect_effects


def checked(folder, arm):
    """Return the exact application and grade, rejecting unqualified copies."""
    report = p1.read_json(folder / "results.json")
    work = folder / "work"
    if report["arm"] != arm or digest(work) != report["application"]:
        raise ValueError("Expected the qualified " + arm + " reference")
    return work, report


def challenge(conventional, cohesive, handoff, output):
    """Remove one warehouse check in a copy and require detection before recording any evidence."""
    app, parent = checked(conventional, "conventional")
    model, qualified = checked(cohesive, "cohesive")
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        # Reuse the P1 probe and its actual startup wiring, changing only selection assertions.
        shutil.copyfile(inspect_effects.HERE / "Inspect.cs", root / "Inspect.cs")
        subprocess.run(["git", "apply", "--no-index", str(HERE / "probe.patch")], cwd=root, check=True)
        with patch.object(inspect_effects, "HERE", root):
            inspect_effects.inspect(model, qualified)

        broken = root / "unchecked"
        shutil.copytree(app, broken)
        p1.replace(broken / p1.PROJECT / "ReservationRoute.cs", "allowed.Contains(choice)",
                   '(choice is "North" or "South")')
        control = grade("conventional", broken, handoff, parent["handoff"])
        print(control)
        if control.get("assertion") != "restricted/wrong-provider" or control["kind"] != "behavioral":
            raise RuntimeError(control)
        inputs = ["challenge.py", "probe.patch", "../compensation/Inspect.cs", "../compensation/inspect_effects.py"]
        p1.dump(output, dict(unrestricted=control, application=digest(broken), parent=parent["application"],
                             offline=qualified["application"], providers=[p1.NORTH, p1.SOUTH],
                             inputs={name: p1.sha(HERE / name) for name in inputs}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("conventional", "cohesive", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    challenge(options.conventional.resolve(), options.cohesive.resolve(), options.handoff.resolve(),
              options.output.resolve())
