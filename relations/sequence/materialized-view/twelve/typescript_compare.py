"""Compare local TypeScript projections and C# using the same twelve-input scorer and sustained fixture."""
import argparse
from pathlib import Path
import platform
import random
import shutil
import subprocess

from benchmark import sample
from qualify import BASE, HERE, build, pilot
from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

TS = HERE / "typescript"
ARMS = ("csharp", "conventional", "effect", "alchemy")


def substitute(path, *changes):
    """Instrument only staged copies and fail on missing or ambiguous boundaries."""
    source = path.read_text()
    for old, new in changes:
        if source.count(old) != 1:
            raise ValueError(f"Unexpected boundary {old} in {path}")
        source = source.replace(old, new)
    path.write_text(source)


def stage(folder, node, measured):
    """Keep the qualified fixture and substitute the transport or native meter before rebuilding."""
    build(folder, "Conventional", benchmark=measured)
    scorer = folder / "scorer"
    program = scorer / "Program.cs"
    if node or measured:
        shutil.copy(TS / "Metric.cs", scorer)
    if node:
        shutil.copy(TS / "Bridge.cs", folder / "references/Conventional.cs")
        # Feed the existing Npgsql classifier actual pg query text and bound values.
        shutil.copy(BASE / "scorer/Probe.cs", scorer)
        substitute(scorer / "Probe.cs",
                   ("        void Observe(", "    }\n    public void Observe("),
                   ("        }\n    }\n\n    public readonly List<int> ReverseLimits",
                    "        }\n\n    public readonly List<int> ReverseLimits"))
        if measured:
            substitute(program, ("var diagnose =", "using var bridge = new Bridge(args, null);\nvar diagnose ="))
        else:
            substitute(program, ("await using var live =", "using var bridge = new Bridge(args, probe);\nawait using var live ="))
    if measured:
        if not node:
            substitute(program, ("if (diagnose)\n{", "if (diagnose || sustained)\n{"),
                       ("new Sustained(sql, facilities, view, loads)",
                        "new Sustained(sql, facilities, new Meter(view, () => calls, () => finds), loads)"))
        # Read the worker's inner clock. Capture rebuild before verification GetAsync calls.
        substitute(scorer / "Sustained.cs",
                   ("double Ms", "Metric Cost"),
                   ("var start = Stopwatch.GetTimestamp();", ""),
                   ("var elapsed = Stopwatch.GetElapsedTime(start);", "var cost = Metric.Last;"),
                   ("elapsed.TotalMilliseconds", "cost"),
                   ("ms = batch.Sum(t => t.Ms)", "cost = Metric.Sum(batch.Select(t => t.Cost))"),
                   ("await Rebuild();\n            await CheckAll();",
                    "await Rebuild();\n            var rebuild = Metric.Last;\n            await CheckAll();"),
                   ("final, samples, verified", "final, samples, rebuild, verified"))
    if node or measured:
        pilot.build_locked(folder, "Conventional")


def schedule():
    """Shuffle two Williams blocks, balancing positions and immediate predecessors within each."""
    rng = random.Random(230)
    for block in range(2):
        labels = list(ARMS)
        rng.shuffle(labels)
        orders = [[labels[(i + j) % 4] for j in (0, 1, 3, 2)] for i in range(4)]
        rng.shuffle(orders)
        for index, order in enumerate(orders):
            for arm in order:
                yield 4 * block + index, arm


def compare(output):
    """Run controls before any timing and retain the independent fixture and implementation hashes."""
    previous = read_json(HERE / "qualified.json")["conditions"]
    for path, digest in previous["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    files = [p for p in TS.iterdir() if p.suffix in (".cs", ".ts", ".json")]
    files.extend([HERE / name for name in ("typescript_compare.py", "benchmark.py", "qualified.json", "benchmark/Program.cs",
                                           "benchmark/Sustained.cs")])
    inputs = {str(p.relative_to(HERE)): sha(p) for p in sorted(files)}
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "typescript", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "TypeScript build"
        node = output / "node"
        node.mkdir()
        for path in files:
            if path.parent == TS and path.suffix in (".ts", ".json"):
                shutil.copy(path, node)
        with (node / "build.log").open("w") as log:
            run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", cwd=node, stdout=log, stderr=subprocess.STDOUT)
            try:
                run("npm", "run", "build", cwd=node, stdout=log, stderr=subprocess.STDOUT)
            except AdapterError as error:
                raise AdapterError("build", f"See {log.name}") from error
        for name in ("csharp", "worker"):
            for phase in ("grade", "measure"):
                session.condition = name + phase
                stage(output / session.condition, name == "worker", phase == "measure")

        def execute(arm, suffix, mode):
            """Isolate each scorer and benchmark process in a new database pair."""
            database = arm + "_" + suffix
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
            folder = ("csharp" if arm == "csharp" else "worker") + ("measure" if mode == "--sustained" else "grade")
            log = output / f"{database}.log"
            if mode == "--sustained" and arm == "csharp":
                native = sample(output / folder, session.port, port, database, mode)
                result = native["samples"]
                result["peakBytes"] = native["peakBytes"]
            else:
                pilot.run_scorer(session, port, output / folder, database, log, mode)
                result = read_json(log)
            print(database, flush=True)
            return result

        cases = {}
        for arm in ARMS:
            for mode in ("reference", "drop-type", "drop-move"):
                suffix = mode.replace("-", "_")
                result = execute(arm, suffix, mode)
                if result != previous["cases"]["conventional_" + suffix]:
                    raise pilot.VerdictError(session.condition, str(result))
                cases[session.condition] = result
        runs = []
        for index, arm in schedule():
            data = execute(arm, str(index), "--sustained")
            if "failed" in data:
                raise pilot.VerdictError(data["failed"], session.condition)
            costs = [item["cost"] for item in data["samples"]] + [data["rebuild"]]
            peak = max(cost.pop("peak") for cost in costs)
            if arm != "csharp":
                data["peakBytes"] = peak
            if not data["peakBytes"] or any(cost["allocated"] <= 0 for cost in costs):
                raise AdapterError("unsupported", f"Missing memory counters for {session.condition}")
            runs.append(dict(arm=arm, round=index, **data))
        session.report(dict(inputs=inputs, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            node=capture("node", "--version"), host=[platform.system(), platform.release(), platform.machine()],
                            cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    compare(parser.parse_args().output.resolve())
