"""Measure page-size sensitivity, batch and commit waits, and PostgreSQL statement costs."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess

from child_latency import CYCLES, instrument, response, stage, worker
from compare import BASE, HERE, pilot, storage_counts
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def prepare(output, sdk, revision, grouped):
    """Extend the staged latency probe without touching the SDK checkout or reference."""
    stage(output, sdk, dict(revisions={"candidate": revision}, groupedSource=grouped), control=True)
    folder = output / "candidate"
    # The database name encodes the page size so both processes use one binary.
    substitute(folder / "scorer/Program.cs",
               ('"bench", 20, operators', '"bench", int.Parse(args[2].Split(\'_\')[1]), operators'))
    rebuild(folder, "control")


def rebuild(folder, label):
    """Recompile the staged project after adding the page selector or timing boundaries."""
    with (folder.parent / f"{label}.log").open("w") as log:
        run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Cohesive",
            cwd=folder, stdout=log, stderr=subprocess.STDOUT)


def trace(output):
    """Add phase markers and driver counters only after all uninstrumented pairs finish."""
    folder = output / "candidate"
    root = output / "candidate-sdk"
    adapter = root / "src/adapters/Cohesive.Adapters.Postgres"
    instrument(root, adapter)
    source = adapter / "PostgresRootedView.cs"
    substitute(source,
               ("if (advance is not null", 'PageLatency.End("batch"); if (advance is not null'),
               ('PageLatency.End("persist");', 'PageLatency.End("commitAndDispose");'),
               ("await retire.ExecuteNonQueryAsync(ct);", '''PageLatency.End("control");
        await retire.ExecuteNonQueryAsync(ct);
        PageLatency.End("retire");'''))
    shutil.copy(HERE / "RebuildCosts.cs", folder / "scorer")
    substitute(folder / "scorer/Program.cs",
               ("    var timer = Stopwatch.StartNew();", "    PageLatency.Begin(); var timer = Stopwatch.StartNew();"),
               ("    timer.Stop();", "    timer.Stop(); var timing = PageLatency.Snapshot();"),
               ("if (diagnose)\n{", "{"),
               ("    int roots = mode switch", "    var costs = await RebuildCosts.Read(sql);\n    int roots = mode switch"),
               ("allocated, selects, rows, finds, returned",
                "allocated, selects, rows, finds, returned, timing, driver, costs"))
    rebuild(folder, "instrument")


def pair(session, port, output, index, statements):
    """Alternate complete verified cycles, interning the observed SQL once across all runs."""
    sizes = (20, 50) if index % 2 == 0 else (50, 20)
    with ExitStack() as stack:
        workers = {}
        for size in sizes:
            prefix = "control" if statements is None else "pages"
            name = f"{prefix}{index}_{size}"
            session.condition = name
            workers[name] = (size, stack.enter_context(worker(session, port, output / "candidate", name, True)))
        for cycle in range(CYCLES + 1):
            for name in (workers if cycle == 0 or cycle % 2 else reversed(workers)):
                session.condition = name
                size, process = workers[name]
                print("run", file=process.stdin, flush=True)
                line = response(process, name)
                if cycle < CYCLES:
                    if line != "ready":
                        raise ValueError("Lost cycle barrier")
                    continue
                samples = json.loads(line)
                if process.wait(timeout=30) or len(samples) != CYCLES * 3:
                    raise ValueError("Incomplete cycle data")
                for sample in samples:
                    for cost in sample.get("costs", []):
                        query = cost.pop("query")
                        cost["statement"] = statements.setdefault(query, len(statements))
                layout = storage_counts(session, name, grouped=True)
                print(name, flush=True)
                yield dict(round=index, size=size, storage=layout, samples=samples)


def measure(output, sdk):
    """Run on fresh databases with planning statistics and record the server settings."""
    baseline = read_json(HERE / "children-comparison.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "persistence", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, revision, baseline["groupedSource"])
        settings = capture("docker", "exec", session.container, "psql", "-XAt", "-U", "postgres", "-c",
                           "select current_setting('fsync'), current_setting('synchronous_commit')")
        statements = {}
        controls = [r for index in range(6) for r in pair(session, port, output, index, None)]
        trace(output)
        runs = [r for index in range(6) for r in pair(session, port, output, index, statements)]
        paths = ("persistence.py", "child_latency.py", "PageLatency.cs", "RebuildCosts.cs", "benchmark/Program.cs",
                 "benchmark/Sustained.cs", "compare.py", "typescript_compare.py", "children-comparison.json", "qualified.json")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            fsyncAndSyncCommit=settings, inputs={p: sha(HERE / p) for p in paths},
                            statements=list(statements), runs=runs, controls=controls))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
