"""Run verified distribution and scale histories against the grouped Load Search SDK."""
import argparse
import json
from pathlib import Path
import shutil

from compare import BASE, HERE, pilot
from persistence import prepare, rebuild
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.errors import AdapterError
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def history(session, port, output, count, shape, builds, statements):
    """Use one fresh database, retaining server statements and independently checked writes."""
    name = f"{shape}{count}"
    session.condition = name
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
    log = output / f"{name}.log"
    with log.open("w") as stream, log.with_suffix(".err").open("w") as errors:
        try:
            run("dotnet", "bin/Release/net10.0/LoadSearch.dll", session.port, port, name, str(count), shape,
                str(builds), cwd=output / "candidate", stdout=stream, stderr=errors, timeout=1800)
        except AdapterError as error:
            detail = log.with_suffix(".err").read_text()
            if "System.IO.InvalidDataException:" in detail:
                raise pilot.VerdictError("stored documents or write set", detail) from error
            raise
    fixture, *samples = map(json.loads, log.read_text().splitlines())
    if len(samples) != 4 * builds:
        raise ValueError("Incomplete operation log")
    for sample in samples:
        trace = sample["trace"]
        if sample["mode"] == "rebuild":
            after = trace["after"]
            if (after["generations"], after["documents"], after["roots"], after["memberships"]) != (
                    1, count, count, 12 * count):
                raise pilot.VerdictError("published storage", str(after))
        for cost in trace["costs"]:
            query = cost.pop("query")
            cost["statement"] = statements.setdefault(query, len(statements))
    print(name, flush=True)
    return dict(count=count, shape=shape, sizes=fixture["sizes"], samples=samples)


def measure(output, sdk):
    """Compare flat and concentrated demand at matched cardinalities with normal maintenance."""
    baseline = read_json(HERE / "children-comparison.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "scale", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, revision, baseline["groupedSource"])
        scorer = output / "candidate/scorer"
        shutil.copy(HERE / "Scale.cs", scorer / "Program.cs")
        for path in ("GenerationProbe.cs", "RebuildCosts.cs"):
            shutil.copy(HERE / path, scorer)
        rebuild(output / "candidate", "scale")
        statements = {}
        runs = []
        for count, builds, shapes in [(10000, 6, ("flat", "skew")), (100000, 3, ("skew", "flat"))]:
            for shape in shapes:
                runs.append(history(session, port, output, count, shape, builds, statements))
        paths = ("scale.py", "Scale.cs", "GenerationProbe.cs", "RebuildCosts.cs", "persistence.py", "child_latency.py",
                 "benchmark/Program.cs", "benchmark/Sustained.cs", "compare.py", "typescript_compare.py",
                 "children-comparison.json", "qualified.json")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
