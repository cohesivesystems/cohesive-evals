"""Meter high-fanout input preparation, projection and JSON on disposable Linux clients."""
import argparse
from pathlib import Path
import shutil

from fanout_pages import stage
from indexed_sources import adapter_project
from linux_phases import conventional
from skew_tail import (ARMS, HERE, capture, containers, pair, pilot, read_json, run, sha,
                       substitute, verification_run)

CYCLES = 40


def allocations(path):
    """Add approximate process allocation deltas to the sequential CPU and wall clock."""
    substitute(path, ("static long cpu, wall;", "static long cpu, wall, bytes;"),
               ("long Wall, int Calls", "long Wall, long Bytes, int Calls"),
               ("phase = \"control\";", 'phase = "control"; bytes = GC.GetTotalAllocatedBytes(false);'),
               ("var end = Stopwatch.GetTimestamp();", """var end = Stopwatch.GetTimestamp();
        var allocated = GC.GetTotalAllocatedBytes(false);"""),
               ("old.Calls + 1);", "old.Bytes + allocated - bytes, old.Calls + 1); bytes = allocated;"),
               ("calls = t.Value.Calls", "calls = t.Value.Calls, bytes = t.Value.Bytes"))


def sdk_meters(root):
    """Bracket provider batches only at joins and isolate the actual document JSON expression."""
    relations = root / "src/Cohesive.Relations"
    shutil.copy(HERE / "LinuxPhases.cs", relations)
    allocations(relations / "LinuxPhases.cs")
    substitute(relations / "Authoring/RootedPage.cs",
               ("var types = readers.Keys", 'LinuxPhases.Enter("requests"); var types = readers.Keys'),
               ("var admissions = await", 'LinuxPhases.Enter("source"); var admissions = await'),
               ("admissions[i][j](sources);", '''LinuxPhases.Enter("admit");
                    admissions[i][j](sources);
                    LinuxPhases.Enter("attach");'''),
               ("pending.Remove(items[j].Edge);", 'pending.Remove(items[j].Edge); LinuxPhases.Enter("requests");'),
               ("var prepared = sources.PrepareEvaluation(Definition);", '''LinuxPhases.Enter("validate");
        var prepared = sources.PrepareEvaluation(Definition);
        LinuxPhases.Enter("projection");'''),
               ("var evaluator = prepared.Bind();", 'LinuxPhases.Enter("fallback"); var evaluator = prepared.Bind();'))
    serializer = "JsonSerializer.Serialize(present.Select(root => new { root, body = bodies.GetValueOrDefault(root) }))"
    substitute(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
               ("var roots = new List<TRoot>(ids.Length);", 'LinuxPhases.Enter("source"); var roots = new List<TRoot>(ids.Length);'),
               ("var page = await relation.ReadPageAsync", 'LinuxPhases.Enter("roots"); var page = await relation.ReadPageAsync'),
               ("var present = page.RootIds", 'LinuxPhases.Enter("identities"); var present = page.RootIds'),
               ("await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct);", '''LinuxPhases.Enter("setup");
        await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct);
        LinuxPhases.Enter("control");'''),
               (serializer, "json"),
               ("var conflict = mode == WriteMode.FreshScan", f'''LinuxPhases.Enter("json");
        var json = {serializer};
        LinuxPhases.Enter("setup");
        var conflict = mode == WriteMode.FreshScan'''),
               ("await batch.ExecuteNonQueryAsync(ct);", 'LinuxPhases.Enter("write"); await batch.ExecuteNonQueryAsync(ct);'))


def instrument(output, builds, clients, sdk, baseline):
    """Recreate the verified page trial, then replace only the metered assemblies."""
    source = read_json(HERE / "full-refresh.json")["conditions"]
    staged = stage(output, builds, clients, source)
    revision = baseline["revision"]
    adapter_project(output, sdk, revision)
    root = output / revision
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    sdk_meters(root)
    hosts = {}
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        for name in ("Program.cs", variant + ".cs"):
            if staged[arm][name] != baseline["hosts"][arm][name]:
                raise ValueError(f"Changed fanout input {name}")
        if arm == "compiled":
            original = read_json(HERE / "retirement.json")["conditions"]["revision"]
            substitute(folder / "LoadSearch.csproj", (str(builds / folder.name / original), str(root)))
        else:
            conventional(folder)
            allocations(folder / "scorer/LinuxPhases.cs")
            substitute(folder / "references/Conventional.cs",
                       ("const string roots =", 'LinuxPhases.Enter("source"); const string roots ='),
                       ('LinuxPhases.Enter("pack");', 'LinuxPhases.Enter("json");'),
                       ("scope, json).ExecuteNonQueryAsync();",
                        'scope, json).ExecuteNonQueryAsync(); LinuxPhases.Enter("control");'))
        substitute(folder / "scorer/Program.cs",
                   ("int cycles = 100;", f"int cycles = {CYCLES};"),
                   ("int width = views.Length;", "int width = 2;"),
                   ("pageIndex = (cycle / width + cycle % width) % width;", "pageIndex = cycle % width;"),
                   ("        view = views[pageIndex];", "        pageIndex += views.Length - width; view = views[pageIndex];"),
                   ("var timer = Stopwatch.StartNew();", "LinuxPhases.Start(); var timer = Stopwatch.StartNew();"),
                   ("timer.Stop();", "timer.Stop(); var phases = LinuxPhases.Finish();"),
                   ("items, costs });", "items, phases, costs });"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        hosts[arm] = {}
        for name in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
            target = output / arm / name
            if target.exists():
                shutil.copy(folder / "bin/Release/net10.0" / name, target)
                hosts[arm][name] = sha(target)
    return hosts


def measure(output, builds, clients, sdk):
    """Run mirrored 400/800 cycles under the previous host gate and document checks."""
    prior = read_json(HERE / "fanout-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "fanprofile", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = instrument(output, builds, clients, sdk, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(2):
                runs.extend(pair(session, client, batch, statements, CYCLES))
        paths = ("fanout_profile.py", "fanout_pages.py", "fanout-pages.json", "linux_phases.py",
                 "LinuxPhases.cs", "indexed_sources.py", "retirement.json", *baseline["inputs"])
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=runs,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
