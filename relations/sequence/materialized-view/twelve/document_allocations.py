"""Measure synchronous document packing and full verified operations on three Linux workers."""
import argparse
from pathlib import Path
import shutil

from client_costs import stage
from fanout_profile import allocations, conventional, substitute
from retirement import HERE, capture, containers, pilot, read_json, run, schedule, sha, verification_run
from store_refresh import SDK, UPDATED, adapter_project


def meters(folder):
    """Install the process phase meter and the exact thread counter for synchronous packing."""
    allocations(folder / "LinuxPhases.cs")
    shutil.copy(HERE / "DocumentProbe.cs", folder)


def sdk_probe(root):
    """Use identical SQL and explicit text array parameters for the raw UTF-8 trial."""
    relations = root / "src/Cohesive.Relations"
    shutil.copy(HERE / "LinuxPhases.cs", relations)
    meters(relations)
    substitute(relations / "Authoring/RootedPage.cs",
               ("var types = readers.Keys", 'LinuxPhases.Enter("requests"); var types = readers.Keys'),
               ("var admissions = await", 'LinuxPhases.Enter("source"); var admissions = await'),
               ("admissions[i][j](sources);", '''LinuxPhases.Enter("admit");
                    admissions[i][j](sources);
                    LinuxPhases.Enter("attach");'''),
               ("pending.Remove(items[j].Edge);", 'pending.Remove(items[j].Edge); LinuxPhases.Enter("requests");'),
               ("var prepared = sources.PrepareEvaluation(Definition);", '''LinuxPhases.Enter("validate");
        var prepared = sources.PrepareEvaluation(Definition);
        LinuxPhases.Enter("projection");'''),
               ("var evaluator = prepared.Bind();", 'LinuxPhases.Enter("fallback"); var evaluator = prepared.Bind();'))
    adapter = root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs"
    substitute(adapter,
               ("// Read the cursor and root", 'LinuxPhases.Enter("source"); // Read the cursor and root'),
               ("var roots = new List<TRoot>(ids.Length);", 'LinuxPhases.Enter("source"); var roots = new List<TRoot>(ids.Length);'),
               ("var page = await relation.ReadPageAsync", 'LinuxPhases.Enter("roots"); var page = await relation.ReadPageAsync'),
               ("var present = page.RootIds", 'LinuxPhases.Enter("identities"); var present = page.RootIds'),
               ("await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct);", '''LinuxPhases.Enter("write");
        await Persist(generation, ids, mode, present, bodies, page.Dependencies, ct);
        LinuxPhases.Enter("control");'''),
               ("var roots = present.ToArray();", """DocumentProbe.Begin();
        var roots = present.ToArray();
        object values;
        if (DocumentProbe.Utf8)
            values = DocumentProbe.Encode(roots, bodies);
        else
        {"""),
               ('documents[i] = json == "null" ? null : json;', '''documents[i] = json == "null" ? null : json;
                DocumentProbe.Payload += json.Length;'''),
               ("// Only a new source-only generation scans", """values = documents;
        }
        DocumentProbe.End(roots.Length);
        // Only a new source-only generation scans"""),
               ('Add(batch, $"""\n            insert into {store}.{Documents}', '''var command = Add(batch, $"""
            insert into {store}.{Documents}'''),
               ('""", generation, roots, documents);', '''""", generation, roots);
        if (DocumentProbe.Utf8)
            command.Parameters.AddWithValue(NpgsqlTypes.NpgsqlDbType.Array | NpgsqlTypes.NpgsqlDbType.Text, values);
        else
            command.Parameters.AddWithValue(values);'''))


def prepare(output, builds, clients, sdk, baseline):
    """Check original binaries, then install measured copies in otherwise unchanged hosts."""
    stage(output, builds, clients, baseline["hosts"])
    adapter_project(output, sdk, SDK)
    root = output / SDK
    targets = output / "targets.tar"
    run("git", "archive", "-o", targets, SDK, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", targets, "-C", root)
    sdk_probe(root)
    manifests = {}
    for arm, variant in (("conventional", "Conventional"), ("compiled", "Cohesive")):
        folder = output / ("build-" + arm)
        if arm == "compiled":
            original = read_json(HERE / "retirement.json")["conditions"]["revision"]
            substitute(folder / "LoadSearch.csproj", (str(builds / folder.name / original), str(root)))
        else:
            conventional(folder)
            meters(folder / "scorer")
            substitute(folder / "references/Conventional.cs",
                       ("const string roots =", 'LinuxPhases.Enter("source"); const string roots ='),
                       ('LinuxPhases.Enter("pack");', 'DocumentProbe.Begin();'),
                       ('var json = JsonSerializer.Serialize(documents);', '''var json = JsonSerializer.Serialize(documents);
        DocumentProbe.Payload += json.Length;
        DocumentProbe.End(documents.Length);'''),
                       ("scope, json).ExecuteNonQueryAsync();",
                        'scope, json).ExecuteNonQueryAsync(); LinuxPhases.Enter("control");'))
        program = folder / "scorer/Program.cs"
        substitute(program,
                   ('int builds = args[2].StartsWith("skew") ? 1 : 5;', 'int builds = 5;'),
                   ('int cycles = builds == 1 ? 0 : 52;', '''int cycles = 12;
DocumentProbe.Utf8 = args[2].EndsWith("compiled", StringComparison.Ordinal);'''),
                   ("var timer = Stopwatch.StartNew();", "DocumentProbe.Reset(); LinuxPhases.Start(); var timer = Stopwatch.StartNew();"),
                   ("timer.Stop();", "timer.Stop(); var phases = LinuxPhases.Finish();"),
                   ("items, costs });", "items, phases, packing = DocumentProbe.Result(), costs });"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        target = output / arm
        for name in ("LoadSearch.dll", *UPDATED):
            if (target / name).exists():
                shutil.copy(folder / "bin/Release/net10.0" / name, target)
        manifests[arm] = {p.name: sha(p) for p in sorted(target.iterdir())}
    shutil.copytree(output / "compiled", output / "cohesive")
    return manifests


def measure(output, builds, clients, sdk, reverse):
    """Retain the published full schedule and compare payload lengths at every matched position."""
    prior = read_json(HERE / "store-refresh.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    statements.extend(baseline["writes"])
    aliases = [q.replace("cohesive_root_documents", "cohesive_root_source_documents") for q in statements]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "documentalloc", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, sdk, baseline)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            runs = schedule(client, session, statements + aliases, reverse)
        payloads = {}
        for row in runs:
            for index, sample in enumerate(row["samples"]):
                packing = sample["packing"]
                if (packing["Rows"] != sample["roots"] or packing["Utf8"] != (row["arm"] == "compiled")
                        or "fallback" in sample["phases"]):
                    raise ValueError("Unexpected transport, row count or fallback")
                if row["arm"] != "conventional":
                    key = row["shape"], row["step"], index
                    if payloads.setdefault(key, packing["Payload"]) != packing["Payload"]:
                        raise ValueError("Unequal SDK payloads")
                # Preserve calls and rows while dropping per-statement timing from this allocation profile.
                sample["traffic"] = sorted((c["statement"] % len(statements), c["calls"], c["rows"])
                                           for c in sample.pop("costs"))
        paths = ("document_allocations.py", "DocumentProbe.cs", "LinuxPhases.cs", "client_costs.py",
                 "fanout_profile.py", "linux_phases.py", "retirement.py", "linux_spin.py", "store-refresh.json",
                 "retirement.json", "retirement-allocations.json", "current-overlap.json", "store_refresh.py")
        session.report(dict(revision=SDK, reverse=reverse, hosts=hosts, runs=runs,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve(), args.reverse)
