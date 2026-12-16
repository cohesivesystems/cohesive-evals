"""Compare page-local request reuse and snapshot capacity, with separate projection timing."""
import argparse
import json
from pathlib import Path
import shutil

from client_costs import summarize
from fanout_profile import (HERE, capture, containers, instrument, pilot, read_json, run, sha,
                            substitute, verification_run)
from skew_tail import BUILDS, admit, idle, response, ticks, worker

TRIALS = ("control", "reuse", "larger", "both", "detail")
ROUNDS = 10


def binding(relations):
    """Recycle only fully consumed maps within a page and bound scalar arrays to 64 KiB payload."""
    substitute(relations / "Authoring/RootedPage.cs",
               ("var types = readers.Keys", """var free = FanoutProbe.Reuse
            ? new Stack<Dictionary<string, PageOwners>>() : null;
        var types = readers.Keys"""),
               ("pending.Remove(items[j].Edge); LinuxPhases.Enter(\"requests\");", """pending.Remove(items[j].Edge); LinuxPhases.Enter("requests");
                    if (free is not null && items[j].Requests is { } finished)
                    {
                        finished.Clear();
                        free.Push(finished);
                    }"""),
               ("var requests = new Dictionary<string, PageOwners>(Math.Min(parents.Rows.Length, 128));",
                """var requests = free is not null && free.TryPop(out var reused)
                ? reused : new Dictionary<string, PageOwners>(Math.Min(parents.Rows.Length, 128));"""))
    substitute(relations / "Execution/RootedInputAdmission.cs",
               ("1024 / width", "(FanoutProbe.Larger ? 8192 : 1024) / width"))


def projection(relations):
    """Measure synchronous projection sections, including an empty bracket for clock overhead."""
    shutil.copy(HERE / "FanoutProbe.cs", relations)
    substitute(relations / "Authoring/IndependentCollections.cs",
               ("var byOwner = children.Select", "var grouping = FanoutProbe.Begin(); var byOwner = children.Select"),
               ("if (typed is not null)", "FanoutProbe.End(FanoutProbe.Part.Group, grouping); if (typed is not null)"))
    substitute(relations / "Authoring/TypedPageProbe.cs",
               ("foreach (var row in roots.OrderBy(r => r.Id, StringComparer.Ordinal))", """var order = FanoutProbe.Begin();
            foreach (var row in roots.OrderBy(r => r.Id, StringComparer.Ordinal))"""),
               ("if (!root.Read(row.Value", """if (position == 0) FanoutProbe.End(FanoutProbe.Part.RootOrder, order);
                var rootRead = FanoutProbe.Begin();
                if (!root.Read(row.Value"""),
               ("slots.AsSpan(0, fields.Length).CopyTo(fields);", """slots.AsSpan(0, fields.Length).CopyTo(fields);
                FanoutProbe.End(FanoutProbe.Part.ReadRoot, rootRead);"""),
               ("for (var index = positions.First(row.Id);", """var find = FanoutProbe.Begin();
                    var first = positions.First(row.Id);
                    FanoutProbe.End(FanoutProbe.Part.FindChildren, find);
                    for (var index = first;"""),
               ("var input = groups[i].Rows[index];", """FanoutProbe.End(FanoutProbe.Part.Empty, FanoutProbe.Begin());
                        var read = FanoutProbe.Begin();
                        var input = groups[i].Rows[index];"""),
               ("items.Add((input.Id, rank, child.Factory.Create(slots, arrays)));", """FanoutProbe.End(FanoutProbe.Part.ReadChild, read);
                        var make = FanoutProbe.Begin();
                        items.Add((input.Id, rank, child.Factory.Create(slots, arrays)));
                        FanoutProbe.End(FanoutProbe.Part.ChildDto, make);"""),
               ("items.Sort(static", "var sort = FanoutProbe.Begin(); items.Sort(static"),
               ("var array = (object[])Array.CreateInstance", """FanoutProbe.End(FanoutProbe.Part.Sort, sort);
                    var pack = FanoutProbe.Begin();
                    var array = (object[])Array.CreateInstance"""),
               ("arrays[i] = array;", "arrays[i] = array; FanoutProbe.End(FanoutProbe.Part.Array, pack);"),
               ("documents[position++] = (TResult)root.Create(fields, arrays);", """var dto = FanoutProbe.Begin();
                documents[position++] = (TResult)root.Create(fields, arrays);
                FanoutProbe.End(FanoutProbe.Part.RootDto, dto);"""))


def stage(output, builds, clients, sdk, baseline, cycles, probe):
    """Build a shared experimental worker from the verified profile with per-cycle switches."""
    instrument(output, builds, clients, sdk, baseline)
    relations = output / baseline["revision"] / "src/Cohesive.Relations"
    folder = output / "build-compiled"
    if probe == "guards":
        from guard_probe import guards
        guards(relations, folder)
    elif probe == "readers":
        from reader_probe import readers
        readers(relations)
    else:
        binding(relations)
        projection(relations)
    substitute(folder / "scorer/Program.cs",
               ("int cycles = 40;", f"int cycles = {cycles};"),
               ("LinuxPhases.Start();", "FanoutProbe.Reset(); LinuxPhases.Start();"),
               ("items, phases, costs", "items, phases, trial = FanoutProbe.Trial, detail = FanoutProbe.Report(), costs"),
               ('if (Console.ReadLine() != "run")', '''var fields = Console.ReadLine()!.Split(' ');
    FanoutProbe.Trial = int.Parse(fields[1]);
    if (fields[0] != "run")'''),
               ("pageIndex = cycle % width;", "pageIndex = int.Parse(fields[2]);"),
               ('if (args[2].StartsWith("skew1")) pageIndex = width - 1 - pageIndex;', ""))
    run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=Cohesive", cwd=folder)
    hashes = {}
    for name in ("LoadSearch.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"):
        path = output / "compiled" / name
        shutil.copy(folder / "bin/Release/net10.0" / name, path)
        hashes[name] = sha(path)
    return hashes


def schedule(trials, rounds):
    """Rotate all size/variant positions once per batch and mirror their order."""
    variants = [(trial, index) for trial in range(len(trials)) for index in range(2)]
    for rotation in range(rounds):
        offset = rotation % len(variants)
        yield from variants[offset:] + variants[:offset]


def measure(output, builds, clients, sdk, probe="binding"):
    """Verify every operation and retain load readings, clocks and SQL counts for all trials."""
    trials, rounds, probes = {
        "binding": (TRIALS, ROUNDS, ("FanoutProbe.cs",)),
        "readers": (("control", "groups", "fields", "repeat"), 8, ("reader_probe.py", "ReaderProbe.cs")),
        "guards": (("control", "compiled"), 16, ("guard_probe.py", "GuardProbe.cs")),
    }[probe]
    prior = read_json(HERE / "fanout-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "fantrials", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = stage(output, builds, clients, sdk, baseline, rounds * len(trials) * 2, probe)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(2):
                name = f"skewtrial{batch}"
                order = list(schedule(trials, rounds))
                if batch:
                    order.reverse()
                with worker(client, session, "27017", output / "compiled", name, True) as process:
                    for step, (trial, index) in enumerate([(0, 0)] * BUILDS + order):
                        session.condition = f"{name}-{step}-{trials[trial]}"
                        windows = admit() if step >= BUILDS else []
                        start = ticks()
                        print("run", trial, index, file=process.stdin, flush=True)
                        samples = json.loads(response(process, session.condition))
                        available = idle(start, ticks())
                        size = 50 if step < BUILDS else (400, 800)[index]
                        for sample in samples:
                            if sample["page"] != size or sample["trial"] != trial or "fallback" in sample["phases"]:
                                raise pilot.VerdictError(session.condition, "Unexpected variant or fallback")
                            summarize(sample, statements)
                        runs.append(dict(batch=batch, step=step, variant=trials[trial],
                                         idle=available, windows=windows, samples=samples))
                        print(session.condition, size, available, round(samples[-1]["ms"], 2), flush=True)
                    if process.wait(timeout=30):
                        raise ValueError("Verifier failed")
        paths = ("fanout_trials.py", *probes, *read_json(HERE / "fanout-profile.json")["conditions"]["inputs"])
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=runs,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--readers", dest="probe", action="store_const", const="readers", help="Profile compiled reads")
    mode.add_argument("--guards", dest="probe", action="store_const", const="guards", help="Trial compiled output guards")
    parser.set_defaults(probe="binding")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve(), args.probe)
