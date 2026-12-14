"""Compare local TypeScript projections and C# using the same twelve-input scorer and sustained fixture."""
import argparse
from pathlib import Path
import platform
import random
import shutil
import subprocess

from benchmark import sample
from compare import compile_sdk, group_dependencies, storage_counts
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


def stage(folder, node, measured, *, sdk_template=False):
    """Keep the qualified fixture and substitute the transport or native meter before rebuilding."""
    build(folder, "Cohesive" if sdk_template else "Conventional", benchmark=measured)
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
    if not sdk_template and (node or measured):
        pilot.build_locked(folder, "Conventional")


def stage_sdks(output, sdk, baseline):
    """Build both pinned SDK snapshots against the same staged meter and frozen scorer."""
    for phase in ("grade", "measure"):
        stage(output / phase, False, phase == "measure", sdk_template=True)
    # The v3 programs must be independent copies before opting v4 into grouping.
    for arm in ("parent", "candidate"):
        revision = baseline["revisions"][arm]
        archive = output / f"{arm}.tar"
        run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
        source = output / f"{arm}-sdk"
        source.mkdir()
        run("tar", "-xf", archive, cwd=source)
        adapter = source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
        for phase in ("grade", "measure"):
            template = output / phase
            if arm == "candidate" and group_dependencies(template) != baseline["groupedSource"]:
                raise ValueError("Grouped binding differs from the sustained qualification")
            compile_sdk(output / (arm + phase), template, adapter)


def schedule(arms):
    """Shuffle Williams blocks to balance positions and immediate predecessors."""
    rng = random.Random(230)
    offsets = (0, 1, 3, 2) if len(arms) == 4 else (0, 1, 5, 2, 4, 3)
    for block in range(2 if len(arms) == 4 else 1):
        labels = list(arms)
        rng.shuffle(labels)
        orders = [[labels[(i + j) % len(arms)] for j in offsets] for i in range(len(arms))]
        rng.shuffle(orders)
        for index, order in enumerate(orders):
            for arm in order:
                yield len(arms) * block + index, arm


def compare(output, sdk):
    """Run controls before any timing and retain the independent fixture and implementation hashes."""
    previous = read_json(HERE / "qualified.json")["conditions"]
    for path, digest in previous["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    files = [p for p in TS.iterdir() if p.suffix in (".cs", ".ts", ".json")]
    files.extend([HERE / name for name in ("typescript_compare.py", "benchmark.py", "qualified.json", "benchmark/Program.cs",
                                           "benchmark/Sustained.cs")])
    configuration = {}
    arms = ARMS
    if sdk:
        files.extend([HERE / "compare.py", HERE / "grouped-sustained.json"])
        baseline = read_json(HERE / "grouped-sustained.json")["conditions"]
        configuration = {key: baseline[key] for key in ("revisions", "groupedSource")}
        arms += ("parent", "candidate")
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

        if sdk:
            session.condition = "SDK builds"
            stage_sdks(output, sdk, baseline)

        def execute(arm, suffix, mode):
            """Isolate each scorer and benchmark process in a new database pair."""
            database = arm + "_" + suffix
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
            host = "worker" if arm in ARMS[1:] else arm
            folder = host + ("measure" if mode == "--sustained" else "grade")
            log = output / f"{database}.log"
            if mode == "--sustained" and host != "worker":
                native = sample(output / folder, session.port, port, database, mode)
                result = native["samples"]
                result["peakBytes"] = native["peakBytes"]
            else:
                pilot.run_scorer(session, port, output / folder, database, log, mode)
                result = read_json(log)
            print(database, flush=True)
            return result

        cases = {}
        for arm in arms:
            reference = "conventional_" if arm in ARMS else "cohesive_"
            for mode in ("reference", "drop-type", "drop-move"):
                suffix = mode.replace("-", "_")
                result = execute(arm, suffix, mode)
                if result != previous["cases"][reference + suffix]:
                    raise pilot.VerdictError(session.condition, str(result))
                cases[session.condition] = result
        runs = []
        for index, arm in schedule(arms):
            data = execute(arm, str(index), "--sustained")
            if "failed" in data:
                raise pilot.VerdictError(data["failed"], session.condition)
            costs = [item["cost"] for item in data["samples"]] + [data["rebuild"]]
            peak = max(cost.pop("peak") for cost in costs)
            if arm in ARMS[1:]:
                data["peakBytes"] = peak
            if not data["peakBytes"] or any(cost["allocated"] <= 0 for cost in costs):
                raise AdapterError("unsupported", f"Missing memory counters for {session.condition}")
            if arm not in ARMS:
                layout = storage_counts(session, session.condition, grouped=arm == "candidate", loads=2048, stops=5)
                for phase in ("initial", "final"):
                    if any(data[phase][key] != layout[key] for key in ("rows", "memberships")):
                        raise pilot.VerdictError(f"{phase} dependency counts", session.condition)
                data["storage"] = layout
            runs.append(dict(arm=arm, round=index, **data))
        session.report(dict(inputs=inputs, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            node=capture("node", "--version"), host=[platform.system(), platform.release(), platform.machine()],
                            cases=cases, runs=runs, **configuration))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sdk", type=Path, help="include the two pinned Cohesive revisions from #229")
    args = parser.parse_args()
    compare(args.output.resolve(), args.sdk.resolve() if args.sdk else None)
