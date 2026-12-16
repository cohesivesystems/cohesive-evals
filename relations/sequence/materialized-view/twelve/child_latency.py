"""Interleave verified Load Search cycles in two persistent processes and partition elapsed time."""
import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import select
import shutil
import subprocess

from compare import BASE, HERE, build, compile_sdk, group_dependencies, pilot, storage_counts
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

CYCLES = 6


def stage(output, sdk, baseline, control):
    """Gate verified cycles on stdin and optionally instrument both archived SDKs."""
    template = output / "template"
    build(template, "Cohesive", benchmark=True)
    if group_dependencies(template) != baseline["groupedSource"]:
        raise ValueError("Unexpected grouped binding")
    program = template / "scorer/Program.cs"
    substitute(program,
               ("new[] { true, false }", f"Enumerable.Repeat(false, {CYCLES}).Prepend(true)"),
               ("    Facility before =", """    if (mode == "rebuild")
    {
        Console.WriteLine("ready");
        if (Console.ReadLine() != "run") throw new InvalidOperationException("Missing cycle permission");
    }
    Facility before ="""))
    if not control:
        substitute(program,
               ("    var timer = Stopwatch.StartNew();", "    PageLatency.Begin(); var timer = Stopwatch.StartNew();"),
               ("    timer.Stop();", "    timer.Stop(); var timing = PageLatency.Snapshot();"),
               ("allocated, selects, rows, finds, returned", "allocated, selects, rows, finds, returned, timing, sourceMs, dependencyMs"),
               ("    await reader.CloseAsync();", """    double sourceMs = reader.GetDouble(3), dependencyMs = reader.GetDouble(7);
    await reader.CloseAsync();"""))
    for arm, revision in baseline["revisions"].items():
        archive = output / f"{arm}.tar"
        run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
        source = output / (arm + "-sdk")
        source.mkdir()
        run("tar", "-xf", archive, "-C", source)
        adapter = source / "src/adapters/Cohesive.Adapters.Postgres"
        if not control:
            instrument(source, adapter)
        compile_sdk(output / arm, template, adapter / "Cohesive.Adapters.Postgres.csproj")


def instrument(source, adapter):
    """Bracket sequential SDK phases only in disposable profiling builds."""
    relations = source / "src/Cohesive.Relations"
    shutil.copy(HERE / "PageLatency.cs", relations)

    def before(anchor, phase):
        """Mark the end of the preceding phase, requiring one unique insertion point."""
        return anchor, f'PageLatency.End("{phase}"); ' + anchor

    substitute(relations / "Authoring/RootedPage.cs",
               before("var admissions = await", "binding"),
               before("for (var i = 0; i < batch.Length; i++)", "providers"),
               before("if (!NeedsEvaluationTelemetry", "binding"),
               before("var documents = new TResult[projected.Length];", "projection"),
               before("return new(documents, dependencies, identities);", "dto"))
    substitute(adapter / "PostgresRootedView.cs",
               before("var page = await relation.ReadPageAsync", "control"),
               before("await batch.ExecuteNonQueryAsync(ct);", "pack"),
               ("await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct);",
                'await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct); PageLatency.End("persist");'))


def response(process, name):
    """Wait for one complete-cycle acknowledgment or the final result, with a bounded deadline."""
    if not select.select([process.stdout], [], [], 120)[0]:
        raise TimeoutError(name)
    line = process.stdout.readline().strip()
    if not line:
        raise RuntimeError(f"{name} exited before verification, see its log")
    return line


@contextmanager
def worker(session, port, folder, name, tiered):
    """Park each SDK process on its own databases and reap the child on any failure."""
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
    with (folder.parent / f"{name}.log").open("w") as log:
        process = subprocess.Popen(["dotnet", "bin/Release/net10.0/LoadSearch.dll", session.port, port, name],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True,
                                   cwd=folder, env=dict(os.environ, DOTNET_TieredCompilation=str(int(tiered))))
        try:
            if response(process, name) != "ready":
                raise ValueError("Missing initial barrier")
            yield process
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdin.close()
            process.stdout.close()


def measure(output, sdk, control):
    """Alternate cycle order within each pair and reverse first position across fresh pairs."""
    baseline = read_json(HERE / "children-comparison.json")["conditions"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "latency", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        stage(output, sdk, baseline, control)
        runs = []
        for index in range(6):
            arms = ("parent", "candidate") if index % 2 == 0 else ("candidate", "parent")
            settings = (True, False) if index % 2 == 0 else (False, True)
            for tiered in (True,) if control else settings:
                with ExitStack() as stack:
                    workers = {}
                    for arm in arms:
                        name = f"{arm}{index}_{int(tiered)}"
                        session.condition = name
                        workers[name] = (arm, stack.enter_context(worker(session, port, output / arm, name, tiered)))
                    # The warmup and first timed cycle use the same order. The other
                    # process stays parked through the entire operation and verifier.
                    for cycle in range(CYCLES + 1):
                        for name in (workers if cycle == 0 or cycle % 2 else reversed(workers)):
                            session.condition = name
                            arm, process = workers[name]
                            print("run", file=process.stdin, flush=True)
                            line = response(process, name)
                            if cycle < CYCLES:
                                if line != "ready":
                                    raise ValueError("Lost cycle barrier")
                                continue
                            samples = json.loads(line)
                            if process.wait(timeout=30) or len(samples) != CYCLES * 3:
                                raise ValueError("Incomplete timing run")
                            layout = storage_counts(session, name, grouped=True)
                            runs.append(dict(round=index, arm=arm, tiered=tiered, storage=layout, samples=samples))
                            print(name, flush=True)
        paths = ("child_latency.py", "PageLatency.cs", "benchmark/Program.cs", "benchmark/Sustained.cs",
                 "compare.py", "typescript_compare.py", "children-comparison.json", "qualified.json")
        session.report(dict(control=control, revisions=baseline["revisions"], mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--control", action="store_true", help="Run untouched SDKs with normal tiering")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.control)
