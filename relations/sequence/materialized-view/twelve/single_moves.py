"""Measure first and repeated single-root moves, with a separate phase probe and direct-owner trial."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from client_costs import ARMS, stage, summarize
from indexed_sources import adapter_project
from linux_phases import cohesive, conventional
from linux_spin import command, containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

CYCLES = 128


def direct_owner(adapter):
    """Fuse a single direct inverse owner check into the root fetch, retaining missing-root behavior."""
    substitute(adapter / "PostgresSourceLookups.cs",
               ("record SourceQuery(string Single, string Multiple);", """record SourceQuery(string Single, string Multiple)
{
    internal bool DirectOwner { get; init; }
}"""),
               ('new(Page("$2"), Page("any($2)"))', '''new(Page("$2"), Page("any($2)"))
                { DirectOwner = edge.From == root && edge.Input.Direction == RelationshipTraversalDirection.Inverse }'''))
    substitute(adapter / "PostgresRootedView.cs",
               ("var query = direct is null ? ReversePageSql(keys.Length)", """if (direct is { DirectOwner: true } && keys.Length == 1)
        {
            List<string> requested = [keys[0]];
            var matched = await ReadOwners(requested, ct);
            if (matched.Count == 0) return 0;
            await ReplacePage(generation, requested, matched, mode, ct);
            return 1;
        }
        var query = direct is null ? ReversePageSql(keys.Length)"""),
               ("var roots = new List<TRoot>();", """var roots = await ReadOwners(ids, ct);
        await ReplacePage(generation, ids, roots, mode, ct);
    }

    async Task<List<TRoot>> ReadOwners(List<string> ids, CancellationToken ct)
    {
        var roots = new List<TRoot>();"""),
               ("roots.Add(read(reader));\n        }\n        await ReplacePage(generation, ids, roots, mode, ct);",
                "roots.Add(read(reader));\n        }\n        return roots;"))


def mark_phases(root, control):
    """Time state, reverse reads, root reads, related providers and commit on the sequential path."""
    cohesive(root)
    conventional(control)
    substitute(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
               ("var count = await ApplyInTransactionAsync(transaction, before, after, ct);",
                'var count = await ApplyInTransactionAsync(transaction, before, after, ct); LinuxPhases.Enter("commit");'),
               ("await using var current = new NpgsqlBatch(sql, transaction);",
                'LinuxPhases.Enter("state"); await using var current = new NpgsqlBatch(sql, transaction);'),
               ("var direct = sourceQueries.GetValueOrDefault(input);",
                'LinuxPhases.Enter("reverse"); var direct = sourceQueries.GetValueOrDefault(input);'),
               ("var roots = new List<TRoot>();", 'LinuxPhases.Enter("root"); var roots = new List<TRoot>();'),
               ("await ReplacePage(generation, ids, roots, mode, ct);\n    }",
                """LinuxPhases.Enter("binding");
        await ReplacePage(generation, ids, roots, mode, ct);
        LinuxPhases.Enter("reverse");
    }"""))
    substitute(control / "references/Conventional.cs",
               ("var scope = await Published();", 'LinuxPhases.Enter("state"); var scope = await Published(); LinuxPhases.Enter("control");'),
               ("const string roots =", 'LinuxPhases.Enter("root"); const string roots ='),
               ("var owners = loads.Select", 'LinuxPhases.Enter("source"); var owners = loads.Select'),
               ("await change.CommitAsync();", 'LinuxPhases.Enter("commit"); await change.CommitAsync();'))


def prepare(output, builds, clients, sdk, baseline, phases):
    """Reuse verified clients, changing the schedule and only the assemblies needed for each diagnostic."""
    stage(output, builds, clients, baseline["hosts"])
    revision = baseline["revision"]
    project = adapter_project(output, sdk, revision)
    root = output / revision
    archive = output / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    if phases:
        mark_phases(root, output / "build-conventional")
    else:
        direct_owner(project.parent)
        run("dotnet", "build", project, "-c", "Release", "-p:NuGetAudit=false")
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        program = folder / "scorer/Program.cs"
        substitute(program,
                   ('int builds = args[2].StartsWith("skew") ? 1 : 5;', "const int builds = 1;"),
                   ("int cycles = builds == 1 ? 0 : 52;", f"const int cycles = {CYCLES};"),
                   ('await Rename("vacated", small);\n        await Rename("joined", middle);', ""),
                   ('await Rename("restored", small);\n        await Rename("middle", middle);\n        await Rename("busy", busy);', ""))
        if phases:
            if arm == "compiled":
                old = read_json(HERE / "retirement.json")["conditions"]["revision"]
                substitute(folder / "LoadSearch.csproj", (str(builds / folder.name / old), str(root)))
            substitute(program,
                       ("var timer = Stopwatch.StartNew();", "LinuxPhases.Start(); var timer = Stopwatch.StartNew();"),
                       ("timer.Stop();", "timer.Stop(); var phases = LinuxPhases.Finish();"),
                       ("items, costs });", "items, phases, costs });"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        files = ["LoadSearch.dll"]
        if phases and arm == "compiled":
            files.extend(("Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"))
        for name in files:
            shutil.copy(folder / "bin/Release/net10.0" / name, output / arm)
    if not phases:
        shutil.copytree(output / "compiled", output / "trial")
        shutil.copy(project.parent / "bin/Release/net10.0/Cohesive.Adapters.Postgres.dll", output / "trial")
    arms = ARMS if phases else (*ARMS, "trial")
    return {arm: {p.name: sha(p) for p in sorted((output / arm).iterdir())} for arm in arms}


def qualify_trial(session, client, clients, baseline):
    """Require all frozen verdicts on the same adapter used for the single-owner experiment."""
    folder = session.output / "checks"
    folder.mkdir()
    for file, digest in baseline["hosts"]["compiledchecks"].items():
        path = clients / "compiledchecks" / file
        if sha(path) != digest:
            raise ValueError(f"Changed qualification dependency {file}")
        shutil.copy(path, folder)
    shutil.copy(session.output / "trial/Cohesive.Adapters.Postgres.dll", folder)
    cases = {}
    for mode in ("reference", "drop-type", "drop-move"):
        key = "compiled_" + mode.replace("-", "_")
        session.condition = key
        result = json.loads(capture(*command(client, session, "checks", key), mode))
        if result != baseline["cases"][key]:
            raise pilot.VerdictError(key, str(result))
        cases[key] = result
    return cases


def schedule(session, client, arms, shape, reverse, statements):
    """Alternate mirror orders and rotate each out-and-back pair through the available positions."""
    runs = {arm: [] for arm in arms}
    with ExitStack() as stack:
        processes = {}
        for arm in (arms[::-1] if reverse else arms):
            name = f"{shape}{int(reverse)}{arm}"
            session.condition = name
            processes[arm] = stack.enter_context(worker(client, session, "27017", session.output / arm, name, True))
        for step in range(CYCLES + 1):
            offset = step % len(arms)
            order = arms[offset:] + arms[:offset]
            for arm in (order[::-1] if reverse else order):
                session.condition = f"{shape}-{reverse}-{arm}-{step}"
                process = processes[arm]
                print("run", file=process.stdin, flush=True)
                samples = json.loads(response(process, session.condition))
                expected = [("move", 1)] * 2 if step else [("rebuild", 100000)]
                if [(s["mode"], s["roots"]) for s in samples] != expected:
                    raise pilot.VerdictError(session.condition, "Unexpected write set")
                for s in samples:
                    reverse_calls = sum(c["calls"] for c in s["costs"] if c["query"] == statements[34])
                    summarize(s, statements)
                    if step:
                        if reverse_calls != (2 if arm == "compiled" else 0):
                            raise ValueError("Unexpected direct owner lookup count")
                        s["reverseCalls"] = reverse_calls
                        if "phases" in s:
                            s["phases"] = {k: v["ms"] for k, v in s["phases"].items()}
                        runs[arm].append(s)
            if step % 32 == 0:
                print(shape, reverse, step, flush=True)
        for process in processes.values():
            if process.wait(timeout=30):
                raise ValueError("Document verifier failed")
    return [dict(shape=shape, reverse=reverse, arm=a, samples=runs[a]) for a in arms]


def measure(output, builds, clients, sdk, phases):
    """Run fresh Linux clients against pinned database images without thread-pool overrides."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "singlemoves", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, sdk, baseline, phases)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            cases = {} if phases else qualify_trial(session, client, clients, baseline)
            for shape in ("flat", "skew"):
                for reverse in (False, True):
                    runs.extend(schedule(session, client, tuple(hosts), shape, reverse, statements))
        paths = ("single_moves.py", "client_costs.py", "linux_phases.py", "LinuxPhases.cs", "linux_spin.py",
                 "optimized-pages.json", "current-overlap.json", "retirement-allocations.json", "retirement.json")
        session.report(dict(revision=baseline["revision"], hosts=hosts, cases=cases,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--phases", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve(), args.phases)
