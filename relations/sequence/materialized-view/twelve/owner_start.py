"""Compare cold direct-owner changes with code preparation and transactional rehearsal."""
import argparse
from pathlib import Path
import shutil

from client_costs import stage
from indexed_sources import adapter_project
from linux_spin import containers
from retirement import HERE, capture, pilot, read_json, run, sha, substitute, verification_run
from single_moves import CYCLES, qualify_trial, schedule

SDK = "26dfd3a9428aa6527d4d5190eafac8324985948e"


def prepare(output, builds, clients, sdk, baseline):
    """Build the published adapter and a shared timing host with selectable startup work."""
    stage(output, builds, clients, baseline["hosts"])
    project = adapter_project(output, sdk, SDK)
    root = output / SDK
    archive = output / "targets.tar"
    run("git", "archive", "-o", archive, SDK, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    folder = output / "build-compiled"
    old = read_json(HERE / "retirement.json")["conditions"]["revision"]
    substitute(folder / "LoadSearch.csproj", (str(builds / folder.name / old), str(root)))
    substitute(folder / "references/Cohesive.cs",
               ("static RootedRelation<Document> Build()", """public async Task Rehearse(NpgsqlConnection sql, Stop stop)
    {
        await using var tx = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        if (await view.ApplyInTransactionAsync(tx, stop, stop) != 1)
            throw new InvalidDataException("Missing rehearsal owner");
        await tx.RollbackAsync();
    }

    static RootedRelation<Document> Build()"""))
    program = folder / "scorer/Program.cs"
    substitute(program,
               ('int builds = args[2].StartsWith("skew") ? 1 : 5;', "const int builds = 1;"),
               ("int cycles = builds == 1 ? 0 : 52;", f"const int cycles = {CYCLES};"),
               ('await Rename("vacated", small);\n        await Rename("joined", middle);', ""),
               ('await Rename("restored", small);\n        await Rename("middle", middle);\n        await Rename("busy", busy);', ""),
               ("async Task Measure(", "object? startup = null;\nasync Task Measure("),
               ("items, costs });", "items, startup, costs });\n    startup = null;"),
               ("await Move(i, middle);", """if (step == builds && !args[2].EndsWith("trial"))
        {
            await Exec("truncate writes");
            var jit = System.Runtime.JitInfo.GetCompilationTime();
            var watch = Stopwatch.StartNew();
            if (args[2].EndsWith("prepare"))
                Startup.Prepare();
            else
                await view.Rehearse(sql, new Stop(ids[i]+"a", ids[i], 1, origins[i]));
            watch.Stop();
            startup = new { ms = watch.Elapsed.TotalMilliseconds,
                jitMs = (System.Runtime.JitInfo.GetCompilationTime() - jit).TotalMilliseconds };
            if ((long)(await new NpgsqlCommand("select count(*) from writes", sql).ExecuteScalarAsync())! != 0)
                throw new InvalidDataException("Rehearsal leaked writes");
        }
        await Move(i, middle);"""))
    with program.open("a") as file:
        file.write((HERE / "Startup.cs").read_text())
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    arms = ("trial", "prepare", "rehearse")
    for arm in arms:
        shutil.copytree(output / "compiled", output / arm)
        for file in ("LoadSearch.dll", "Cohesive.Adapters.Postgres.dll"):
            shutil.copy(folder / "bin/Release/net10.0" / file, output / arm)
    return {p.name: sha(p) for p in sorted((output / "trial").iterdir())}


def measure(output, builds, clients, sdk):
    """Qualify the SDK and rotate identical clients across each shape and mirror order."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "ownerstart", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        host = prepare(output, builds, clients, sdk, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            cases = qualify_trial(session, client, clients, baseline)
            for shape in ("flat", "skew"):
                for reverse in (False, True):
                    runs.extend(schedule(session, client, ("trial", "prepare", "rehearse"), shape, reverse, statements))
        paths = ("owner_start.py", "Startup.cs", "single_moves.py", "client_costs.py", "linux_spin.py",
                 "optimized-pages.json", "current-overlap.json", "retirement-allocations.json", "retirement.json")
        session.report(dict(revision=SDK, host=host, cases=cases, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
