"""Retest the best single-key source plan end to end on the 100K skew workload."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path

from child_latency import response, worker
from compare import HERE, compile_sdk, pilot
from reference_scale import prepare
from scale_cycles import CYCLES
from source_routes import qualify, stage
from typescript_compare import substitute
from cohesive_evals.evidence import sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture


def measure(output, sdk):
    """Keep one generation per process and alternate verified changes after qualification."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "seek", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        revision = prepare(output, sdk)
        directory = output / "src/adapters/Cohesive.Adapters.Postgres"
        adapter = directory / "Cohesive.Adapters.Postgres.csproj"
        template = output / "template"
        substitute(template / "scorer/Program.cs", ("builds = 5,", "builds = 1,"))
        compile_sdk(output / "grouped", template, adapter)
        stage(directory)
        substitute(directory / "PostgresRootedView.cs",
                   ('string lookup;', 'string lookup;\n        string seek = "";'),
                   ('lookup = $"p.{Column(edge)}";', '''lookup = $"p.{Column(edge)}";
            if (parent.Input.Direction == RelationshipTraversalDirection.Inverse)
                seek = $" and p.{binding.Lookup}>$1";'''),
                   ('{root}>$1 order by', '{root}>$1{seek} order by'),
                   ('var query = (sourceRoutes ??= CompileSourceRoutes())[input];',
                    '''var query = (sourceRoutes ??= CompileSourceRoutes())[input];
        object argument = keys;
        if (keys.Length == 1)
        {
            query = query.Replace("=any($2)", "=$2", StringComparison.Ordinal);
            argument = keys[0];
        }'''),
                   ('Command(query, cursor, keys, pageSize)', 'Command(query, cursor, argument, pageSize)'))
        checks = qualify(session, port, output, adapter)
        compile_sdk(output / "seek", template, adapter)
        steps = []
        statements = {}
        with ExitStack() as stack:
            workers = {arm: stack.enter_context(worker(session, port, output / arm, "skew" + arm, True))
                       for arm in ("grouped", "seek")}
            for step in range(CYCLES + 1):
                for arm in (workers if step % 2 == 0 else reversed(workers)):
                    session.condition = f"{arm}-{step}"
                    process = workers[arm]
                    print("run", file=process.stdin, flush=True)
                    samples = json.loads(response(process, session.condition))
                    for sample in samples:
                        for cost in sample["costs"]:
                            sql = cost.pop("query")
                            cost["statement"] = statements.setdefault(sql, len(statements))
                    steps.append(dict(arm=arm, step=step, samples=samples))
                    print(session.condition, samples[-1]["ms"], flush=True)
            for process in workers.values():
                if process.wait(timeout=30):
                    raise ValueError("Unsuccessful scorer exit")
        paths = ("source_seek.py", "source-routes.json", "delayed-owner.json", "source_routes.py", "SourceRoutes.cs")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            cases=checks, inputs={p: sha(HERE / p) for p in paths},
                            runs=steps, statements=list(statements)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
