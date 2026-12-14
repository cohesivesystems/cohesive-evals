"""Sample allocations during verified twelve-input rebuilds in disposable Release builds."""
import argparse
import json
import os
from pathlib import Path

from compare import compile_sdk, group_dependencies, storage_counts
from qualify import BASE, HERE, build, pilot
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


REBUILDS = 10


def instrument(folder, count):
    """Mark only measured rebuilds, preserving the original warmup and all result checks."""
    path = folder / "scorer/Program.cs"
    source = path.read_text()
    for old, new in [
        ("new[] { true, false }", f"Enumerable.Repeat(false, {count}).Prepend(true)"),
        ("var mode in modes", 'var mode in warm ? modes : new[] { "rebuild" }'),
        ("var start = GC.", "if (!warm) Window.Log.Begin();\n    var start = GC."),
        (" - start;", " - start;\n    if (!warm) Window.Log.End();"),
    ]:
        if source.count(old) != 1:
            raise ValueError(f"Unexpected benchmark boundary {old}")
        source = source.replace(old, new)
    path.write_text(source + """
[System.Diagnostics.Tracing.EventSource(Name = "LoadSearch-Allocation")]
sealed class Window : System.Diagnostics.Tracing.EventSource
{
    public static readonly Window Log = new();
    [System.Diagnostics.Tracing.Event(1)] public void Begin() => WriteEvent(1);
    [System.Diagnostics.Tracing.Event(2)] public void End() => WriteEvent(2);
}
""")


def profile(output, sdk, experiment):
    """Read the qualified pair and storage choice from its checked-in comparison."""
    comparison = f"{experiment}-comparison.json"
    pair = read_json(HERE / comparison)["conditions"]
    grouped_arms = []
    if "groupedSource" in pair:
        grouped_arms = ["parent", "candidate"] if pair.get("groupedBaseline") else ["candidate"]
    inputs = ("allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj",
              "compare.py", "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json", comparison)
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    capture("dotnet", "build", HERE / "allocations", "-c", "Release", "-p:NuGetAudit=false")
    analyzer = HERE / "allocations/bin/Release/net10.0/Allocations.dll"
    with verification_run(output, "alloc", pilot.VerdictError,
                          server_args=("-c", "shared_preload_libraries=pg_stat_statements")) as session, \
            pilot.mongo(session) as (port, image):
        for arm in ("Conventional", "Cohesive"):
            folder = output / arm
            build(folder, arm, benchmark=True)
            instrument(folder, REBUILDS)
            if arm == "Conventional":
                capture("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Conventional", cwd=folder)
        revisions = pair["revisions"]
        # Each compiled arm gets an independent copy. Switch the template before
        # the first grouped arm and retain that binding for the rest of the pair.
        for arm in ("parent", "candidate"):
            commit = revisions[arm]
            source = output / (arm + "-sdk")
            source.mkdir()
            archive = output / "sdk.tar"
            run("git", "archive", "-o", archive, commit, "Directory.Build.props", "src", cwd=sdk)
            run("tar", "-xf", archive, cwd=source)
            if grouped_arms and arm == grouped_arms[0]:
                if group_dependencies(output / "Cohesive") != pair["groupedSource"]:
                    raise ValueError("Grouped arm differs from the qualified binding")
            compile_sdk(output / arm, output / "Cohesive",
                        source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj")
        runs = []
        order = ("Conventional", "parent", "candidate")
        for index, arm in enumerate((*order, *reversed(order))):
            database = f"{arm.lower()}{index}"
            session.condition = database
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
            trace = output / f"{database}.nettrace"
            env = dict(os.environ, DOTNET_EnableEventPipe="1", DOTNET_EventPipeOutputPath=str(trace),
                       DOTNET_EventPipeConfig="Microsoft-Windows-DotNETRuntime:1:5,LoadSearch-Allocation:FFFFFFFFFFFFFFFF:4")
            result = capture("dotnet", "bin/Release/net10.0/LoadSearch.dll", session.port, port, database,
                             cwd=output / arm, env=env)
            samples = json.loads(result)
            if len(samples) != REBUILDS or any(s["mode"] != "rebuild" or s["roots"] != 512 for s in samples):
                raise pilot.VerdictError(database, "Incomplete rebuild schedule")
            layout = None
            if arm != "Conventional":
                layout = storage_counts(session, database, grouped=arm in grouped_arms)
            profile = json.loads(capture("dotnet", analyzer, trace))
            if len(profile["windows"]) != REBUILDS:
                raise ValueError("Missing allocation markers")
            runs.append(dict(arm=arm, storage=layout, allocated=[s["allocated"] for s in samples], **profile))
            print(database, flush=True)
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"), revisions=revisions,
                            inputs={name: sha(HERE / name) for name in inputs}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--projection", dest="experiment", action="store_const", const="projection")
    choice.add_argument("--inputs", dest="experiment", action="store_const", const="inputs")
    choice.add_argument("--combined", dest="experiment", action="store_const", const="combined")
    choice.add_argument("--owners", dest="experiment", action="store_const", const="owners")
    parser.set_defaults(experiment="grouped")
    args = parser.parse_args()
    profile(args.output.resolve(), args.sdk.resolve(), args.experiment)
