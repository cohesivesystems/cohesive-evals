"""Compare immediate and buffered GIN maintenance with explicit cleanup on verified grouped rebuilds."""
import argparse
from pathlib import Path
import shutil

from compare import BASE, HERE, build, compile_sdk, group_dependencies, pilot, storage_counts
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def instrument(folder):
    """Retain the full warmup and all write/document checks, adding counters outside the timer."""
    scorer = folder / "scorer"
    for name in ("GinProbe.cs", "RebuildCosts.cs"):
        shutil.copy(HERE / name, scorer)
    substitute(scorer / "Program.cs",
               ("List<object> samples = [];", "var gin = new GinProbe(sql); List<object> samples = [];"),
               ("var mode in modes", 'var mode in warm ? modes : new[] { "rebuild" }'),
               ('    await Exec("truncate writes;', '''    if (!warm) await gin.Prepare(args[2].StartsWith("buffered"));
    await Exec("truncate writes;'''),
               ("    // Snapshot before", """    var costs = warm ? null : await RebuildCosts.Read(sql);
    // Snapshot before"""),
               ("if (!warm && !diagnose) samples.Add(new { mode, roots, ms = timer.Elapsed.TotalMilliseconds, allocated, selects, rows, finds, returned });",
                """if (!warm)
    {
        samples.Add(new { roots, ms = timer.Elapsed.TotalMilliseconds, costs, gin = await gin.Measure() });
    }"""))


def compare(output, sdk):
    """Alternate order within each size and retain server execution, WAL and verified lookup costs."""
    baseline = read_json(HERE / "ordered-comparison.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "gin", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        archive = output / "sdk.tar"
        source = output / "sdk"
        source.mkdir()
        run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
        run("tar", "-xf", archive, "-C", source)
        template = output / "template"
        build(template, "Cohesive", benchmark=True)
        if group_dependencies(template) != baseline["groupedSource"]:
            raise ValueError("Changed grouped binding")
        instrument(template)
        folder = output / "measure"
        compile_sdk(folder, template, source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj")
        observations = []
        queries = {}
        for index in range(6):
            shapes = [(512, 2), (2048, 5)]
            for loads, stops in shapes[::1 if index % 2 == 0 else -1]:
                arms = ("immediate", "buffered")
                for arm in arms if index % 2 == 0 else reversed(arms):
                    name = f"{arm}{loads}_{index}"
                    session.condition = name
                    capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
                    log = output / f"{name}.log"
                    pilot.run_scorer(session, port, folder, name, log, "--scale", str(loads), str(stops))
                    sample, = read_json(log)
                    dependency, = [c for c in sample.pop("costs")
                                   if 'insert into "public".cohesive_root_dependencies' in c["query"]]
                    sample["dependency"] = dependency
                    layout = storage_counts(session, name, grouped=True, loads=loads, stops=stops)
                    for field, key in (("dependency", "query"), ("gin", "lookup")):
                        query = sample[field].pop(key)
                        if queries.setdefault(field, query) != query:
                            raise ValueError("Changed statement across runs")
                    observations.append(dict(arm=arm, round=index, storage=layout, **sample))
                    print(name, flush=True)
        paths = ("gin_updates.py", "GinProbe.cs", "RebuildCosts.cs", "compare.py", "typescript_compare.py",
                 "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json", "ordered-comparison.json")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, queries=queries, runs=observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    compare(args.output.resolve(), args.sdk.resolve())
