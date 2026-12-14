"""Measure synchronous SDK allocation sites and PostgreSQL statements on verified 512-load rebuilds."""
import argparse
import json
import subprocess
from pathlib import Path
import shutil

from compare import BASE, HERE, build, compile_sdk, group_dependencies, pilot, storage_counts
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def meter_sdk(src):
    """Bracket disjoint synchronous blocks in the pinned archive, failing if any anchor changes."""
    relations = src / "Cohesive.Relations"
    shutil.copy(HERE / "RebuildMeter.cs", relations)
    authoring = relations / "Authoring"

    def before(anchor, stop=None, start=True):
        """Place the counters before one unambiguous statement."""
        end = f'RebuildMeter.Stop("{stop}"); ' if stop else ""
        begin = "RebuildMeter.Start(); " if start else ""
        return anchor, end + begin + anchor

    substitute(authoring / "RootedPage.cs",
               before("var sources = new RelationQueryInMemorySources(Plan,"),
               before("while (pending.Count > 0)", "setup", False),
               before("var groups = pending.Where"),
               before("var admissions = await", "prepare", False),
               before("admissions[i][j](sources);"),
               before("Attach(items[j].Edge", "admit"),
               before("pending.Remove(items[j].Edge)", "attach", False),
               before("var evaluator = sources.Build(Definition);"),
               before("if (!NeedsEvaluationTelemetry", "build", False),
               before("var documents = new TResult[projected.Length];"),
               before("return new(documents, dependencies, identities);", "dto", False))
    substitute(authoring / "IndependentCollections.cs",
               before("var roots = inputs[parent.Start];"),
               before("foreach (var root in roots.OrderBy", "indexes", False),
               before("if (!Read(parent, root)"),
               before("for (var i = 0; i < children.Length; i++)", "parent", False),
               before("var branch = children[i];"),
               before("foreach (var child in byOwner", "collection", False),
               before("if (!Read(branch, child)"),
               before("var key = NestedQueryResultAssembler.IdentityKey", "childRead"),
               ("NestedQueryResultAssembler.AddChild(key, Project(branch, 0), items[i]);",
                """{
                            var values = Project(branch, 0);
                            RebuildMeter.Stop("childFields");
                            RebuildMeter.Start();
                            NestedQueryResultAssembler.AddChild(key, values, items[i]);
                        }
                        RebuildMeter.Stop("childInsert");"""),
               before("var document = NestedQueryResultAssembler.Finish"),
               before("if (!ObservationValidator.TryValidateAgainstShape", "finish"),
               before("documents[position++] = document;", "validate", False))
    adapter = src / "adapters/Cohesive.Adapters.Postgres"
    substitute(adapter / "PostgresRootedView.cs",
               before("var present = page.RootIds.ToHashSet"),
               before("await Persist(generation, ids", "verify", False),
               before("await using var batch = new NpgsqlBatch(sql);"),
               before("var inputs = new string[dependencies.Count];", "documentBatch"),
               before("await batch.ExecuteNonQueryAsync(ct);", "dependencyBatch", False))
    return adapter / "Cohesive.Adapters.Postgres.csproj"


def instrument(folder):
    """Keep the normal warmup and collect counters outside the measured replacement."""
    scorer = folder / "scorer"
    shutil.copy(HERE / "RebuildCosts.cs", scorer)
    substitute(scorer / "Program.cs",
               ("var mode in modes", 'var mode in warm ? modes : new[] { "rebuild" }'),
               ("    // Snapshot before the observer", """    var costs = warm ? null : await RebuildCosts.Read(sql);
    // Snapshot before the observer"""),
               ("    var start = GC.", """#if COHESIVE
    RebuildMeter.Reset();
#endif
    var start = GC."""),
               ("if (!warm && !diagnose) samples.Add(new { mode, roots, ms = timer.Elapsed.TotalMilliseconds, allocated, selects, rows, finds, returned });",
                """if (!warm)
    {
        object? phases = null;
#if COHESIVE
        phases = RebuildMeter.Read();
#endif
        samples.Add(new { roots, ms = timer.Elapsed.TotalMilliseconds, allocated, phases, costs });
    }"""))


def measure(output, sdk):
    """Alternate both orders on fresh stores and preserve the SQL associated with each counter."""
    baseline = read_json(HERE / "ordered-comparison.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "phases", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        archive = output / "sdk.tar"
        run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
        (output / "sdk").mkdir()
        run("tar", "-xf", archive, "-C", output / "sdk")
        adapter = meter_sdk(output / "sdk" / "src")
        arms = ("Conventional", "Cohesive")
        for arm in arms:
            folder = output / arm
            build(folder, arm, benchmark=True)
            instrument(folder)
            if arm == "Conventional":
                capture("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Conventional", cwd=folder)
            else:
                if group_dependencies(folder) != baseline["groupedSource"]:
                    raise ValueError("Changed grouped binding")
                compile_sdk(output / "grouped", folder, adapter)
        statements = {}
        runs = []
        for index in range(6):
            for arm in arms if index % 2 == 0 else reversed(arms):
                name = f"{arm.lower()}{index}"
                session.condition = name
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
                log = output / f"{name}.log"
                folder = output / ("grouped" if arm == "Cohesive" else arm)
                pilot.run_scorer(session, port, folder, name, log)
                sample, = read_json(log)
                if arm == "Cohesive":
                    storage_counts(session, name, grouped=True)
                    result = run("docker", "exec", "-i", session.container, "psql", "-XqAt", "-U", "postgres",
                                 "-d", name, "-v", "ON_ERROR_STOP=1", text=True, stdout=subprocess.PIPE,
                                 input=(HERE / "rebuild_index.sql").read_text())
                    sample["indexReplay"] = json.loads(result.stdout)
                    if sample["phases"]["dto"]["count"] != 26:
                        raise ValueError("Incomplete SDK projection measurement")
                for cost in sample["costs"]:
                    query = cost.pop("query")
                    cost["statement"] = statements.setdefault(query, len(statements))
                runs.append(dict(arm=arm, round=index, **sample))
                print(name, flush=True)
        paths = ("rebuild_phases.py", "rebuild_index.sql", "RebuildMeter.cs", "RebuildCosts.cs", "compare.py", "typescript_compare.py",
                 "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json", "ordered-comparison.json")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
