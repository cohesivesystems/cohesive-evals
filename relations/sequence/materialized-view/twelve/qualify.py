"""Qualify both twelve-input references against isolated PostgreSQL and MongoDB fixtures."""
import argparse
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE.parents[2]))
from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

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
    with (folder / "build.log").open("w") as log:
        options = dict(cwd=folder, stdout=log, stderr=subprocess.STDOUT)
        props = [f"-p:Variant={arm}", "-p:NuGetAudit=false"]
        run("dotnet", "restore", *props, "--locked-mode", "--source", BASE / "sdk",
            "--source", "https://api.nuget.org/v3/index.json", **options)
        try:
            run("dotnet", "build", "-c", "Release", "--no-restore", *props, **options)
        except AdapterError as error:
            raise AdapterError("build", f"See {log.name}") from error


def main(output):
    """Run identical schedules and a dropped-delivery control with no model calls."""
    with verification_run(output, "twelve", pilot.VerdictError) as session, pilot.mongo(session) as (port, image):
        paths = [HERE / "Contract.cs", HERE / "qualify.py", BASE / "scorer/Probe.cs",
                 BASE / "LoadSearch.csproj", BASE / "sdk/SHA256SUMS"]
        for directory, pattern in ((HERE / "references", "*.cs"), (HERE / "scorer", "*.cs"), (BASE / "locks", "*.json")):
            paths.extend(sorted(directory.glob(pattern)))
        for line in (BASE / "sdk/SHA256SUMS").read_text().splitlines():
            expected, package = line.split()
            if sha(BASE / "sdk" / package) != expected:
                raise AdapterError("configuration", package)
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
                with path.open("w") as log:
                    run("dotnet", "bin/Release/net10.0/LoadSearch.dll", session.port, port, database,
                        mode, cwd=folder, stdout=log, stderr=subprocess.STDOUT)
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
