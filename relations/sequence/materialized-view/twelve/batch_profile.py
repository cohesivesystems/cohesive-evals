"""Attribute batch costs with phase counters and independently sampled Linux allocation stacks."""
import argparse
import json
from pathlib import Path
import shutil

from allocations import MARKERS
from batch_lookup import ADAPTER, ARMS, LENGTH, archive
from batch_sizes import build
from linux_phases import cohesive
from linux_spin import command, containers
from retirement import HERE, capture, pilot, read_json, run, sha, substitute, verification_run

SCHEDULE = [(32, 1), (32, 2)] + [(size, owners) for size in (16, 32, 48, 64)
                                  for owners in (1, 2) for _ in range(2)]


def meter(path):
    """Extend the sequential process clock with precise process-wide allocation deltas."""
    substitute(path,
               ("long Wall, int Calls", "long Wall, long Bytes, int Calls"),
               ("long cpu, wall;", "long cpu, wall, bytes;"),
               ("cpu = Now();", "bytes = GC.GetTotalAllocatedBytes(true); cpu = Now();"),
               ('if (phase == null) throw new InvalidOperationException("No active rebuild");',
                "if (phase == null) return;"),
               ("var current = Now();", "var allocated = GC.GetTotalAllocatedBytes(true); var current = Now();"),
               ("old.Calls + 1);", "old.Bytes + allocated - bytes, old.Calls + 1); bytes = allocated;"),
               ("calls = t.Value.Calls", "bytes = t.Value.Bytes, calls = t.Value.Calls"))


def mark_sdk(root):
    """Separate key admission, gate, reverse paging and root fetch from existing page phases."""
    cohesive(root)
    meter(root / "src/Cohesive.Relations/LinuxPhases.cs")
    path = root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs"
    substitute(path,
               ("var keys = batch is null", 'LinuxPhases.Enter("keys"); var keys = batch is null'),
               ("await using var current = new NpgsqlBatch", 'LinuxPhases.Enter("state"); await using var current = new NpgsqlBatch'),
               ("var direct = sourceQueries.GetValueOrDefault(input);",
                'LinuxPhases.Enter("reverse"); var direct = sourceQueries.GetValueOrDefault(input);'),
               ("var roots = await ReadOwners(ids, ct);", 'LinuxPhases.Enter("root"); var roots = await ReadOwners(ids, ct);'),
               ("var page = await relation.ReadPageAsync", 'LinuxPhases.Enter("binding"); var page = await relation.ReadPageAsync'),
               ("await Replace(generation, ids, mode, ct);",
                'await Replace(generation, ids, mode, ct); LinuxPhases.Enter("reverse");'),
               ("var count = await ApplyCore(transaction, null, null, batch, ct);",
                'var count = await ApplyCore(transaction, null, null, batch, ct); LinuxPhases.Enter("commit");'))


def mark_conventional(folder):
    """Keep deferred projection in serialization and bracket both document commands as writes."""
    path = folder / "scorer/LinuxPhases.cs"
    shutil.copy(HERE / "LinuxPhases.cs", path)
    meter(path)
    substitute(folder / "references/Conventional.cs",
               ("var scope = await Published();\n        var owners = new HashSet",
                'LinuxPhases.Enter("state"); var scope = await Published();\n        LinuxPhases.Enter("keys"); var owners = new HashSet'),
               ("const string roots =", 'LinuxPhases.Enter("root"); const string roots ='),
               ("var owners = loads.Select", 'LinuxPhases.Enter("source"); var owners = loads.Select'),
               ("var visits = stops.ToLookup", 'LinuxPhases.Enter("projection"); var visits = stops.ToLookup'),
               ('await Command("delete from documents', 'LinuxPhases.Enter("write"); await Command("delete from documents'),
               ('await Command("""\n            insert into documents', '''LinuxPhases.Enter("pack");
        var json = JsonSerializer.Serialize(documents);
        LinuxPhases.Enter("write");
        await Command("""
            insert into documents'''),
               ("scope, JsonSerializer.Serialize(documents)", "scope, json"),
               ("await tx.CommitAsync();", 'LinuxPhases.Enter("commit"); await tx.CommitAsync();'))


def prepare(output, builds, clients, sdk_run, sdk, baseline):
    """Instrument disposable copies only, reusing the size experiment's build and runtime checks."""
    hosts = build(output, builds, clients, sdk_run, baseline)
    root, _ = archive(output, sdk)
    mark_sdk(root)
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        if arm == "conventional":
            mark_conventional(folder)
        else:
            substitute(folder / "LoadSearch.csproj", (str(sdk_run / root.name), str(root)))
        program = folder / "scorer/Program.cs"
        substitute(program,
                   ("long bytes = GC.GetTotalAllocatedBytes(true);", """await Exec("select pg_stat_statements_reset()");
    bool trace = fields[4] == "trace";
    if (trace) Window.Log.Begin(); else LinuxPhases.Start();
    long bytes = GC.GetTotalAllocatedBytes(true);"""),
                   ("finishes[j] = timer.Elapsed.TotalMilliseconds;", """finishes[j] = timer.Elapsed.TotalMilliseconds;
        LinuxPhases.Enter("control");"""),
                   ("await Check(length / perRoot, batch / perRoot);", """if (trace) Window.Log.End();
    var phases = trace ? null : LinuxPhases.Finish();
    var costs = await RebuildCosts.Read(sql);
    await Check(length / perRoot, batch / perRoot);"""),
                   ("new { starts, finishes, allocated }", "new { elapsed = finishes[^1], allocated, phases, costs }"))
        program.write_text(program.read_text() + MARKERS)
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        for name in ("LoadSearch.dll", "Cohesive.Relations.dll", ADAPTER):
            target = output / arm / name
            if target.exists():
                shutil.copy(folder / "bin/Release/net10.0" / name, target)
                hosts[arm][name] = sha(target)
    return hosts


def collect(session, client, arm, shape, trace):
    """Verify every stream and return counters or EventPipe groups without retaining raw SQL."""
    name = shape + arm + ("trace" if trace else "meter")
    session.condition = name
    cmd = command(client, session, arm, name)
    remote = "/tmp/" + name + ".nettrace"
    if trace:
        cmd[2:2] = ["-e", "DOTNET_EnableEventPipe=1", "-e", "DOTNET_EventPipeOutputPath=" + remote,
                    "-e", "DOTNET_EventPipeConfig=Microsoft-Windows-DotNETRuntime:1:5,LoadSearch-Allocation:FFFFFFFFFFFFFFFF:4"]
    mode = "trace" if trace else "meter"
    requests = ["run", *(f"{size} {per} 0 {LENGTH} {mode}" for size, per in SCHEDULE), "stop"]
    lines = capture(*cmd, input="\n".join(requests) + "\n", timeout=480).splitlines()
    if lines[:2] != ["ready", "on/on"] or len(lines) != len(SCHEDULE) + 2:
        raise pilot.VerdictError(name, "Missing verified streams")
    samples = []
    labels = []
    for i, ((size, per), line) in enumerate(zip(SCHEDULE, lines[2:], strict=True)):
        sample = json.loads(line)
        costs = sample.pop("costs")
        reverse = [c for c in costs if c["query"].lower().startswith("select distinct r.")]
        label = "warmup" if i < 2 else f"{size}x{per}"
        labels.append(label)
        if not trace:
            sample.update(sqlMs=sum(c["execMs"] for c in costs), calls=sum(c["calls"] for c in costs),
                          reverseCalls=sum(c["calls"] for c in reverse), reverseMs=sum(c["execMs"] for c in reverse))
        else:
            sample = dict(allocated=sample["allocated"])
        samples.append(dict(label=label, **sample))
    record = dict(arm=arm, shape=shape, samples=samples)
    if trace:
        path = session.output / (name + ".nettrace")
        capture("docker", "cp", client + ":" + remote, path)
        analyzer = HERE / "allocations/bin/Release/net10.0/Allocations.dll"
        result = json.loads(capture("dotnet", analyzer, path, ",".join(labels), timeout=300))
        result["operations"].pop("warmup")
        record.update(result)
    print(name, flush=True)
    return record


def measure(output, builds, clients, sdk_run, sdk):
    """Repeat phase counters on both shapes, then sample stacks separately on flat data."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "batchprofile", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, sdk_run, sdk, baseline)
        run("dotnet", "build", "allocations", "-c", "Release", "-p:NuGetAudit=false", cwd=HERE)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [collect(session, client, arm, shape, False) for shape in ("flat", "skew")
                    for arm in (ARMS if shape == "flat" else ARMS[::-1])]
            traces = [collect(session, client, arm, "flat", True) for arm in ARMS]
        paths = ("batch_profile.py", "batch_lookup.py", "batch_sizes.py", "BatchSizes.cs", "sdk-batches.json",
                 "optimized-pages.json", "linux_phases.py", "LinuxPhases.cs", "allocations.py",
                 "allocations/Program.cs", "allocations/Allocations.csproj", "client_costs.py", "linux_spin.py")
        session.report(dict(hosts=hosts, length=LENGTH, inputs={p: sha(HERE / p) for p in paths},
                            runs=runs, traces=traces))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk_run", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk_run.resolve(), args.sdk.resolve())
