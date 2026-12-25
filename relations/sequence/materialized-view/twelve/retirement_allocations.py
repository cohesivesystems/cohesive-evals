"""Attribute Linux client allocations across verified replacements, moves and facility changes."""
import argparse
import json
from pathlib import Path
import shutil

from allocations import MARKERS
from linux_spin import command, containers
from retirement import HERE, REVISION, capture, enable_typed_pages, pilot, read_json, run, sha, substitute, verification_run

ARMS = ("conventional", "compiled")
BUILDS = 3
CYCLES = 12


def instrument(builds, output, arm, baseline):
    """Recompile the marked host and check every dependency and runtime setting against the timing run."""
    variant = "Conventional" if arm == "conventional" else "Cohesive"
    source = builds / ("build-" + arm) / variant.lower()
    folder = output / arm
    shutil.copytree(source, folder, ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
    program = folder / "scorer/Program.cs"
    substitute(program,
               ("builds = 5, cycles = 12", f"builds = {BUILDS}, cycles = {CYCLES}"),
               ("var timer = Stopwatch.StartNew();", "Window.Log.Begin();\n    var timer = Stopwatch.StartNew();"),
               ("timer.Stop();", "timer.Stop();\n    Window.Log.End();"),
               ("ms = timer.Elapsed.TotalMilliseconds, allocated, userMs, kernelMs, costs", "allocated"))
    program.write_text(program.read_text() + MARKERS)
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
    if arm == "compiled":
        enable_typed_pages(folder, True)
    binaries = folder / "bin/Release/net10.0"
    for name, digest in baseline["hosts"][arm].items():
        if name != "LoadSearch.dll" and sha(binaries / name) != digest:
            raise ValueError(f"Changed dependency or configuration {name}")
    return {str(p.relative_to(folder)): sha(p) for p in (program, folder / "references" / (variant + ".cs"),
                                                         binaries / "LoadSearch.dll")}


def record(session, client, arm, shape, analyzer):
    """Collect EventPipe on container-local disk, excluding fixture setup and verification from windows."""
    name = shape + arm
    session.condition = name
    cmd = command(client, session, arm + "/bin/Release/net10.0", name)
    remote = "/tmp/" + name + ".nettrace"
    cmd[2:2] = ["-e", "DOTNET_EnableEventPipe=1", "-e", "DOTNET_EventPipeOutputPath=" + remote,
                "-e", "DOTNET_EventPipeConfig=Microsoft-Windows-DotNETRuntime:1:5,LoadSearch-Allocation:FFFFFFFFFFFFFFFF:4"]
    lines = capture(*cmd, input="run\n" * (BUILDS + CYCLES), timeout=480).splitlines()
    if lines.pop(0) != "ready" or len(lines) != BUILDS + CYCLES:
        raise ValueError("Unexpected verifier schedule")
    samples = [sample for line in lines for sample in json.loads(line)]
    # The first build and first cycle warm both code paths. Keep their counters separate.
    phases = []
    for i, sample in enumerate(samples):
        phase = sample["mode"]
        if i == 0 or BUILDS <= i < BUILDS + 7:
            phase = "warmup"
        elif phase not in ("rebuild", "move", "busy"):
            phase = "facility"
        phases.append(phase)
    trace = session.output / (name + ".nettrace")
    capture("docker", "cp", client + ":" + remote, trace)
    result = json.loads(capture("dotnet", analyzer, trace, ",".join(phases), timeout=300))
    result["operations"].pop("warmup")
    for sample, phase, estimate in zip(samples, phases, result.pop("windows"), strict=True):
        sample.update(phase=phase, sampled=estimate)
    print(name, sum(s["allocated"] for s in samples), flush=True)
    return dict(shape=shape, arm=arm, samples=samples, **result)


def measure(output, builds):
    """Replay both shapes in opposite arm order on the same Linux images and archive aggregates only."""
    prior = read_json(HERE / "retirement.json")
    baseline = prior["conditions"]
    source = read_json(builds / "report.json")
    if not source["passed"] or source["conditions"]["revision"] != REVISION:
        raise ValueError("Expected successful retirement run")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "retalloc", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        run("dotnet", "build", "allocations", "-c", "Release", "-p:NuGetAudit=false", cwd=HERE)
        analyzer = HERE / "allocations/bin/Release/net10.0/Allocations.dll"
        hosts = {arm: instrument(builds, output, arm, baseline) for arm in ARMS}
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            runs = [record(session, client, arm, shape, analyzer) for shape in ("flat", "skew")
                    for arm in (ARMS if shape == "flat" else reversed(ARMS))]
        paths = ("retirement_allocations.py", "retirement.json", "allocations.py", "allocations/Program.cs",
                 "allocations/Allocations.csproj", "linux_spin.py")
        session.report(dict(revision=REVISION, linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}, hosts=hosts, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve())
