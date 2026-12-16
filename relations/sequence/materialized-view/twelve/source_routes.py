"""Probe source-side invalidation on disposable copies of the pinned Load Search SDK."""
import argparse
import json
from pathlib import Path

from reference_scale import prepare
from compare import HERE, build, compile_sdk, group_dependencies, pilot
from qualify import CHECKS
from scale_cycles import paired_steps
from typescript_compare import substitute
from cohesive_evals.evidence import sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture


def stage(directory):
    """Derive queries from bound tables and bypass dependency persistence in this build only."""
    view = directory / "PostgresRootedView.cs"
    fragment = (HERE / "SourceRoutes.cs").read_text()
    substitute(directory / "PostgresRootedTables.cs",
               ("    bool grouped;", """    bool grouped;
    readonly Dictionary<Type, (string Table, string Lookup)> bindings = [];"""),
               ("var column = Column(lookup);", """var column = Column(lookup);
        bindings.Add(typeof(T), ($"{Quote(schema)}.{Quote(table)}", Quote(column)));"""),
               ("GroupDependenciesByRoot = grouped", """GroupDependenciesByRoot = grouped,
            Bindings = bindings.ToDictionary(b => ((Cohesive.Relations.Compilation.RelationQueryInputId)
                relation.GetType().GetMethod("TraversalInput")!.MakeGenericMethod(b.Key)
                    .Invoke(relation, null)!).Value, b => b.Value)"""))
    substitute(view,
               ("    string ReversePageSql(int keyCount)", fragment + "\n    string ReversePageSql(int keyCount)"),
               ("GroupDependenciesByRoot = GroupDependenciesByRoot };",
                "GroupDependenciesByRoot = GroupDependenciesByRoot, Bindings = Bindings };"),
               ("var query = ReversePageSql(keys.Length);",
                "var query = (sourceRoutes ??= CompileSourceRoutes())[input];"),
               ("Command(query, generation, cursor, pageSize, keys, input)", "Command(query, cursor, keys, pageSize)"),
               ("if (GroupDependenciesByRoot)\n                    await RefreshDependencyStatistics(ct);", ""))
    source = view.read_text()
    start = source.index("        // Fill the columns together")
    end = source.index("        var advance =", start)
    view.write_text(source[:start] + source[end:])


def qualify(session, port, output, adapter):
    """Require the independent schedule and both dropped-change controls before timing."""
    template = output / "checks"
    build(template, "Cohesive")
    group_dependencies(template)
    folder = output / "probe"
    compile_sdk(folder, template, adapter)
    cases = {}
    for mode, expected in (("reference", None), ("drop-type", "chain"), ("drop-move", "move")):
        session.condition = mode
        database = mode.replace("-", "_")
        capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
        path = folder / f"{mode}.log"
        pilot.run_scorer(session, port, folder, database, path, mode)
        result = json.loads(path.read_text())
        print(mode, result, flush=True)
        if result["failed"] != expected or result["passed"] != list(CHECKS[:CHECKS.index(expected)] if expected else CHECKS):
            raise pilot.VerdictError(result["failed"] or mode, str(result))
        cases[mode] = result
    return cases


def measure(output, sdk):
    """Compare unmodified grouped storage with the source probe in alternating verified steps."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "routes", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        revision = prepare(output, sdk)
        directory = output / "src/adapters/Cohesive.Adapters.Postgres"
        adapter = directory / "Cohesive.Adapters.Postgres.csproj"
        stage(directory)
        cases = qualify(session, port, output, adapter)
        compile_sdk(output / "direct", output / "template", adapter)
        runs = paired_steps(session, port, output, ("cohesive", "direct"))
        statements = {}
        for step in runs:
            for sample in step["samples"]:
                for cost in sample["costs"]:
                    sql = cost.pop("query")
                    cost["statement"] = statements.setdefault(sql, len(statements))
        paths = ("SourceRoutes.cs", "source_routes.py", "reference_scale.py", "reference-scale.json",
                 "scorer/Program.cs", "scorer/Schema.cs", "scale_cycles.py", "ScaleCycles.cs", "Scale.cs")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases,
                            statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
