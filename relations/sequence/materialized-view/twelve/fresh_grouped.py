"""Compare grouped inserts with grouped upserts on new generations only, using paired orders."""
import argparse
from pathlib import Path
import random

from rebuild_costs import instrument
from typescript_compare import HERE, compile_sdk, group_dependencies, pilot, stage, storage_counts
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def compare(output, sdk):
    """Build from the pinned v4 archive, calibrate both versions and trace final replacements."""
    baseline = read_json(HERE / "grouped-sustained.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    paths = ("fresh_grouped.py", "fresh-grouped.patch", "rebuild_costs.py", "RebuildCosts.cs",
             "typescript_compare.py", "compare.py", "typescript/Metric.cs", "benchmark/Program.cs",
             "benchmark/Sustained.cs", "grouped-sustained.json", "qualified.json")
    inputs = {p: sha(HERE / p) for p in paths}
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "fresh", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        def execute(arm, phase, name, mode):
            """Run the unchanged schedule in new databases and collect its structured result."""
            session.condition = name
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
            log = output / f"{name}.log"
            pilot.run_scorer(session, port, output / (arm + phase), name, log, mode)
            return read_json(log)

        archive = output / "base.tar"
        run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
        for phase in ("grade", "measure"):
            template = output / phase
            stage(template, False, phase == "measure", sdk_template=True)
            if group_dependencies(template) != baseline["groupedSource"]:
                raise ValueError("Changed grouped binding")
        cases = {}
        for arm in ("upsert", "insert"):
            session.condition = arm
            source = output / arm
            source.mkdir()
            run("tar", "-xf", archive, "-C", source)
            if arm == "insert":
                run("git", "apply", HERE / "fresh-grouped.patch", cwd=source)
            adapter = source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
            for phase in ("grade", "measure"):
                compile_sdk(output / (arm + phase), output / phase, adapter)
            instrument(output / (arm + "measure"), "Cohesive")
            for mode in ("reference", "drop-type", "drop-move"):
                suffix = mode.replace("-", "_")
                name = arm + "_" + suffix
                result = execute(arm, "grade", name, mode)
                if result != baseline["cases"]["candidate_" + suffix]:
                    raise pilot.VerdictError(name, str(result))
                cases[name] = result

        orders = [("upsert", "insert"), ("insert", "upsert")] * 3
        random.Random(768).shuffle(orders)
        runs = []
        for index, order in enumerate(orders):
            for arm in order:
                name = arm + str(index)
                data = execute(arm, "measure", name, "--sustained")
                if "failed" in data:
                    raise pilot.VerdictError(data["failed"], name)
                layout = storage_counts(session, name, grouped=True, loads=2048, stops=5)
                for phase in ("initial", "final"):
                    if any(layout[k] != data[phase][k] for k in ("rows", "memberships")):
                        raise pilot.VerdictError("dependency layout", name)
                cost, = [item for item in data["costs"] if "insert into" in item["query"]
                         and "cohesive_root_dependencies" in item["query"]]
                if ("on conflict" in cost["query"]) != (arm == "upsert"):
                    raise ValueError("Unexpected dependency statement")
                runs.append(dict(arm=arm, round=index, storage=layout, verified=data["verified"],
                                 ms=data["rebuild"]["ms"], dependency=cost))
                print(name, flush=True)
        session.report(dict(inputs=inputs, revision=revision, cases=cases, runs=runs,
                            dotnet=capture("dotnet", "--version"), mongoImageId=image))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    compare(args.output.resolve(), args.sdk.resolve())
