"""Measure disjoint managed allocation intervals across page boundaries on disposable Linux builds."""
import argparse
import json
from pathlib import Path
import shutil

from linux_phases import adapter_project, cohesive, conventional
from retirement_allocations import (ARMS, BUILDS, CYCLES, HERE, REVISION, capture, command, containers,
                                    enable_typed_pages, pilot, read_json, run, sha, substitute, verification_run)


def clock(path):
    """Use the existing phase boundaries with a precise process-wide byte counter across awaits."""
    source = path.read_text()
    start = source.index("    static long Now()")
    end = source.index("    ///", start)
    path.write_text(source[:start] + "    static long Now() => GC.GetTotalAllocatedBytes(true);\n\n" + source[end:])
    substitute(path, ("cpuMs = t.Value.Cpu / 1e6, ms = t.Value.Wall * 1000d / Stopwatch.Frequency", "bytes = t.Value.Cpu"))


def mark(path, *boundaries):
    """Start the next interval immediately before a unique statement in the staged source."""
    substitute(path, *((anchor, f'LinuxPhases.Enter("{phase}"); {anchor}') for phase, anchor in boundaries))


def sdk_phases(root):
    """Separate page preparation, validation, grouping and DTO creation outside concurrent provider calls."""
    cohesive(root)
    relations = root / "src/Cohesive.Relations"
    clock(relations / "LinuxPhases.cs")
    mark(relations / "Authoring/RootedPage.cs",
         ("binding", "var sources = new RelationQueryInMemorySources(Plan,"),
         ("requests", "var groups = pending.Where"),
         ("binding", "admissions[i][j](sources);"),
         ("attach", "Attach(items[j].Edge"))
    mark(relations / "Execution/RelationQueryInMemorySources.cs",
         ("snapshots", "var admit = prepareScalarReaders ?"),
         ("identitySet", "var keys = children is null ?"),
         ("snapshots", "foreach (var row in rows)\n        {\n            if ((children?.Count"),
         ("placement", "explicitPlacement |= shape is not null;"),
         ("binding", "sources.Add(input.Id, new(snapshot.Finish(), children));"))
    mark(relations / "Authoring/IndependentCollections.cs",
         ("grouping", "var byOwner = children.Select(c =>"),
         ("projection", "if (typed is not null)"))
    mark(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
         ("source", "await using (var page = direct is null"),
         ("source", "var roots = new List<TRoot>();"),
         ("control", "await Persist(generation, ids, mode, present"),
         ("pack", "await using var batch = new NpgsqlBatch(sql);"))


def stage(output, builds, sdk):
    """Keep application bindings and switches fixed, rebuilding the SDK only in the output directory."""
    adapter = adapter_project(output, sdk, REVISION)
    root = output / REVISION
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, REVISION, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    sdk_phases(root)
    for arm in ARMS:
        variant = "Conventional" if arm == "conventional" else "Cohesive"
        folder = output / arm
        parent = builds / ("build-" + arm)
        shutil.copytree(parent / variant.lower(), folder, ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
        if arm == "conventional":
            conventional(folder)
            clock(folder / "scorer/LinuxPhases.cs")
            mark(folder / "references/Conventional.cs", ("source", "var ids = await Keys(query"),
                 ("source", "const string roots ="))
        else:
            substitute(folder / "LoadSearch.csproj", (str(parent / adapter.relative_to(output)), str(adapter)))
        substitute(folder / "scorer/Program.cs",
                   ("builds = 5, cycles = 12", f"builds = {BUILDS}, cycles = {CYCLES}"),
                   ("await operation();", "LinuxPhases.Start(); await operation(); var phases = LinuxPhases.Finish();"),
                   ("ms = timer.Elapsed.TotalMilliseconds, allocated, userMs, kernelMs, costs", "phases"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        if arm == "compiled":
            enable_typed_pages(folder, True)


def size_requests(output):
    """Change only initial capacity in the temporary SDK, rebuilding the instrumented host in place."""
    page = output / REVISION / "src/Cohesive.Relations/Authoring/RootedPage.cs"
    substitute(page, ("new Dictionary<string, PageOwners>();",
                      "new Dictionary<string, PageOwners>(inputs[edge.From].Rows.Length);"))
    folder = output / "compiled"
    run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Cohesive", cwd=folder)
    enable_typed_pages(folder, True)


def measure(output, builds, sdk):
    """Repeat the EventPipe schedule without tracing and retain exact interval totals for each operation."""
    previous = read_json(HERE / "retirement-allocations.json")
    baseline = previous["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "pagebytes", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        stage(output, builds, sdk)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != previous["postgresImageId"]:
                raise ValueError("Changed database image")
            # Keep the two controls on fresh databases with the same skew prefix.
            schedule = list(baseline["runs"])
            schedule.extend(r for r in baseline["runs"] if r["arm"] == "compiled")
            for index, prior in enumerate(schedule):
                if index == len(baseline["runs"]):
                    session.condition = "build"
                    size_requests(output)
                shape, arm = prior["shape"], prior["arm"]
                label = arm if index < len(baseline["runs"]) else "sized"
                session.condition = shape + label
                cmd = command(client, session, arm + "/bin/Release/net10.0", session.condition)
                lines = capture(*cmd, input="run\n" * (BUILDS + CYCLES), timeout=480).splitlines()
                if lines.pop(0) != "ready":
                    raise ValueError("Missing verifier barrier")
                samples = [s for line in lines for s in json.loads(line)]
                for sample, expected in zip(samples, prior["samples"], strict=True):
                    if (sample["mode"], sample["roots"]) != (expected["mode"], expected["roots"]):
                        raise ValueError("Changed workload")
                runs.append(dict(arm=label, shape=shape, samples=samples))
                print(session.condition, len(samples), flush=True)
        paths = ("page_bytes.py", "LinuxPhases.cs", "linux_phases.py", "retirement-allocations.json")
        session.report(dict(revision=REVISION, linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.sdk.resolve())
