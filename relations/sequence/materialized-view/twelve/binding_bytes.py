"""Measure synchronous page allocations and corroborate their sites with separate EventPipe groups."""
import argparse
from pathlib import Path
import shutil

from client_costs import PROGRAM
from indexed_sources import adapter_project
from retirement_allocations import (BUILDS, HERE, MARKERS, containers, pilot, read_json, record, run,
                                    sha, substitute, verification_run)


def scope(name, expression):
    """Wrap one complete statement with a stack-only synchronous counter."""
    return expression, f'using (new BindingBytes.Scope("{name}")) {{ {expression} }}'


def span(name, first, after):
    """Bracket a block without changing local variable visibility or crossing an await."""
    return ((first, f'var {name}Meter = new BindingBytes.Scope("{name}");\n        {first}'),
            (after, f'{name}Meter.Dispose();\n        {after}'))


def instrument(root):
    """Measure parent regions and selected nested allocations in the disposable SDK."""
    folder = root / "src/Cohesive.Relations"
    shutil.copy(HERE / "BindingBytes.cs", folder)
    author = folder / "Authoring"
    substitute(author / "RootedPage.cs",
               *span("roots", "var sources = new RelationQueryInMemorySources(Plan", "var inputs = new Dictionary<ValueBindingId, PageInput>"),
               *span("setup", "var inputs = new Dictionary<ValueBindingId, PageInput>", "while (pending.Count > 0)"),
               *span("ready", "var groups = pending.Where", "var admissions = await"),
               scope("admission", "admissions[i][j](sources);"),
               scope("attach", "Attach(items[j].Edge, items[j].Requests);"),
               ("var retain = retainDependency?.Invoke", '''using var prepareMeter = new BindingBytes.Scope("prepare");
            var retain = retainDependency?.Invoke'''),
               *span("requests", "var requests = new Dictionary<string, PageOwners>", "return (edge, new(types[edge.ResultShape], requests.Keys.Order"),
               *span("capacity", "var requests = new Dictionary<string, PageOwners>", "for (var i = 0; i < parents.Rows.Length; i++)"),
               *span("owners", "var owners = needsOwners ?", "for (var i = 0; i < rows.Length; i++)"),
               *span("validation", "var prepared = sources.PrepareEvaluation(Definition);", "// Reuse the admitted page on fallback."))
    substitute(folder / "Execution/RootedInputAdmission.cs",
               ("reader.Project(value, scratch, 0);", '''using var scalarMeter = new BindingBytes.Scope("scalarRows");
                reader.Project(value, scratch, 0);'''))
    substitute(folder / "Execution/RelationQueryInMemorySources.cs",
               ("keys = pageIdentities ??", '''using var keysMeter = new BindingBytes.Scope("identitySet");
            keys = pageIdentities ??'''))
    substitute(author / "IndependentCollections.cs",
               ("var roots = inputs[parent.Start].Rows.Materialize();", '''using var projectionMeter = new BindingBytes.Scope("projection");
            var roots = inputs[parent.Start].Rows.Materialize();'''),
               *span("grouping", "var byOwner = children.Select", "// All slots of the current branch"))
    substitute(author / "TypedPageProbe.cs",
               *span("indexes", "var indexes = new ForwardIndex[targets.Length];", "var documents = new TResult[roots.Length];"),
               *span("scratch", "var documents = new TResult[roots.Length];", "foreach (var row in roots.OrderBy"),
               scope("childRecords", "items.Add((input.Id, rank, child.Factory.Create(slots, arrays)));"),
               scope("rootRecords", "documents[position++] = (TResult)root.Create(fields, arrays);"),
               *span("arrays", "var array = (object[])Array.CreateInstance", "arrays[i] = array;"))


def sort_keys(root):
    """Sort private copies of distinct dictionary and set keys with the original ordinal comparer."""
    page = root / "src/Cohesive.Relations/Authoring/RootedPage.cs"
    substitute(page,
               ("var types = readers.Keys", """static string[] Sorted(string[] keys)
        {
            Array.Sort(keys, StringComparer.Ordinal);
            return keys;
        }
        var types = readers.Keys"""),
               ("identities.Order(StringComparer.Ordinal).ToArray()", "Sorted(identities.ToArray())"),
               ("requests.Keys.Order(StringComparer.Ordinal).ToArray()", "Sorted(requests.Keys.ToArray())"))


def prepare(output, builds, clients, sdk, baseline, sort):
    """Keep production runtime files except for the marked verifier and metered Relations library."""
    revision = baseline["revision"]
    adapter_project(output, sdk, revision)
    root = output / revision
    targets = output / "targets.tar"
    run("git", "archive", "-o", targets, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", targets, "-C", root)
    instrument(root)
    if sort:
        sort_keys(root)
    folder = output / "compiled"
    shutil.copytree(builds / "build-compiled/cohesive", folder, ignore=shutil.ignore_patterns("bin", "obj"))
    program = folder / "scorer/Program.cs"
    binding = folder / "references/Cohesive.cs"
    expected = read_json(HERE / "retirement-allocations.json")["conditions"]["hosts"]["compiled"]
    if sha(program) != PROGRAM["compiled"] or sha(binding) != expected["references/Cohesive.cs"]:
        raise ValueError("Unexpected measurement host")
    original = read_json(HERE / "retirement.json")["conditions"]["revision"]
    substitute(folder / "LoadSearch.csproj", (str(builds / "build-compiled" / original), str(root)))
    substitute(program, ("builds = 5, cycles = 12", f"builds = {BUILDS}, cycles = 12"),
               ("var timer = Stopwatch.StartNew();", "BindingBytes.Reset(); Window.Log.Begin(); var timer = Stopwatch.StartNew();"),
               ("timer.Stop();", "timer.Stop(); Window.Log.End();"),
               ("ms = timer.Elapsed.TotalMilliseconds, allocated, userMs, kernelMs, costs",
                "allocated, regions = BindingBytes.Snapshot()"))
    program.write_text(program.read_text() + MARKERS)
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    target = folder / "bin/Release/net10.0"
    for name, digest in baseline["hosts"]["compiled"].items():
        if name in ("LoadSearch.dll", "Cohesive.Relations.dll"):
            continue
        path = clients / "compiled" / name
        if sha(path) != digest:
            raise ValueError(f"Unexpected host dependency {name}")
        shutil.copy(path, target)
    return {name: sha(target / name) for name in baseline["hosts"]["compiled"]}


def measure(output, builds, clients, sdk, sort):
    """Trace warm flat and skewed replacements and changes on the qualified Linux images."""
    prior = read_json(HERE / "utf8-refresh.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "bindingbytes", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, builds, clients, sdk, baseline, sort)
        run("dotnet", "build", "allocations", "-c", "Release", "-p:NuGetAudit=false", cwd=HERE)
        reader = HERE / "allocations/bin/Release/net10.0/Allocations.dll"
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database images")
            runs = [record(session, client, "compiled", shape, reader) for shape in ("flat", "skew")]
        paths = ("binding_bytes.py", "BindingBytes.cs", "retirement_allocations.py", "allocations.py",
                 "allocations/Program.cs", "allocations/Allocations.csproj", "linux_spin.py", "client_costs.py",
                 "retirement.json", "retirement-allocations.json", "utf8-refresh.json", "indexed_sources.py")
        session.report(dict(revision=baseline["revision"], sort=sort, hosts=hosts, linuxImageId=baseline["linuxImageId"],
                            mongoImageId=image, runs=runs, inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--sort-keys", action="store_true", help="Sort a fresh key array in place per request")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk.resolve(), args.sort_keys)
