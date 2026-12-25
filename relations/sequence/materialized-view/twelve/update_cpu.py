"""Profile synchronous admission and compiled projection on verified flat facility updates."""
import argparse
import json
from pathlib import Path
import shutil

from client_costs import PROGRAM
from indexed_sources import adapter_project
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run


def instrument(relations, fine):
    """Bracket page work on Linux thread clocks without spanning parallel provider awaits."""
    meter = relations / "PageCpu.cs"
    shutil.copy(HERE / meter.name, meter)
    substitute(meter,
               ('''[DllImport("libSystem.B.dylib")]
    static extern ulong clock_gettime_nsec_np(int clock);''', '''[DllImport("libc")]
    static extern int clock_gettime(int clock, out StampParts value);
    struct StampParts { public long Seconds, Nanoseconds; }
    static ulong ThreadTime()
    {
        if (clock_gettime(3, out var value) != 0) throw new InvalidOperationException("Thread clock");
        return checked((ulong)(value.Seconds * 1_000_000_000 + value.Nanoseconds));
    }'''),
               ("clock_gettime_nsec_np(16); // Darwin CLOCK_THREAD_CPUTIME_ID", "ThreadTime();"),
               ("clock_gettime_nsec_np(16) - start", "ThreadTime() - start"))
    substitute(relations / "Authoring/RootedPage.cs",
               ("var sources = new RelationQueryInMemorySources(Plan,", "PageCpu.Begin(); var sources = new RelationQueryInMemorySources(Plan,"),
               ("while (pending.Count > 0)", 'PageCpu.End("roots"); while (pending.Count > 0)'),
               ("var groups = pending.Where", "PageCpu.Begin(); var groups = pending.Where"),
               ("var admissions = await", 'PageCpu.End("requests"); var admissions = await'),
               ("admissions[i][j](sources);", 'PageCpu.Begin(); admissions[i][j](sources); PageCpu.End("admit");'),
               ("Attach(items[j].Edge, items[j].Requests);",
                'PageCpu.Begin(); Attach(items[j].Edge, items[j].Requests); PageCpu.End("attach");'),
               ("var prepared = sources.PrepareEvaluation(Definition);",
                "PageCpu.Begin(); var prepared = sources.PrepareEvaluation(Definition);"))
    substitute(relations / "Authoring/IndependentCollections.cs",
               ("var byOwner = children.Select", 'PageCpu.End("prepare"); PageCpu.Begin(); var byOwner = children.Select'))
    typed = relations / "Authoring/TypedPageProbe.cs"
    substitute(typed,
               ("var indexes = new ForwardIndex", 'PageCpu.End("group"); PageCpu.Begin(); var indexes = new ForwardIndex'),
               ("var documents = new TResult", 'PageCpu.End("indexes"); PageCpu.Begin(); var documents = new TResult'),
               ("return documents;", 'PageCpu.End("materialize"); return documents;'))
    if fine:
        details(relations, typed)


def details(relations, typed):
    """Add nested elapsed probes only to a second binary. Include empty intervals for timer cost."""
    substitute(relations / "Execution/RootedInputAdmission.cs",
               ("reader.Project(value, scratch, 0);", """PageCpu.Record("empty", PageCpu.Stamp());
                var mark = PageCpu.Stamp();
                reader.Project(value, scratch, 0);
                PageCpu.Record("convert", mark);
                mark = PageCpu.Stamp();"""),
               ("reader.Admission.ValidateRow(scratch, 0);", """reader.Admission.ValidateRow(scratch, 0);
                PageCpu.Record("validate", mark);
                mark = PageCpu.Stamp();"""),
               ("return buffer.Append(scratch);", """var result = buffer.Append(scratch);
                PageCpu.Record("store", mark);
                return result;"""))
    substitute(relations / "Execution/RelationQueryInMemorySources.cs",
               ("string id;\n            if (rowKey", "var mark = PageCpu.Stamp(); string id;\n            if (rowKey"),
               ("snapshot.Add(id, value);", 'snapshot.Add(id, value); PageCpu.Record("identity", mark);'))
    substitute(relations / "Authoring/RootedPage.cs",
               ("var parents = inputs[edge.From];", "var tick = PageCpu.Stamp(); var parents = inputs[edge.From];"),
               ("return (edge, new(types[edge.ResultShape], requests.Keys.Order(StringComparer.Ordinal).ToArray()), requests);",
                """PageCpu.Record("forwardFill", tick);
            tick = PageCpu.Stamp();
            var sorted = requests.Keys.Order(StringComparer.Ordinal).ToArray();
            PageCpu.Record("forwardSort", tick);
            return (edge, new(types[edge.ResultShape], sorted), requests);"""))
    substitute(typed,
               ("if (!root.Read(row.Value", "var mark = PageCpu.Stamp(); if (!root.Read(row.Value"),
               ("slots.AsSpan(0, fields.Length).CopyTo(fields);",
                'slots.AsSpan(0, fields.Length).CopyTo(fields); PageCpu.Record("rootRead", mark);'),
               ("if (!child.Factory.Read(input.Value", "mark = PageCpu.Stamp(); if (!child.Factory.Read(input.Value"),
               ("var rank = child.Rank", 'PageCpu.Record("childRead", mark); mark = PageCpu.Stamp(); var rank = child.Rank'),
               ("items.Add((input.Id, rank, child.Factory.Create(slots, arrays)));",
                'items.Add((input.Id, rank, child.Factory.Create(slots, arrays))); PageCpu.Record("childCreate", mark);'),
               ("items.Sort(static", "mark = PageCpu.Stamp(); items.Sort(static"),
               ("arrays[i] = array;", 'arrays[i] = array; PageCpu.Record("sortAndArray", mark);'),
               ("documents[position++] = (TResult)root.Create(fields, arrays);",
                'mark = PageCpu.Stamp(); documents[position++] = (TResult)root.Create(fields, arrays); PageCpu.Record("rootCreate", mark);'))


def stage(output, builds, clients, sdk, arm, baseline):
    """Rebuild only the probe and relations library in an isolated copy of the original workload."""
    target = output / arm
    target.mkdir()
    revision = baseline["revision"]
    adapter_project(target, sdk, revision)
    archive = target / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    root = target / revision
    run("tar", "-xf", archive, "-C", root)
    instrument(root / "src/Cohesive.Relations", arm == "fine")
    parent = builds / "build-compiled"
    folder = target / "work"
    shutil.copytree(parent / "cohesive", folder, ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
    old = read_json(HERE / "retirement.json")["conditions"]["revision"]
    substitute(folder / "LoadSearch.csproj", (str(parent / old), str(root)))
    program = folder / "scorer/Program.cs"
    reference = "references/Cohesive.cs"
    expected = read_json(HERE / "retirement-allocations.json")["conditions"]["hosts"]["compiled"][reference]
    if sha(folder / reference) != expected or sha(program) != PROGRAM["compiled"]:
        raise ValueError("Changed workload")
    substitute(program, ("builds = 5, cycles = 12", "builds = 1, cycles = 52"),
               ("long start = GC.", f'PageCpu.Reset({str(arm == "fine").lower()}); long start = GC.'),
               ("timer.Stop();", "timer.Stop(); var counters = PageCpu.Report();"),
               ("allocated, userMs, kernelMs, costs", "counters"))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    for file, digest in baseline["hosts"]["compiled"].items():
        source = clients / "compiled" / file
        if sha(source) != digest:
            raise ValueError(f"Changed dependency {file}")
        shutil.copy(source, target)
    files = ("LoadSearch.dll", "Cohesive.Relations.dll")
    for file in files:
        shutil.copy(folder / "bin/Release/net10.0" / file, target)
    return {file: sha(target / file) for file in files}


def measure(output, builds, clients, sdk):
    """Mirror the probe order on independent stores, keeping all three 200-root observations per cycle."""
    prior = read_json(HERE / "page-collections.json")
    baseline = prior["conditions"]
    expected = [(s["mode"], s["roots"]) for r in baseline["runs"]
                if r["shape"] == "flat" and r["arm"] == "compiled" and r["step"] == 5 for s in r["samples"]]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "updatecpu", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = {arm: stage(output, builds, clients, sdk, arm, baseline) for arm in ("coarse", "fine")}
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for i, arm in enumerate(("coarse", "fine", "fine", "coarse")):
                name = f"flatcpu{i}"
                session.condition = name
                with worker(client, session, "27017", output / arm, name, True) as process:
                    samples = []
                    for step in range(53):
                        print("run", file=process.stdin, flush=True)
                        rows = json.loads(response(process, name))
                        if [(s["mode"], s["roots"]) for s in rows] != (expected if step else [("rebuild", 100000)]):
                            raise pilot.VerdictError(name, "Changed workload")
                        samples.extend(s for s in rows if s["roots"] == 200)
                    if process.wait(timeout=30):
                        raise ValueError("Verifier failed")
                    runs.append(dict(arm=arm, samples=samples))
                    print(name, arm, len(samples), flush=True)
        paths = ("update_cpu.py", "PageCpu.cs", "client_costs.py", "page-collections.json",
                 "retirement-allocations.json", "retirement.json", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], hosts=hosts,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve())
