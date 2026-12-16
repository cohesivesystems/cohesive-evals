"""Compare grouped publication and live updates at 100K using trusted, qualified SDK builds."""
import argparse
from pathlib import Path
import shutil

from compare import HERE, compile_sdk, pilot
from scale import history
from typescript_compare import substitute
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture


def stage(output, build):
    """Reuse both source archives and the grouped template after checking the qualification."""
    report = read_json(build / "report.json")
    baseline = read_json(HERE / "refresh-qualification.json")["conditions"]
    fields = ("cases", "inputs", "groupedSource", "groupedBaseline", "revisions", "diagnostics")
    if not report["passed"] or any(report["conditions"][k] != baseline[k] for k in fields):
        raise ValueError("Expected the recorded successful comparison build")
    for data in (baseline, read_json(HERE / "scale.json")["conditions"]):
        for path, digest in data["inputs"].items():
            if sha(HERE / path) != digest:
                raise ValueError(f"Changed benchmark input {path}")
    template = output / "template"
    shutil.copytree(build / "workload", template, ignore=shutil.ignore_patterns("bin", "obj"))
    if sha(template / "references/Cohesive.cs") != baseline["groupedSource"]:
        raise ValueError("Changed grouped binding")
    scorer = template / "scorer"
    shutil.copy(HERE / "Scale.cs", scorer / "Program.cs")
    for name in ("GenerationProbe.cs", "RebuildCosts.cs"):
        shutil.copy(HERE / name, scorer)
    # Check the statistics actually describe the published UUID. A completed
    # ANALYZE statement alone can also mean SKIP_LOCKED bypassed maintenance.
    substitute(scorer / "Program.cs",
               ("    await Verify(expected);", '''    bool? currentScope = null;
    if (key is null)
        currentScope = (bool)(await new NpgsqlCommand("""
            select exists(select 1 from pg_stats, cohesive_root_generations
              where schemaname='public' and tablename='cohesive_root_dependencies'
              and attname='scope' and id = any(most_common_vals::text::uuid[]))
            """, sql).ExecuteScalarAsync())!;
    await Verify(expected);'''),
               ("allocated, trace }", "allocated, trace, currentScope }"))
    for arm in baseline["revisions"]:
        adapter = build / f"{arm}-sdk/src/adapters/Cohesive.Adapters.Postgres"
        compile_sdk(output / arm / "candidate", template, adapter / "Cohesive.Adapters.Postgres.csproj")
    return baseline["revisions"]


def measure(output, build):
    """Run fresh database pairs in opposite orders and include maintenance in the rebuild timer."""
    output.mkdir(parents=True, exist_ok=False)
    revisions = stage(output, build)
    statements = {}
    runs = []
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    for shape, arms in (("flat", ("parent", "candidate")), ("skew", ("candidate", "parent"))):
        for arm in arms:
            with verification_run(output / (shape + arm), "refresh", pilot.VerdictError, server_args=options) as session, \
                    pilot.mongo(session) as (port, image):
                print(arm, shape, flush=True)
                result = history(session, port, output / arm, 100000, shape, 3, statements)
                runs.append(dict(arm=arm, postgresImageId=session.image_id, mongoImageId=image, **result))
    paths = ("refresh_scale.py", "refresh-qualification.json", "scale.json", "scale.py")
    data = dict(revisions=revisions, dotnet=capture("dotnet", "--version"), statements=list(statements),
                inputs={p: sha(HERE / p) for p in paths}, runs=runs)
    dump(output / "report.json", dict(passed=True, conditions=data))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("build", type=Path, help="Trusted compare.py output for the pinned grouped SDKs")
    args = parser.parse_args()
    measure(args.output.resolve(), args.build.resolve())
