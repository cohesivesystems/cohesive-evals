"""Attribute allocations under AddDocuments separately from the rest of verified SDK operations."""
import argparse
from pathlib import Path
import shutil

from retirement_allocations import BUILDS, MARKERS, HERE, containers, pilot, read_json, record, run, sha, substitute, verification_run


def analyzer(output):
    """Reuse the EventPipe reader, labeling ticks by their synchronous packing ancestor."""
    folder = output / "allocations"
    folder.mkdir()
    for name in ("Program.cs", "Allocations.csproj"):
        shutil.copy(HERE / "allocations" / name, folder)
    substitute(folder / "Program.cs",
               ("var (group, site) = Site(item.CallStack());", """var stack = item.CallStack();
    var (group, site) = Site(stack);
    for (var frame = stack; frame != null; frame = frame.Caller)
    {
        var name = frame.CodeAddress.Method?.FullMethodName;
        if (name != null && name.Contains("PostgresRootedView") && name.Contains("AddDocuments"))
        {
            group = "Document batch";
            break;
        }
    }"""))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", cwd=folder)
    return folder / "bin/Release/net10.0/Allocations.dll"


def prepare(output, profile, baseline):
    """Mark operation boundaries in a fresh executable using the exact profiled SDK assemblies."""
    source = profile / "build-compiled"
    folder = output / "compiled"
    shutil.copytree(source, folder, ignore=shutil.ignore_patterns("bin", "obj"))
    program = folder / "scorer/Program.cs"
    substitute(program, ("int builds = 5;", f"int builds = {BUILDS};"),
               ("var timer = Stopwatch.StartNew();", "Window.Log.Begin(); var timer = Stopwatch.StartNew();"),
               ("timer.Stop();", "timer.Stop(); Window.Log.End();"),
               ("ms = timer.Elapsed.TotalMilliseconds, allocated, userMs, kernelMs, jitMs, pauseMs, items, phases, packing = DocumentProbe.Result(), costs",
                "allocated, packing = DocumentProbe.Result()"))
    program.write_text(program.read_text() + MARKERS)
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    target = folder / "bin/Release/net10.0"
    for name, digest in baseline["hosts"]["compiled"].items():
        if name == "LoadSearch.dll":
            continue
        path = profile / "compiled" / name
        if sha(path) != digest:
            raise ValueError(f"Unexpected profiled host file {path}")
        shutil.copy(path, target)
    shutil.copytree(target, output / "cohesive/bin/Release/net10.0")
    return sha(target / "LoadSearch.dll")


def measure(output, profile):
    """Sample the same skewed operations under both transports, excluding warmup from attribution."""
    prior = read_json(profile / "report.json")
    baseline = prior["conditions"]
    if not prior["passed"] or baseline["reverse"] or baseline["inputs"]["DocumentProbe.cs"] != sha(HERE / "DocumentProbe.cs"):
        raise ValueError("Expected the verified first document allocation run")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "documenttrace", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        reader = analyzer(output)
        host = prepare(output, profile, baseline)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database images")
            runs = [record(session, client, arm, "skew", reader) for arm in ("cohesive", "compiled")]
        paths = ("document_trace.py", "retirement_allocations.py", "allocations.py", "allocations/Program.cs",
                 "allocations/Allocations.csproj", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], hosts=baseline["hosts"]["compiled"], host=host,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, runs=runs,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("profile", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.profile.resolve())
