"""Sample allocations during verified twelve-input rebuilds in disposable Release builds."""
import argparse
import json
import os
import shutil
from pathlib import Path

from compare import compile_sdk, group_dependencies, storage_counts
from indexed_sources import adapter_project
from current_scale import REFERENCE, overlap_reads
from reference_scale import harness
from typescript_compare import substitute
from qualify import BASE, HERE, build, pilot
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


REBUILDS = 10
SDK_PAIRS = ("child-positions.json", "shared-index.json")


def instrument(folder, count):
    """Mark only measured rebuilds, preserving the original warmup and all result checks."""
    path = folder / "scorer/Program.cs"
    source = path.read_text()
    for old, new in [
        ("new[] { true, false }", f"Enumerable.Repeat(false, {count}).Prepend(true)"),
        ("var mode in modes", 'var mode in warm ? modes : new[] { "rebuild" }'),
        ("var start = GC.", "if (!warm) Window.Log.Begin();\n    var start = GC."),
        (" - start;", " - start;\n    if (!warm) Window.Log.End();"),
    ]:
        if source.count(old) != 1:
            raise ValueError(f"Unexpected benchmark boundary {old}")
        source = source.replace(old, new)
    path.write_text(source + MARKERS)


MARKERS = """
[System.Diagnostics.Tracing.EventSource(Name = "LoadSearch-Allocation")]
sealed class Window : System.Diagnostics.Tracing.EventSource
{
    public static readonly Window Log = new();
    [System.Diagnostics.Tracing.Event(1)] public void Begin() => WriteEvent(1);
    [System.Diagnostics.Tracing.Event(2)] public void End() => WriteEvent(2);
}
"""


def record(session, port, output, arm, database):
    """Record a Release process on fresh stores, returning the trace path and verified output."""
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
    trace = output / f"{database}.nettrace"
    env = dict(os.environ, DOTNET_EnableEventPipe="1", DOTNET_EventPipeOutputPath=str(trace),
               DOTNET_EventPipeConfig="Microsoft-Windows-DotNETRuntime:1:5,LoadSearch-Allocation:FFFFFFFFFFFFFFFF:4")
    result = capture("dotnet", "bin/Release/net10.0/LoadSearch.dll", session.port, port, database,
                     cwd=output / arm, env=env, timeout=300)
    return trace, result


def stage_scale(folder, conventional):
    """Keep the exact 100K verifier, marking one replacement and three warmed busy renames."""
    harness(folder, conventional)
    program = folder / "scorer/Program.cs"
    substitute(program,
               ("builds = 5, cycles = 12", "builds = 2, cycles = 4"),
               ("var results = new List<object>();", "var results = new List<object>();\nint step;"),
               ("for (int step = 0;", "for (step = 0;"),
               ('Console.WriteLine("ready");', ''),
               ('if (Console.ReadLine() != "run") throw new InvalidOperationException("Missing run barrier");', ''),
               ("long start = GC.", """bool trace = step == 1 || (step > builds && mode == "busy");
    if (trace) Window.Log.Begin();
    long start = GC."""),
               (" - start;", " - start;\n    if (trace) Window.Log.End();"),
               ("ms = timer.Elapsed.TotalMilliseconds, allocated, costs", "allocated, trace"))
    program.write_text(program.read_text() + MARKERS)


def meter_page(relations):
    """Measure disjoint synchronous intervals in each temporary SDK, outside provider awaits."""
    shutil.copy(HERE / "RebuildMeter.cs", relations)

    def before(anchor, stop=None, start=True):
        """Require a unique boundary in both revisions and leave the statement intact."""
        end = f'RebuildMeter.Stop("{stop}"); ' if stop else ""
        begin = "RebuildMeter.Start(); " if start else ""
        return anchor, end + begin + anchor

    substitute(relations / "Authoring/RootedPage.cs",
               before("var sources = new RelationQueryInMemorySources(Plan,"),
               before("while (pending.Count > 0)", "setup", False),
               before("var groups = pending.Where"),
               before("var admissions = await", "prepare", False),
               before("admissions[i][j](sources);"),
               before("Attach(items[j].Edge", "bind"),
               before("pending.Remove(items[j].Edge)", "attach", False),
               before("var prepared = sources.PrepareEvaluation(Definition);"),
               before("if (!NeedsEvaluationTelemetry", "evaluation", False),
               before("var documents = new TResult[projected.Length];"),
               before("return new(documents, retained, identities);", "dto", False))
    # Include root sorting in both arms even though the parent sorts inside its foreach.
    substitute(relations / "Authoring/IndependentCollections.cs",
               before("var roots = inputs[parent.Start].Rows;"),
               before("if (!Read(parent, root.Value)", "indexAndAdvance"),
               before("for (var i = 0; i < children.Length; i++)", "parent", False),
               before("var branch = children[i];"),
               before("var collection = assembly.Collections[i];", "children"),
               ("items[i].Finish(collection));", 'items[i].Finish(collection)); RebuildMeter.Stop("finish");'),
               before("var document = fields.Finish();"),
               before("documents[position", "validate"),
               before("return documents;", "indexAndAdvance", False))


def build_pair(session, port, output, sdk, pair):
    """Requalify both integrated SDKs, then instrument only the benchmark programs."""
    from current_pair import prepare

    baseline = read_json(HERE / "current-overlap.json")["conditions"]
    if prepare(session, port, output, sdk, pair["revisions"], baseline) != pair["cases"]:
        raise ValueError("Changed SDK qualification")
    session.condition = "build"
    for arm, revision in pair["revisions"].items():
        meter_page(output / revision / "src/Cohesive.Relations")
        folder = output / arm
        stage_scale(folder, False)
        substitute(folder / "scorer/Program.cs",
                   ("if (trace) Window.Log.Begin();", "RebuildMeter.Reset(); if (trace) Window.Log.Begin();"),
                   ("allocated, trace });", "allocated, trace, phases = RebuildMeter.Read() });"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)


def build_control(output, sdk, pair, revision, current):
    """Reconstruct a conventional control and its matching qualified SDK binding."""
    conventional = output / "conventional"
    build(conventional, "Conventional", benchmark=True)
    if current:
        control = conventional / "references/Conventional.cs"
        overlap_reads(control)
        if sha(control) != pair["conventional"]:
            raise ValueError("Changed conventional control")
    stage_scale(conventional, True)
    pilot.build_locked(conventional, "Conventional")
    template = output / "template"
    build(template, "Cohesive", benchmark=True)
    source = template / "references/Cohesive.cs"
    if current:
        shutil.copy(HERE / REFERENCE, source)
    else:
        group_dependencies(template)
        substitute(source, (".GroupDependenciesByRoot()", ".GroupDependenciesByRoot().UseSourceLookups()"))
        if sha(source) != pair["bindings"]["candidate"]:
            raise ValueError("Changed source lookup binding")
    stage_scale(template, False)
    compile_sdk(output / "source", template, adapter_project(output, sdk, revision))


def profile_scale(output, sdk, analyzer, comparison):
    """Trace qualified arms with identical inputs in opposite orders."""
    report = read_json(HERE / comparison)
    pair = report["conditions"]
    qualified = read_json(HERE / "qualified.json")
    if not report["passed"] or not qualified["passed"]:
        raise ValueError("Missing reference or source qualification")
    # The original comparison used the same adapter builder before --baseline was added.
    history = read_json(HERE / "history.json")
    archived = history["beforeSnapshotReuse"]["inputs"]
    for base, inputs in ((BASE, qualified["conditions"]["inputs"]), (HERE, pair["inputs"])):
        for path, digest in inputs.items():
            if (comparison == "source-allocations.json" and path == "indexed_sources.py"
                    and digest == archived[path]):
                continue
            # These frozen SDK pairs predate the optional typed-page host switch.
            if (comparison in SDK_PAIRS and path == "current_pair.py"
                    and digest == history["beforeTypedPages"]["inputs"][path]):
                continue
            if sha(base / path) != digest:
                raise ValueError(f"Requalify changed input {path}")
    with verification_run(output, "scalealloc", pilot.VerdictError,
                          server_args=("-c", "shared_preload_libraries=pg_stat_statements")) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        if comparison in SDK_PAIRS:
            build_pair(session, port, output, sdk, pair)
            arms = ("parent", "candidate")
            measured = {arm: arm for arm in arms}
            provenance = dict(revisions=pair["revisions"])
        else:
            current = comparison == "current-overlap.json"
            revision = pair["revision"] if current else pair["revisions"]["candidate"]
            build_control(output, sdk, pair, revision, current)
            arms = ("conventional", "source")
            measured = dict(conventional="conventional", source="cohesive") if current else dict.fromkeys(arms, "candidate")
            provenance = dict(revision=revision)
        runs = []
        first, second = arms
        for shape, arm in (("flat", first), ("flat", second), ("skew", second), ("skew", first)):
            database = shape + arm
            session.condition = database
            trace, result = record(session, port, output, arm, database)
            steps = [json.loads(line) for line in result.splitlines()]
            schedule = [s for s in pair["runs"] if s["arm"] == measured[arm] and s["shape"] == shape
                        and s["step"] in (0, 1, 5, 6, 7, 8)]
            actual = [[(s["mode"], s["roots"]) for s in step] for step in steps]
            expected = [[(s["mode"], s["roots"]) for s in step["samples"]] for step in schedule]
            if actual != expected:
                raise pilot.VerdictError(database, "Incomplete scale schedule")
            samples = [s for step in steps for s in step if s["trace"]]
            modes = [s["mode"] for s in samples]
            if modes != ["rebuild", "busy", "busy", "busy"]:
                raise ValueError("Unexpected allocation windows")
            profile = json.loads(capture("dotnet", analyzer, trace, ",".join(modes), timeout=300))
            runs.append(dict(shape=shape, arm=arm, samples=samples, **profile))
            print(database, samples, flush=True)
        paths = ("allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj",
                 comparison, "indexed_sources.py", "reference_scale.py",
                 "Scale.cs", "ScaleCycles.cs", "compare.py", "qualified.json")
        if comparison in SDK_PAIRS:
            paths += ("RebuildMeter.cs",)
        session.report(dict(**provenance, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={name: sha(HERE / name) for name in paths}, runs=runs))


def profile(output, sdk, experiment):
    """Read the qualified pair and storage choice from its checked-in comparison."""
    capture("dotnet", "build", HERE / "allocations", "-c", "Release", "-p:NuGetAudit=false")
    analyzer = HERE / "allocations/bin/Release/net10.0/Allocations.dll"
    if experiment.endswith(".json"):
        return profile_scale(output, sdk, analyzer, experiment)
    comparison = f"{experiment}-comparison.json"
    pair = read_json(HERE / comparison)["conditions"]
    grouped_arms = []
    if "groupedSource" in pair:
        grouped_arms = ["parent", "candidate"] if pair.get("groupedBaseline") else ["candidate"]
    inputs = ("allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj",
              "compare.py", "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json", comparison)
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    with verification_run(output, "alloc", pilot.VerdictError,
                          server_args=("-c", "shared_preload_libraries=pg_stat_statements")) as session, \
            pilot.mongo(session) as (port, image):
        for arm in ("Conventional", "Cohesive"):
            folder = output / arm
            build(folder, arm, benchmark=True)
            instrument(folder, REBUILDS)
            if arm == "Conventional":
                capture("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Conventional", cwd=folder)
        revisions = pair["revisions"]
        # Each compiled arm gets an independent copy. Switch the template before
        # the first grouped arm and retain that binding for the rest of the pair.
        for arm in ("parent", "candidate"):
            commit = revisions[arm]
            source = output / (arm + "-sdk")
            source.mkdir()
            archive = output / "sdk.tar"
            run("git", "archive", "-o", archive, commit, "Directory.Build.props", "src", cwd=sdk)
            run("tar", "-xf", archive, cwd=source)
            if grouped_arms and arm == grouped_arms[0]:
                if group_dependencies(output / "Cohesive") != pair["groupedSource"]:
                    raise ValueError("Grouped arm differs from the qualified binding")
            compile_sdk(output / arm, output / "Cohesive",
                        source / "src/adapters/Cohesive.Adapters.Postgres/Cohesive.Adapters.Postgres.csproj")
        runs = []
        order = ("Conventional", "parent", "candidate")
        for index, arm in enumerate((*order, *reversed(order))):
            database = f"{arm.lower()}{index}"
            session.condition = database
            trace, result = record(session, port, output, arm, database)
            samples = json.loads(result)
            if len(samples) != REBUILDS or any(s["mode"] != "rebuild" or s["roots"] != 512 for s in samples):
                raise pilot.VerdictError(database, "Incomplete rebuild schedule")
            layout = None
            if arm != "Conventional":
                layout = storage_counts(session, database, grouped=arm in grouped_arms)
            profile = json.loads(capture("dotnet", analyzer, trace))
            if len(profile["windows"]) != REBUILDS:
                raise ValueError("Missing allocation markers")
            runs.append(dict(arm=arm, storage=layout, allocated=[s["allocated"] for s in samples], **profile))
            print(database, flush=True)
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"), revisions=revisions,
                            inputs={name: sha(HERE / name) for name in inputs}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--projection", dest="experiment", action="store_const", const="projection")
    choice.add_argument("--inputs", dest="experiment", action="store_const", const="inputs")
    choice.add_argument("--combined", dest="experiment", action="store_const", const="combined")
    choice.add_argument("--owners", dest="experiment", action="store_const", const="owners")
    choice.add_argument("--scale", dest="experiment", nargs="?", const="source-allocations.json",
                        choices=("source-allocations.json", "snapshot-comparison.json",
                                 "field-comparison.json", "ordinal-comparison.json", "current-overlap.json",
                                 *SDK_PAIRS),
                        help="Profile the matched arms from the specified verified 100K comparison")
    parser.set_defaults(experiment="grouped")
    args = parser.parse_args()
    profile(args.output.resolve(), args.sdk.resolve(), args.experiment)
