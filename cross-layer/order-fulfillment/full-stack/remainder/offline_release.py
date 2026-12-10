"""Exercise the actual inherited domain against every bounded release edge and reproducible fuzz sequences."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import random
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "driver"))
from grade_release import compiled_host, command
from release_oracle import Order, explore, step


def workload():
    """Generate paths and independent expected states with deterministic fuzz and complete bounded edge coverage."""
    edges = list(explore())
    actions = [(op, q) for _, state, op, q, _, _ in edges if state == Order()]
    paths = [(*prefix, (op, qty)) for prefix, _, op, qty, _, _ in edges]
    for seed in range(64):
        paths.append(random.Random(seed).choices(actions, k=32))
    expected = []
    for path in paths:
        state = Order()
        trace = []
        for op, q in path:
            status, state = step(state, op, q)
            trace.append(dict(accepted=status == 200, **asdict(state)))
        expected.append(trace)
    return [[op if q is None else f"{op}:{q}" for op, q in path] for path in paths], expected


def execute_paths(work, arm, paths):
    """Run a batch of command sequences on the actual condition domain; compilation and execution errors propagate."""
    with compiled_host(work) as (host, build):
        if build.returncode:
            raise RuntimeError(build.stdout + build.stderr)
        command(host, "mkdir", "Suite")
        source = HERE / "offline" / ("conventional.cs" if arm == "conventional" else "cohesive.cs")
        command(host, "sh", "-ec", 'printf "%s" "$1" >Suite/Program.cs', "sh", source.read_text())
        package = ""
        if arm != "conventional":
            lock = work / "src/Fulfillment.Application/packages.lock.json"
            packages = json.loads(lock.read_text())["dependencies"]["net10.0"]
            version = packages["Cohesive.Transitions"]["resolved"]
            package = f'<PackageReference Include="Cohesive.Transitions.Assurance" Version="[{version}]"/>'
        project = ('<Project Sdk="Microsoft.NET.Sdk.Web"><PropertyGroup><OutputType>Exe</OutputType></PropertyGroup>'
                   '<ItemGroup><ProjectReference Include="../src/Fulfillment.Application/Fulfillment.Application.csproj"/>'
                   + package + '</ItemGroup></Project>')
        command(host, "sh", "-ec", 'printf "%s" "$1" >Suite/Suite.csproj', "sh", project)
        built = command(host, "dotnet", "build", "Suite", "-m:1", check=False)
        if built.returncode:
            raise RuntimeError(built.stdout + built.stderr)
        run = subprocess.run(["docker", "exec", "-i", "-w", "/tmp/work", host, "dotnet",
                              "Suite/bin/Debug/net10.0/Suite.dll"], input=json.dumps(paths), capture_output=True,
                             text=True, check=True, timeout=90)
        observed = json.loads(run.stdout)
    if len(observed) != len(paths) or any(len(row) != len(path) for row, path in zip(observed, paths, strict=True)):
        raise RuntimeError("Offline adapter returned an incomplete trace batch")
    return observed


def verify(work, arm):
    """Compare every actual command decision and state against the independent bounded oracle."""
    paths, expected = workload()
    observed = execute_paths(work, arm, paths)
    for path, wanted, actual in zip(paths, expected, observed, strict=True):
        if wanted != actual:
            raise AssertionError(dict(path=path, expected=wanted, observed=actual))
    return dict(arm=arm, states=26, edges=468, fuzzSeeds=64, actionsPerSeed=32, compared=sum(map(len, paths)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("arm")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(verify(args.work.resolve(), args.arm), indent=2) + "\n")
