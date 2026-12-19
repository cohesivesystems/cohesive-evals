"""Partition client CPU for the same Linux workload using disposable instrumented hosts."""
import argparse
from pathlib import Path
import shutil

from client_costs import ARMS, pair, stage
from indexed_sources import adapter_project
from linux_phases import cohesive, conventional
from linux_spin import containers
from retirement import HERE, capture, pilot, read_json, run, sha, substitute, verification_run


def instrument(output, builds, sdk, revision):
    """Extend the rebuild meters to include reverse routing, root reloads and transaction boundaries."""
    adapter_project(output, sdk, revision)
    root = output / revision
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    cohesive(root)
    substitute(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
               ("var roots = new List<TRoot>();", 'LinuxPhases.Enter("source"); var roots = new List<TRoot>();'),
               ("await ReplacePage(generation, ids, roots, mode, ct);\n    }",
                """LinuxPhases.Enter("binding");
        await ReplacePage(generation, ids, roots, mode, ct);
        LinuxPhases.Enter("control");
    }"""))
    conventional(output / "build-conventional")
    substitute(output / "build-conventional/references/Conventional.cs",
               ("const string roots =", 'LinuxPhases.Enter("source"); const string roots ='),
               ("scope, json).ExecuteNonQueryAsync();",
                'scope, json).ExecuteNonQueryAsync(); LinuxPhases.Enter("control");'))
    hosts = {}
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        if arm == "compiled":
            original = read_json(HERE / "retirement.json")["conditions"]["revision"]
            substitute(folder / "LoadSearch.csproj", (str(builds / folder.name / original), str(root)))
        substitute(folder / "scorer/Program.cs",
                   ("var timer = Stopwatch.StartNew();", "LinuxPhases.Start(); var timer = Stopwatch.StartNew();"),
                   ("timer.Stop();", "timer.Stop(); var phases = LinuxPhases.Finish();"),
                   ("items, costs });", "items, phases, costs });"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        hosts[arm] = {}
        for file in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
            target = output / arm / file
            if target.exists():
                shutil.copy(folder / "bin/Release/net10.0" / file, target)
                hosts[arm][file] = sha(target)
    return hosts


def measure(output, builds, clients, sdk):
    """Repeat both orders with phase clocks, keeping the original settings and document verifier."""
    prior = read_json(HERE / "page-collections.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "clientphases", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        stage(output, builds, clients, baseline["hosts"])
        hosts = instrument(output, builds, sdk, baseline["revision"])
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Thread pool override")
            for shape in ("skew", "flat"):
                for batch in range(2):
                    runs.extend(pair(session, client, shape, batch, statements))
        paths = ("client_phases.py", "client_costs.py", "LinuxPhases.cs", "linux_phases.py",
                 "page-collections.json", "current-overlap.json", "retirement-allocations.json",
                 "retirement.json", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], hosts=hosts,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
