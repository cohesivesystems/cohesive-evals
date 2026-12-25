"""Collect client stack samples during two verified replacements per 100K distribution."""
import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

from allocations import MARKERS
from child_latency import response, worker
from current_pair import BASE, HERE, enable_typed_pages, pilot, prepare
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def stage(folder):
    """Bracket only the operation, leaving the SDK, warmup and verifier intact."""
    program = folder / "scorer/Program.cs"
    substitute(program,
               ("builds = 5, cycles = 12", "builds = 3, cycles = 0"),
               ("async Task Measure(", "using var client = Process.GetCurrentProcess();\nasync Task Measure("),
               ("var timer = Stopwatch.StartNew();", """client.Refresh();
    var user = client.UserProcessorTime;
    var kernel = client.PrivilegedProcessorTime;
    Window.Log.Begin();
    var timer = Stopwatch.StartNew();"""),
               ("timer.Stop();", """timer.Stop();
    Window.Log.End();
    client.Refresh();
    var userMs = (client.UserProcessorTime - user).TotalMilliseconds;
    var kernelMs = (client.PrivilegedProcessorTime - kernel).TotalMilliseconds;"""),
               ("allocated, costs });", "allocated, userMs, kernelMs });"))
    program.write_text(program.read_text() + MARKERS)
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    enable_typed_pages(folder, True)


def record(session, port, folder, shape):
    """Trace one fresh worker until rundown, retaining only verified rebuilds."""
    trace = folder.parent / (shape + ".nettrace")
    env = dict(DOTNET_EnableEventPipe="1", DOTNET_EventPipeOutputPath=str(trace),
               DOTNET_EventPipeConfig="Microsoft-DotNETCore-SampleProfiler:0:5,LoadSearch-Allocation:FFFFFFFFFFFFFFFF:4")
    samples = []
    with patch.dict(os.environ, env), worker(session, port, folder, shape + "stacks", True) as process:
        for step in range(3):
            print("run", file=process.stdin, flush=True)
            sample, = json.loads(response(process, shape))
            if sample["mode"] != "rebuild" or sample["roots"] != 100000:
                raise ValueError("Unexpected operation")
            samples.append(sample)
            print(shape, step, sample, flush=True)
        if process.wait(timeout=60):
            raise ValueError("Scorer exited unsuccessfully")
    return samples


def profile(output, sdk):
    """Require the same SDK, fixtures and negative controls as the page CPU profile."""
    source = read_json(HERE / "page-positions.json")
    pair = source["conditions"]
    qualified = read_json(HERE / "qualified.json")
    if not source["passed"] or not qualified["passed"]:
        raise ValueError("Missing qualification")
    for base, inputs in ((BASE, qualified["conditions"]["inputs"]), (HERE, pair["inputs"])):
        for path, digest in inputs.items():
            if sha(base / path) != digest:
                raise ValueError(f"Requalify changed input {path}")
    revision = pair["revisions"]["candidate"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "clientstacks", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        baseline = read_json(HERE / "current-overlap.json")["conditions"]
        cases = prepare(session, port, output, sdk, {"candidate": revision}, baseline, "both", True)
        session.condition = "build"
        folder = output / "candidate"
        stage(folder)
        runs = []
        for shape in ("flat", "skew"):
            session.condition = shape
            samples = record(session, port, folder, shape)
            runs.append(dict(shape=shape, samples=samples))
        paths = ("client_stacks.py", "page-positions.json", "reference_scale.py", "child_latency.py",
                 "allocations.py", "allocations/Allocations.csproj")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    profile(args.output.resolve(), args.sdk.resolve())
