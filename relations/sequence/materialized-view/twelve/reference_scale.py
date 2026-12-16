"""Compare conventional and grouped Cohesive references on the verified 100K cycle schedule."""
import argparse
from pathlib import Path
import shutil

from compare import BASE, HERE, build, compile_sdk, group_dependencies, pilot
from scale_cycles import BUILDS, CYCLES, paired_steps
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def harness(folder, conventional):
    """Reuse the independent scale verifier and cycle operations without SDK phase timers."""
    scorer = folder / "scorer"
    fixture, marker, _ = (HERE / "Scale.cs").read_text().partition("var probe = new GenerationProbe")
    if not marker:
        raise ValueError("Missing scale verifier boundary")
    program = scorer / "Program.cs"
    program.write_text(fixture + (HERE / "ScaleCycles.cs").read_text())
    shutil.copy(HERE / "RebuildCosts.cs", scorer)
    substitute(program,
               ("int count = int.Parse(args[3]), builds = int.Parse(args[5]);",
                f"const int count = 100000, builds = {BUILDS}, cycles = {CYCLES};"),
               ('args[4] == "skew"', 'args[2].StartsWith("skew")'),
               ("var probe = new GenerationProbe(sql, false);", ""),
               ('''    bool rebuild = mode == "rebuild";
    if (rebuild) await probe.Begin();''', ""),
               ("PageLatency.Begin();", "long start = GC.GetTotalAllocatedBytes(true);"),
               ('''    var timing = PageLatency.Snapshot();
    object trace = rebuild ? await probe.End() : new { costs = await RebuildCosts.Read(sql) };''',
                '''    long allocated = GC.GetTotalAllocatedBytes(true) - start;
    var costs = await RebuildCosts.Read(sql);'''),
               ("timing, trace });", "allocated, costs });"))
    if conventional:
        substitute(program,
                   ("on cohesive_root_documents for each", "on documents for each"),
                   ("from cohesive_root_documents where", "from documents where"))


def prepare(output, sdk):
    """Use the checked reference sources, locked conventional build and qualified SDK revision."""
    qualification = read_json(HERE / "qualified.json")
    pair = read_json(HERE / "refresh-qualification.json")
    if not qualification["passed"] or not pair["passed"]:
        raise ValueError("Missing successful qualification")
    for path, digest in qualification["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    baseline = pair["conditions"]
    revision = baseline["revisions"]["candidate"]
    conventional = output / "conventional"
    build(conventional, "Conventional", benchmark=True)
    harness(conventional, True)
    pilot.build_locked(conventional, "Conventional")
    template = output / "template"
    build(template, "Cohesive", benchmark=True)
    if group_dependencies(template) != baseline["groupedSource"]:
        raise ValueError("Changed grouped reference")
    harness(template, False)
    archive = output / "sdk.tar"
    run("git", "archive", "-o", archive, revision, "Directory.Build.props", "src", cwd=sdk)
    run("tar", "-xf", archive, "-C", output)
    adapter = output / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj"
    compile_sdk(output / "cohesive", template, adapter)
    return revision


def measure(output, sdk):
    """Record verified client timings and SQL counters for identical alternating workloads."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "references", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        revision = prepare(output, sdk)
        try:
            runs = paired_steps(session, port, output, ("conventional", "cohesive"))
        except RuntimeError as error:
            for log in output.glob("*.log"):
                detail = log.read_text()
                if "System.IO.InvalidDataException:" in detail:
                    raise pilot.VerdictError("write set or document mismatch", detail) from error
            raise
        statements = {}
        for step in runs:
            for sample in step["samples"]:
                for cost in sample["costs"]:
                    sql = cost.pop("query")
                    cost["statement"] = statements.setdefault(sql, len(statements))
        paths = ("reference_scale.py", "scale_cycles.py", "ScaleCycles.cs", "Scale.cs", "RebuildCosts.cs",
                 "child_latency.py", "compare.py", "qualify.py", "typescript_compare.py", "qualified.json",
                 "refresh-qualification.json", "references/Conventional.cs", "references/Cohesive.cs")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
