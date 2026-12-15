"""Compare skewed zero-spin replacements and isolate phase costs in disposable Linux workers."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from indexed_sources import adapter_project
from linux_spin import containers, copy_hosts, worker
from spin_comparison import HERE, SPIN, capture, pilot, read_json, response, run, sha, substitute, verification_run

ARMS = ("conventionalzero", "cohesivezero", "conventionalmeter", "cohesivemeter")


def conventional(folder):
    """Separate deferred construction from JSON only in the measured conventional copy."""
    shutil.copy(HERE / "LinuxPhases.cs", folder / "scorer")
    substitute(folder / "references/Conventional.cs",
               ('var ids = await Keys("select id from loads', 'LinuxPhases.Enter("source"); var ids = await Keys("select id from loads'),
               ("if (ids.Length == 0)\n                break;", 'if (ids.Length == 0) { LinuxPhases.Enter("control"); break; }'),
               ("var visits = stops.ToLookup", 'LinuxPhases.Enter("projection"); var visits = stops.ToLookup'),
               ("notes[l.Id].ToArray()));", '''notes[l.Id].ToArray())).ToArray();
        LinuxPhases.Enter("write");'''),
               ('await Command("""\n            insert into documents', '''LinuxPhases.Enter("pack");
        var json = JsonSerializer.Serialize(documents);
        LinuxPhases.Enter("write");
        await Command("""
            insert into documents'''),
               ("scope, JsonSerializer.Serialize(documents)", "scope, json"),
               ("await page.CommitAsync();", 'await page.CommitAsync(); LinuxPhases.Enter("control");'))


def cohesive(root):
    """Bracket acquisition, binding, projection and persistence in the archived SDK."""
    relations = root / "src/Cohesive.Relations"
    shutil.copy(HERE / "LinuxPhases.cs", relations)
    substitute(relations / "Authoring/RootedPage.cs",
               ("var admissions = await", 'LinuxPhases.Enter("source"); var admissions = await'),
               ("for (var i = 0; i < batch.Length; i++)", 'LinuxPhases.Enter("binding"); for (var i = 0; i < batch.Length; i++)'),
               ("var prepared = sources.PrepareEvaluation(Definition);",
                'LinuxPhases.Enter("projection"); var prepared = sources.PrepareEvaluation(Definition);'))
    substitute(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
               ("// Read the cursor and root", 'LinuxPhases.Enter("source"); // Read the cursor and root'),
               ("if (ids.Count == 0)\n                return count;\n            await ReplacePage(generation, ids, roots, mode, ct);\n            cursor",
                '''if (ids.Count == 0) { LinuxPhases.Enter("control"); return count; }
            LinuxPhases.Enter("binding");
            await ReplacePage(generation, ids, roots, mode, ct);
            LinuxPhases.Enter("control");
            cursor'''),
               ("var present = page.RootIds", 'LinuxPhases.Enter("pack"); var present = page.RootIds'),
               ("await batch.ExecuteNonQueryAsync(ct);", 'LinuxPhases.Enter("write"); await batch.ExecuteNonQueryAsync(ct);'))


def stage(output, builds, sdk, baseline):
    """Preserve both controls and rebuild only the measured copies with the same switches."""
    manifests = copy_hosts(builds, output, read_json(HERE / "spin-comparison.json")["conditions"])
    if manifests != baseline["manifests"]:
        raise ValueError("Use the original Linux run's portable hosts")
    revision = baseline["revision"]
    workspace = output / "build"
    workspace.mkdir()
    adapter = adapter_project(workspace, sdk, revision)
    root = workspace / revision
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    cohesive(root)
    for arm in ("conventional", "cohesive"):
        folder = workspace / arm
        shutil.copytree(builds / arm, folder, ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
        if arm == "conventional":
            conventional(folder)
        else:
            old = builds / revision / adapter.relative_to(root)
            substitute(folder / "LoadSearch.csproj", (str(old), str(adapter)))
        substitute(folder / "scorer/Program.cs",
                   ("var timer = Stopwatch.StartNew();", "LinuxPhases.Start(); var timer = Stopwatch.StartNew();"),
                   ("timer.Stop();", "timer.Stop(); var phases = LinuxPhases.Finish();"),
                   ("kernelMs, costs });", "kernelMs, costs, phases });"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + arm.capitalize(), cwd=folder)
        target = output / (arm + "meter")
        shutil.copytree(output / (arm + "zero"), target)
        for name in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
            if (target / name).exists():
                shutil.copy(folder / "bin/Release/net10.0" / name, target)
        if read_json(target / "LoadSearch.runtimeconfig.json")["runtimeOptions"]["configProperties"][SPIN] != 0:
            raise ValueError("Expected zero spin")


def retirement(session, database):
    """Explain retirement on a verified disposable store, rolling back each delete and DDL change."""
    def sql(statement):
        """Run one bounded transaction against the current run's isolated PostgreSQL instance."""
        return capture("docker", "exec", session.container, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1",
                       "-U", "postgres", "-d", database, "-c", statement)

    counts = "select (select count(*) from cohesive_root_documents), (select count(*) from cohesive_root_dependencies)"
    if sql(counts) != "100000|0":
        raise ValueError("Expected a complete published view without stored memberships")
    key = sql("""select conname from pg_constraint where contype='f'
        and conrelid='cohesive_root_dependencies'::regclass
        and confrelid='cohesive_root_documents'::regclass""")
    if not key.replace("_", "").isalnum():
        raise ValueError("Expected exactly one document foreign key")
    trials = []
    # Use both orders on independent stores. The first two repetitions warm the delete paths.
    order = (True, False, False, True, True, False)
    for enabled in (order if database.endswith("zero") else tuple(not flag for flag in order)):
        alter = "" if enabled else f'alter table cohesive_root_dependencies drop constraint "{key}";'
        plan, = json.loads(sql(f"""begin;
            {alter}
            explain (analyze, format json) delete from cohesive_root_generations
            where name='scale' and last_root is null;
            rollback;"""))
        if sql(counts) != "100000|0":
            raise ValueError("Retirement rollback failed")
        trials.append(dict(enabled=enabled, ms=plan["Execution Time"], triggers=plan.get("Triggers", [])))
    return dict(constraint=key, trials=trials)


def measure(output, builds, sdk, reverse):
    """Run four balanced rounds per fresh fixture, retaining initial builds separately."""
    prior = read_json(HERE / "linux-spin.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "skewphases", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        stage(output, builds, sdk, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image), ExitStack() as stack:
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            workers = {}
            for arm in reversed(ARMS) if reverse else ARMS:
                session.condition = arm
                workers[arm] = stack.enter_context(worker(client, session, "27017", output / arm, "skew" + arm, True))
            for step in range(5):
                order = ARMS if not step else [ARMS[(step - 1 + i) % 4] for i in (0, 1, 3, 2)]
                for arm in reversed(order) if reverse else order:
                    session.condition = f"{step}-{arm}"
                    process = workers[arm]
                    print("run", file=process.stdin, flush=True)
                    result, = json.loads(response(process, arm))
                    if result["mode"] != "rebuild" or result["roots"] != 100000:
                        raise ValueError("Incomplete replacement")
                    for cost in result["costs"]:
                        cost["statement"] = statements.index(cost.pop("query"))
                    runs.append(dict(step=step, arm=arm, **result))
                    print(session.condition, round(result["ms"]), round(result["userMs"] + result["kernelMs"]),
                          result.get("phases", {}), flush=True)
            for process in workers.values():
                if process.wait(timeout=30):
                    raise ValueError("Failed document verification")
            # After every worker exits, use the two published stores without perturbing timing.
            session.condition = "retirement"
            deletes = {name: retirement(session, "skew" + name) for name in ("cohesivezero", "cohesivemeter")}
        paths = ("linux_phases.py", "LinuxPhases.cs", "linux_spin.py", "linux-spin.json", "current-overlap.json")
        session.report(dict(revision=baseline["revision"], reverse=reverse, linuxImageId=baseline["linuxImageId"],
                            mongoImageId=image, retirement=deletes, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.sdk.resolve(), args.reverse)
