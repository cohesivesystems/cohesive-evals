"""Measure top-level PostgreSQL costs during the final verified sustained replacement."""
import argparse
from itertools import permutations
from pathlib import Path
import platform
import subprocess
import shutil

from typescript_compare import HERE, pilot, stage, stage_sdks, storage_counts, substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def instrument(folder, variant):
    """Reset immediately before the last backfill and snapshot before the first observer read."""
    scorer = folder / "scorer"
    shutil.copy(HERE / "RebuildCosts.cs", scorer)
    substitute(scorer / "Sustained.cs",
               ("await Rebuild();\n            var rebuild", """await new NpgsqlCommand("select pg_stat_statements_reset()", sql).ExecuteNonQueryAsync();
            await view.BackfillAsync();
            var costs = await RebuildCosts.Read(sql);
            await CheckWrites("rebuild", Enumerable.Range(1, loads));
            var rebuild"""),
               ("final, samples, rebuild,", "final, costs, rebuild,"))
    with (folder / "instrument.log").open("w") as log:
        run("dotnet", "build", "-c", "Release", "--no-restore", f"-p:Variant={variant}",
            cwd=folder, stdout=log, stderr=subprocess.STDOUT)


def measure(output, sdk):
    """Repeat all six orders on the pinned SDKs and C# reference with statement tracking enabled."""
    baseline = read_json(HERE / "grouped-sustained.json")["conditions"]
    paths = ("rebuild_costs.py", "RebuildCosts.cs", "typescript_compare.py", "compare.py",
             "typescript/Metric.cs", "benchmark/Program.cs", "benchmark/Sustained.cs",
             "grouped-sustained.json", "qualified.json")
    inputs = {p: sha(HERE / p) for p in paths}
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(HERE.parent / path) != digest:
            raise ValueError(f"Changed fixture input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "rebuild", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        stage(output / "csharpmeasure", False, True)
        stage_sdks(output, sdk, baseline)
        arms = ("csharp", "parent", "candidate")
        for arm in arms:
            instrument(output / (arm + "measure"), "Conventional" if arm == "csharp" else "Cohesive")
        statements = {}
        runs = []
        for index, order in enumerate(permutations(arms)):
            for arm in order:
                database = arm + str(index)
                session.condition = database
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
                log = output / f"{database}.log"
                pilot.run_scorer(session, port, output / (arm + "measure"), database, log, "--sustained")
                data = read_json(log)
                if "failed" in data:
                    raise pilot.VerdictError(data["failed"], database)
                if not any(s["planMs"] > 0 for s in data["costs"]):
                    raise ValueError("Missing plan observations")
                for item in data["costs"]:
                    query = item.pop("query")
                    item["statement"] = statements.setdefault(query, len(statements))
                if arm != "csharp":
                    layout = storage_counts(session, database, grouped=arm == "candidate", loads=2048, stops=5)
                    for phase in ("initial", "final"):
                        if any(data[phase][key] != layout[key] for key in ("rows", "memberships")):
                            raise pilot.VerdictError("dependency layout", database)
                runs.append(dict(round=index, arm=arm, costs=data["costs"], rebuild=data["rebuild"],
                                 verified=data["verified"]))
                print(database, flush=True)
        session.report(dict(inputs=inputs, revisions=baseline["revisions"], groupedSource=baseline["groupedSource"],
                            mongoImageId=image, dotnet=capture("dotnet", "--version"), statements=list(statements),
                            host=[platform.system(), platform.release(), platform.machine()], runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
