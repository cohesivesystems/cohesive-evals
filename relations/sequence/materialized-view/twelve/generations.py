"""Track committed 50-root rebuilds and an explicit cleanup control on fresh databases."""
import argparse
import json
from pathlib import Path
import shutil

from child_latency import CYCLES, response, worker
from compare import BASE, HERE, pilot, storage_counts
from persistence import prepare, rebuild
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

GENERATIONS = 12


def observe(output):
    """Include the initial build and bracket only rebuilds, retaining both verified refreshes."""
    folder = output / "candidate"
    for name in ("GenerationProbe.cs", "RebuildCosts.cs"):
        shutil.copy(HERE / name, folder / "scorer")
    substitute(folder / "scorer/Program.cs",
               (f"Enumerable.Repeat(false, {CYCLES}).Prepend(true)", f"Enumerable.Repeat(false, {GENERATIONS})"),
               ("List<object> samples = [];", """await Exec("create extension pageinspect");
var probe = new GenerationProbe(sql, args[2].StartsWith("vacuum"));
List<object> samples = [];"""),
               ('    await Exec("truncate writes;', '''    if (mode == "rebuild") await probe.Begin();
    await Exec("truncate writes;'''),
               ("allocated, selects, rows, finds, returned",
                'allocated, selects, rows, finds, returned, trace = mode == "rebuild" ? await probe.End() : null'))
    rebuild(folder, "probe")


def series(session, port, output, name, statements):
    """Collect one continuous history and fail if any publication or membership check changes."""
    session.condition = name
    with worker(session, port, output / "candidate", name, True) as process:
        for cycle in range(GENERATIONS):
            print("run", file=process.stdin, flush=True)
            line = response(process, name)
            if cycle + 1 < GENERATIONS and line != "ready":
                raise ValueError("Lost cycle barrier")
        samples = json.loads(line)
        if process.wait(timeout=30) or len(samples) != GENERATIONS * 3:
            raise ValueError("Incomplete workload")
    layout = storage_counts(session, name, grouped=True)
    previous = None
    digest = None
    for sample in samples[::3]:
        trace = sample["trace"]
        before, after = trace["before"], trace["after"]
        if before["published"] != previous or not after["published"] or after["published"] == previous:
            raise pilot.VerdictError("generation switch", str(trace["generation"]))
        previous = after["published"]
        digest = digest or after["digest"]
        if (after["generations"], after["documents"], after["roots"], after["memberships"],
                after["digest"]) != (1, 512, 512, 5696, digest):
            raise pilot.VerdictError("committed layout", str(after))
        # Keep the transaction boundaries and storage statements, excluding verifier SQL.
        costs = []
        for cost in trace["costs"]:
            query = cost.pop("query")
            if query in ("COMMIT", "ROLLBACK") or "cohesive_root_" in query:
                cost["statement"] = statements.setdefault(query, len(statements))
                costs.append(cost)
        trace["costs"] = costs
    return samples


def measure(output, sdk):
    """Alternate ordinary operation and a single forced vacuum across independent pairs."""
    baseline = read_json(HERE / "children-comparison.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "generations", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, revision, baseline["groupedSource"])
        observe(output)
        statements = {}
        runs = []
        for index in range(4):
            arms = ("normal", "vacuum")
            for arm in arms if index % 2 == 0 else reversed(arms):
                name = f"{arm}{index}_50"
                samples = series(session, port, output, name, statements)
                runs.append(dict(round=index, arm=arm, samples=samples))
                print(name, flush=True)
        paths = ("generations.py", "GenerationProbe.cs", "RebuildCosts.cs", "persistence.py", "child_latency.py",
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
