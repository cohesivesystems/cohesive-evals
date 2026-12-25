"""Replay P2 with private provider-side field observation on the exact qualified applications."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

from qualify_preferences import HERE, PARENTS, checks, grade, p1, runtime, verify_preferences
from challenge import checked

FIELDS = {
    "/reservations": ["orderId", "quantity", "sku"],
    "/releases": ["orderId", "reservationReference"],
}


def shapes(node):
    """Read only operation paths and distinct JSON field sets after the participant stops."""
    script = """import json, sqlite3
with sqlite3.connect('/tmp/partner.sqlite') as db:
    print(json.dumps([[path, json.loads(fields)] for path, fields in db.execute(
        'SELECT DISTINCT path,fields FROM wire ORDER BY path,fields')]))
"""
    return json.loads(subprocess.check_output(["docker", "exec", node, "python", "-c", script],
                                              text=True, timeout=10))


def observe(arm, folder, handoff, output):
    """Check every observed POST against the independent field contract on a clean restore."""
    app, report = checked(folder, arm)
    schedule = verify_preferences.exercise

    def exercise(host, nodes, north, prior):
        """Retain P2 assertions and require exactly the expected wire shapes per provider."""
        schedule(host, nodes, north, prior)
        observed = {name: shapes(node) for name, node in nodes.items()}
        for name in (p1.NORTH, p1.SOUTH):
            paths = ["/reservations"] if name == p1.NORTH else ["/releases", "/reservations"]
            p1.v1.equal("wire/" + name, [[path, FIELDS[path]] for path in paths], observed[name])
        return dict(kind="passed", shapes=observed)

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for filename in ("release_provider.py", "south_release.py"):
            shutil.copyfile(checks.HERE / filename, root / filename)
        subprocess.run(["git", "apply", "--no-index", str(HERE / "wire.patch")], cwd=root, check=True)
        with runtime(arm), patch.object(checks, "HERE", root), patch.object(verify_preferences, "exercise", exercise):
            result = grade(arm, app, handoff, report["handoff"])
    print(arm, result)
    if result["kind"] != "passed":
        raise RuntimeError(result)
    inputs = ["wire.py", "wire.patch", arm + "-results.json", "challenge.py"]
    p1.dump(output, dict(application=report["application"], result=result,
                         inputs={name: p1.sha(HERE / name) for name in inputs}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=PARENTS)
    for argument in ("folder", "handoff", "output"):
        parser.add_argument(argument, type=Path)
    options = parser.parse_args()
    observe(options.arm, options.folder.resolve(), options.handoff.resolve(), options.output.resolve())
