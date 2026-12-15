"""Correlate single-owner phases with SQL backend waits and local timer delays."""
import argparse
from pathlib import Path
import shutil

from linux_spin import containers
from owner_start import SDK, prepare
from retirement import HERE, capture, pilot, read_json, run, sha, substitute, verification_run
from single_moves import mark_phases, schedule


def instrument(output):
    """Modify disposable sources and rebuild the timing host with per-span samples."""
    root = output / SDK
    folder = output / "build-compiled"
    mark_phases(root, output / "build-conventional")
    substitute(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
               ("await ReplacePage(generation, requested, matched, mode, ct);",
                'LinuxPhases.Enter("binding"); await ReplacePage(generation, requested, matched, mode, ct);'))
    substitute(root / "src/Cohesive.Relations/LinuxPhases.cs",
               ("public static void Start()", """public static readonly List<(long Start, long End, string Name)> Spans = new();
    public static void Start()"""),
               ("totals.Clear();", "Spans.Clear(); totals.Clear();"),
               ("var old = totals", "Spans.Add((wall, end, phase)); var old = totals"))
    shutil.copy(HERE / "MoveObserver.cs", folder / "scorer")
    substitute(folder / "scorer/Program.cs",
               ("object? startup = null;", "MoveObserver? monitor = null; object? startup = null;"),
               ("var timer = Stopwatch.StartNew();", "LinuxPhases.Start(); var timer = Stopwatch.StartNew();"),
               ("timer.Stop();", """timer.Stop();
    var phases = LinuxPhases.Finish();
    var observation = monitor?.Read();"""),
               ("items, startup, costs", "items, startup, phases, observation, commitMs = RebuildCosts.CommitMs, costs"),
               ("await Move(i, middle);", """if (step == builds)
            monitor = new MoveObserver(connection, sql.ProcessID);
        await Move(i, middle);"""),
               ("static class Startup", "monitor?.Dispose();\nstatic class Startup"))
    substitute(folder / "scorer/RebuildCosts.cs",
               ("public static async", "public static double CommitMs;\n    public static async"),
               ("var observations =", "CommitMs = 0; var observations ="),
               ("observations.Add", """{
            if (reader.GetString(0) == "COMMIT")
                CommitMs += reader.GetDouble(4);
            observations.Add"""),
               ("return observations.ToArray();", "}\n        return observations.ToArray();"))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    target = output / "trial"
    for file in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
        shutil.copy(folder / "bin/Release/net10.0" / file, target)
    return {p.name: sha(p) for p in sorted(target.iterdir())}


def measure(output, builds, clients, sdk):
    """Run a separate diagnostic on four fresh stores with normal durability."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "ownerwaits", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        prepare(output, builds, clients, sdk, baseline)
        host = instrument(output)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            for shape in ("flat", "skew"):
                for reverse in (False, True):
                    runs.extend(schedule(session, client, ("trial",), shape, reverse, statements))
        paths = ("owner_waits.py", "MoveObserver.cs", "owner_start.py", "Startup.cs", "single_moves.py",
                 "client_costs.py", "linux_spin.py", "linux_phases.py", "LinuxPhases.cs", "optimized-pages.json",
                 "current-overlap.json", "retirement-allocations.json", "retirement.json")
        session.report(dict(revision=SDK, host=host, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
