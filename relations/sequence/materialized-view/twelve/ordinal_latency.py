"""Locate flat update latency in the qualified direct-row comparison using disposable builds."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from child_latency import response, worker
from indexed_sources import BASE, HERE, adapter_project, build, compile_sdk, group_dependencies, pilot
from reference_scale import harness
from scale_cycles import BUILDS, CYCLES
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

HISTORY = (1, 1, 5, 5, 1, 1)
UPDATES = 36
PAIR = "ordinal-comparison.json"


def instrument(root, adapter):
    """Bracket sequential waits and CPU work in archived SDK copies, rejecting ambiguous edits."""
    relations = root / "src/Cohesive.Relations"
    shutil.copy(HERE / "PageLatency.cs", relations)

    def boundary(phase, anchor):
        """End the named phase immediately before its unique successor."""
        return anchor, f'PageLatency.End("{phase}"); {anchor}'

    substitute(relations / "Authoring/RootedPage.cs",
               boundary("binding", "var admissions = await"),
               boundary("providers", "for (var i = 0; i < batch.Length; i++)"),
               boundary("binding", "if (!NeedsEvaluationTelemetry"),
               boundary("projection", "var documents = new TResult[projected.Length];"),
               boundary("dto", "return new(documents, retained, identities);"))
    substitute(adapter / "PostgresRootedView.cs",
               boundary("control", "await using (var page = direct is null"),
               boundary("reverse", "if (ids.Count == 0)\n                return count;\n            await Replace("),
               boundary("control", "var roots = new List<TRoot>();\n        await using (var query"),
               boundary("rootRead", "await ReplacePage(generation, ids, roots, mode, ct);\n    }\n\n    async Task ReplacePage"),
               boundary("control", "var page = await relation.ReadPageAsync"),
               boundary("pack", "await batch.ExecuteNonQueryAsync(ct);"),
               ("await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct);",
                'await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct); PageLatency.End("persist");'))


def stage(output, sdk, pair):
    """Reuse the verified source binding and scale verifier with longer incremental histories."""
    template = output / "template"
    build(template, "Cohesive", benchmark=True)
    group_dependencies(template)
    harness(template, False)
    source = template / "references/Cohesive.cs"
    substitute(source, (".GroupDependenciesByRoot()", ".GroupDependenciesByRoot().UseSourceLookups()"))
    if set(pair["bindings"].values()) != {sha(source)}:
        raise ValueError("Changed source binding")
    substitute(template / "scorer/Program.cs",
               (f"builds = {BUILDS}, cycles = {CYCLES};",
                f'cycles = {UPDATES}; int builds = args[2].StartsWith("five") ? 5 : 1;'),
               ("var timer = Stopwatch.StartNew();", "PageLatency.Begin(); var timer = Stopwatch.StartNew();"),
               ("timer.Stop();", "timer.Stop(); var timing = PageLatency.Snapshot();"),
               ("allocated, costs });", "allocated, timing, costs });"))
    for arm, revision in pair["revisions"].items():
        adapter = adapter_project(output, sdk, revision)
        instrument(output / revision, adapter.parent)
        compile_sdk(output / arm, template, adapter)


def compact(sample):
    """Keep top-level SQL totals separate from the enclosing application intervals."""
    costs = sample.pop("costs")
    for key in ("execMs", "planMs", "calls"):
        sample[key] = sum(row[key] for row in costs)
    timing = sample.pop("timing")
    phases = timing.pop("phases")
    if sample.keys() & (phases.keys() | timing.keys()):
        raise ValueError("Timing names overlap operation fields")
    sample.update(phases)
    sample.update(timing)
    return sample


def run_pair(session, port, output, index, builds):
    """Alternate entire verified steps, reversing initial process and run order across pairs."""
    arms = ("parent", "candidate") if index % 2 == 0 else ("candidate", "parent")
    prefix = "five" if builds == 5 else "one"
    with ExitStack() as stack:
        processes = {}
        for arm in arms:
            name = f"{prefix}{index}{arm}"
            session.condition = name
            processes[arm] = stack.enter_context(worker(session, port, output / arm, name, True))
        for step in range(builds + UPDATES):
            for arm in arms if step % 2 == 0 else reversed(arms):
                session.condition = f"{index}-{step}-{arm}"
                process = processes[arm]
                print("run", file=process.stdin, flush=True)
                samples = json.loads(response(process, session.condition))
                if len(samples) != (1 if step < builds else 7):
                    raise ValueError("Incomplete verified step")
                print(session.condition, round(sum(s["ms"] for s in samples), 2), flush=True)
                yield dict(pair=index, arm=arm, cycle=step-builds, samples=[compact(s) for s in samples])
        for process in processes.values():
            if process.wait(timeout=30):
                raise ValueError("Worker failed after verification")


def measure(output, sdk):
    """Require frozen inputs and record all steps, including warmup, for independent analysis."""
    original = read_json(HERE / PAIR)
    qualified = read_json(HERE / "qualified.json")
    if not original["passed"] or not qualified["passed"]:
        raise ValueError("Missing successful qualification")
    pair = original["conditions"]
    for base, report in ((BASE, qualified["conditions"]), (HERE, pair)):
        for path, digest in report["inputs"].items():
            if sha(base / path) != digest:
                raise ValueError(f"Changed benchmark input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "rowtiming", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        stage(output, sdk, pair)
        runs = []
        for index, builds in enumerate(HISTORY):
            runs.extend(run_pair(session, port, output, index, builds))
        paths = (PAIR, "ordinal_latency.py", "PageLatency.cs")
        session.report(dict(revisions=pair["revisions"], mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, histories=HISTORY, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
