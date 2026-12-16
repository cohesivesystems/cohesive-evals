"""Qualify both twelve-input references against isolated PostgreSQL and MongoDB fixtures."""
import argparse
import importlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE.parents[2]))
from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

# Share the original database lifecycle and observation implementation.
sys.path.insert(0, str(BASE))
pilot = importlib.import_module("relations.sequence.materialized-view.qualify")

CHECKS = ("page", "collections", "shared", "late", "chain", "reassign", "move", "retry", "recovery", "overflow", "rebuild")


def build(folder, arm, *, benchmark=False):
    """Compile only the selected arm and the private scorer under the original package lock."""
    folder.mkdir()
    shutil.copy(BASE / "LoadSearch.csproj", folder)
    shutil.copy(BASE / "locks" / f"{arm}.json", folder / "packages.lock.json")
    shutil.copy(HERE / "Contract.cs", folder)
    if benchmark:
        shutil.copytree(HERE / "benchmark", folder / "scorer")
        shutil.copy(HERE / "scorer/Schema.cs", folder / "scorer")
    else:
        shutil.copytree(HERE / "scorer", folder / "scorer")
        shutil.copy(BASE / "scorer/Probe.cs", folder / "scorer")
    (folder / "references").mkdir()
    shutil.copy(HERE / f"references/{arm}.cs", folder / "references")
    pilot.build_locked(folder, arm)


def main(output):
    """Run identical schedules and a dropped-delivery control with no model calls."""
    with verification_run(output, "twelve", pilot.VerdictError) as session, pilot.mongo(session) as (port, image):
        paths = [HERE / "Contract.cs", HERE / "qualify.py", BASE / "scorer/Probe.cs",
                 BASE / "LoadSearch.csproj", BASE / "sdk/SHA256SUMS", BASE / "qualify.py"]
        for directory, pattern in ((HERE / "references", "*.cs"), (HERE / "scorer", "*.cs"), (BASE / "locks", "*.json")):
            paths.extend(sorted(directory.glob(pattern)))
        pilot.verify_packages()
        results = {}
        for arm in ("Conventional", "Cohesive"):
            folder = output / arm
            session.condition = arm
            build(folder, arm)
            for mode, expected in (("reference", None), ("drop-type", "chain"), ("drop-move", "move")):
                database = f"{arm}_{mode}".lower().replace("-", "_")
                session.condition = database
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
                path = folder / f"{mode}.log"
                pilot.run_scorer(session, port, folder, database, path, mode)
                result = json.loads(path.read_text())
                results[database] = result
                dump(output / "observations.json", results)
                if result["failed"] != expected:
                    raise pilot.VerdictError(result["failed"] or expected, str(result))
                if result["passed"] != list(CHECKS[:CHECKS.index(expected)] if expected else CHECKS):
                    raise AdapterError("protocol", f"Incomplete schedule in {path}")
                print(database, result, flush=True)
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"), cases=results,
                            inputs={str(p.relative_to(BASE)): sha(p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    main(parser.parse_args().output.resolve())
