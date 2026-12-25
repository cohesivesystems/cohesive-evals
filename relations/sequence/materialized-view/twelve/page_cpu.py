"""Profile one verified 100K typed rebuild at a time on macOS using a disposable SDK."""
import argparse
import json
from pathlib import Path
import shutil
import sys

from child_latency import response, worker
from current_pair import BASE, HERE, enable_typed_pages, pilot, prepare
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def instrument(relations):
    """Wrap synchronous regions in the archive, rejecting moved or ambiguous boundaries."""
    shutil.copy(HERE / "PageCpu.cs", relations)
    page = relations / "Authoring/RootedPage.cs"

    def begin(anchor):
        """Start a thread CPU region before a unique statement."""
        return anchor, "PageCpu.Begin(); " + anchor

    def finish(anchor, phase):
        """Stop before a statement, outside provider awaits."""
        return anchor, f'PageCpu.End("{phase}"); ' + anchor

    substitute(page, begin("var sources = new RelationQueryInMemorySources(Plan,"),
               finish("while (pending.Count > 0)", "setupAndRoots"),
               begin("var groups = pending.Where"), finish("var admissions = await", "requests"),
               begin("admissions[i][j](sources);"),
               ('Attach(items[j].Edge', 'PageCpu.End("bind"); PageCpu.Begin(); Attach(items[j].Edge'),
               finish("pending.Remove(items[j].Edge)", "attach"),
               begin("var prepared = sources.PrepareEvaluation(Definition);"))
    substitute(relations / "Authoring/IndependentCollections.cs",
               ("return typed.Project(roots,", '''{
                PageCpu.End("prepareProjection");
                PageCpu.Begin();
                return typed.Project(roots,'''),
               ("slots, Read);", "slots, Read); }"),
               ("bound[branch.Start] = source;", "var mark = PageCpu.Stamp(); bound[branch.Start] = source;"),
               ("for (var i = 0; i < branch.Slots.Count; i++)", '''PageCpu.Record("lookups", mark);
                mark = PageCpu.Stamp();
                for (var i = 0; i < branch.Slots.Count; i++)'''),
               ("slots[i] = value;\n                }", 'slots[i] = value;\n                } PageCpu.Record("slotContractsAndReads", mark);'))
    substitute(relations / "Execution/RootedInputAdmission.cs",
               ("reader.Project(value, scratch, 0);", '''PageCpu.Record("empty", PageCpu.Stamp());
                var mark = PageCpu.Stamp();
                reader.Project(value, scratch, 0);
                PageCpu.Record("convert", mark);
                mark = PageCpu.Stamp();'''),
               ("reader.Admission.ValidateRow(scratch, 0);", '''reader.Admission.ValidateRow(scratch, 0);
                PageCpu.Record("validateInput", mark);
                mark = PageCpu.Stamp();'''),
               ("return buffer.Append(scratch);", '''var result = buffer.Append(scratch);
                PageCpu.Record("store", mark);
                return result;'''))
    substitute(relations / "Authoring/TypedPageProbe.cs",
               ("foreach (var guard in Guards)", "var mark = PageCpu.Stamp(); foreach (var guard in Guards)"),
               ("return true;", 'PageCpu.Record("validateOutput", mark); return true;'),
               ("items.Add((input.Id, rank, child.Factory.Create(slots, arrays)));", '''var tick = PageCpu.Stamp();
                        var dto = child.Factory.Create(slots, arrays);
                        PageCpu.Record("childDto", tick);
                        items.Add((input.Id, rank, dto));'''),
               ("documents[position++] = (TResult)root.Create(fields, arrays);", '''var mark = PageCpu.Stamp();
                documents[position++] = (TResult)root.Create(fields, arrays);
                PageCpu.Record("rootDto", mark);'''),
               ("return documents;", 'PageCpu.End("projection"); return documents;'))


def profile(output, sdk):
    """Requalify the pinned SDK and retain CPU readings only for independently verified rebuilds."""
    if sys.platform != "darwin":
        raise RuntimeError("Thread CPU clock requires macOS")
    source = read_json(HERE / "page-positions.json")
    pair = source["conditions"]
    qualified = read_json(HERE / "qualified.json")
    if not source["passed"] or not qualified["passed"]:
        raise ValueError("Missing qualification")
    for base, inputs in ((BASE, qualified["conditions"]["inputs"]), (HERE, pair["inputs"])):
        for path, digest in inputs.items():
            if sha(base / path) != digest:
                raise ValueError(f"Requalify changed input {path}")
    revision = pair["revisions"]["candidate"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "pagecpu", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        baseline = read_json(HERE / "current-overlap.json")["conditions"]
        cases = prepare(session, port, output, sdk, {"candidate": revision}, baseline, "both", True)
        session.condition = "build"
        instrument(output / revision / "src/Cohesive.Relations")
        folder = output / "candidate"
        substitute(folder / "scorer/Program.cs",
                   ("builds = 5, cycles = 12", "builds = 5, cycles = 0"),
                   ("var timer = Stopwatch.StartNew();", "PageCpu.Reset(fine); var timer = Stopwatch.StartNew();"),
                   ("timer.Stop();", "timer.Stop(); var cpu = PageCpu.Report();"),
                   ("allocated, costs });", "allocated, cpu });"),
                   ("async Task Measure(", "bool fine = false;\nasync Task Measure("),
                   ("results.Clear();", 'results.Clear(); fine = (step % 2 == 1) == args[2].StartsWith("flat");'))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
        enable_typed_pages(folder, True)
        runs = []
        for shape in ("flat", "skew"):
            session.condition = shape
            with worker(session, port, folder, shape + "cpu", True) as process:
                for step in range(5):
                    print("run", file=process.stdin, flush=True)
                    sample, = json.loads(response(process, shape))
                    if sample["mode"] != "rebuild" or sample["roots"] != 100000:
                        raise ValueError("Unexpected sample")
                    runs.append(dict(shape=shape, step=step, **sample))
                    print(shape, step, sample["cpu"], flush=True)
                if process.wait(timeout=30):
                    raise ValueError("Scorer exited unsuccessfully")
        paths = ("page_cpu.py", "PageCpu.cs", "page-positions.json", "reference_scale.py", "child_latency.py")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    profile(args.output.resolve(), args.sdk.resolve())
