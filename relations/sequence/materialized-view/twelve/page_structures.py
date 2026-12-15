"""Measure page-local collections in verified Load Search runs using disposable SDK copies."""
import argparse
import json
from pathlib import Path
import shutil

from page_setup import REVISION
from indexed_sources import adapter_project
from retirement_allocations import (BUILDS, CYCLES, HERE, capture, command, containers, enable_typed_pages,
                                    pilot, read_json, run, sha, substitute, verification_run)

ARMS = ("baseline", "trial")


def requests(page):
    """Use admitted root identities for direct inverse reads and omit unused terminal forward owner arrays."""
    substitute(page,
               ("PageOwners> Requests)", "PageOwners>? Requests)"),
               ("PageOwners> requests)\n        {", "PageOwners>? requests)\n        {"),
               ("var requests = new Dictionary<string, PageOwners>", """if (inverse && edge.From == contract.Sources[0].Binding && !retain)
            {
                cancellationToken.ThrowIfCancellationRequested();
                if (identities.Count > limits.Dependencies - dependencyCount)
                    throw new InvalidOperationException("Page dependency limit exceeded.");
                dependencyCount += identities.Count;
                RebuildMeter.Start();
                var keys = identities.Order(StringComparer.Ordinal).ToArray();
                RebuildMeter.Stop("inverseKeys");
                return (edge, new(types[edge.ResultShape], keys), null);
            }
            var requests = new Dictionary<string, PageOwners>"""),
               ("var owners = new PageOwners[rows.Length];", """bool needed = inverse;
            if (!needed)
                foreach (var child in pending)
                    if (child.From == edge.Result) { needed = true; break; }
            var owners = needed ? new PageOwners[rows.Length] : null;"""),
               ("if (key is null || !requests.TryGetValue(key, out var affected))", """PageOwners affected = new(key!);
                if (key is null || !(requests is null ? identities.Contains(key) : requests.TryGetValue(key, out affected)))"""),
               ("owners[i] = affected;", "if (owners is not null) owners[i] = affected;"))


def grouping(author):
    """Replace LINQ grouping and its enumerators with a per-collection chain of row positions."""
    shutil.copy(HERE / "ChildPositions.cs", author)
    substitute(author / "IndependentCollections.cs",
               ("""Enumerable.Range(0, input.Rows.Length)
                    .ToLookup(i => input.Owners(i).Single(), StringComparer.Ordinal)""", "new ChildPositions(input, roots.Length)"),
               ("foreach (var child in group.Positions[root.Id])",
                "for (var child = group.Positions.First(root.Id); child >= 0; child = group.Positions.Next(child))"))
    substitute(author / "TypedPageProbe.cs",
               ("ILookup<string, int> Positions", "ChildPositions Positions"),
               ("foreach (var index in groups[i].Positions[row.Id])",
                "for (var index = groups[i].Positions.First(row.Id); index >= 0; index = groups[i].Positions.Next(index))"))


def identities(page, binding):
    """Pre-size root IDs and clear one temporary uniqueness set between synchronous traversal admissions."""
    substitute(page, ("var identities = new HashSet<string>();",
                      "var identities = new HashSet<string>(roots is List<TRoot> listRoots ? Math.Min(listRoots.Count, 128) : 0);"))
    substitute(binding,
               ("internal bool CompactSnapshots", "HashSet<string>? scratch;\n    internal bool CompactSnapshots"),
               ("var keys = children is null ? new HashSet<string>(capacity, StringComparer.Ordinal) : null;", """var keys = children is not null ? null : CompactSnapshots
            ? scratch ??= new HashSet<string>(capacity, StringComparer.Ordinal)
            : new HashSet<string>(capacity, StringComparer.Ordinal);
        keys?.Clear();
        keys?.EnsureCapacity(capacity);"""))


def meters(relations, trial):
    """Meter non-overlapping synchronous regions only, outside provider calls and verifier work."""
    shutil.copy(HERE / "RebuildMeter.cs", relations)
    # Qualification can exit projection early for canonical fallback. Only the
    # direct-only measurement host calls Reset to enable these linear intervals.
    substitute(relations / "RebuildMeter.cs",
               ("public static void Reset() => Totals.Clear();", """static bool enabled;
    public static void Reset()
    {
        Totals.Clear();
        enabled = true;
    }"""),
               ("if (thread != 0)", "if (!enabled) return;\n        if (thread != 0)"),
               ("var bytes = GC.", "if (!enabled) return;\n        var bytes = GC."))
    author = relations / "Authoring"
    page = author / "RootedPage.cs"
    binding = relations / "Execution/RelationQueryInMemorySources.cs"
    if trial:
        requests(page)
        grouping(author)
        identities(page, binding)
    substitute(page,
               ("var identities = new HashSet", "RebuildMeter.Start(); var identities = new HashSet"),
               ("var capacity = roots switch", 'RebuildMeter.Stop("rootSet"); var capacity = roots switch'),
               ("if (!identities.Add(id))", "RebuildMeter.Start(); if (!identities.Add(id))"),
               ("rootRows.Add((id, row));", 'RebuildMeter.Stop("rootAdds"); rootRows.Add((id, row));'),
               ("var requests = new Dictionary", "RebuildMeter.Start(); var requests = new Dictionary"),
               ("for (var i = 0; i < parents.Rows.Length;", """RebuildMeter.Stop(inverse ? "inverseMap" : "forwardMap");
            RebuildMeter.Start();
            for (var i = 0; i < parents.Rows.Length;"""),
               ("return (edge, new(types[edge.ResultShape], requests.Keys.Order(StringComparer.Ordinal).ToArray()), requests);",
                """RebuildMeter.Stop(inverse ? "inverseFill" : "forwardFill");
            RebuildMeter.Start();
            var sorted = requests.Keys.Order(StringComparer.Ordinal).ToArray();
            RebuildMeter.Stop(inverse ? "inverseKeys" : "forwardKeys");
            return (edge, new(types[edge.ResultShape], sorted), requests);"""),
               ("var rows = sources.PageRows(edge.Input.Id);", "var rows = sources.PageRows(edge.Input.Id); RebuildMeter.Start();"),
               ("inputs.Add(edge.Result, new(rows, owners));",
                'RebuildMeter.Stop(inverse ? "inverseOwners" : "forwardOwners"); inputs.Add(edge.Result, new(rows, owners));'))
    substitute(binding,
               ("var keys = children is", "RebuildMeter.Start(); var keys = children is"),
               ("foreach (var row in rows)\n        {\n            if ((children?.Count",
                'RebuildMeter.Stop("idSet"); foreach (var row in rows)\n        {\n            if ((children?.Count'),
               ("if (!keys!.Add(id))", "RebuildMeter.Start(); if (!keys!.Add(id))"),
               ("snapshot.Add(id, value);", 'RebuildMeter.Stop("idAdds"); snapshot.Add(id, value);'))
    substitute(author / "IndependentCollections.cs",
               ("var byOwner = children.Select", "RebuildMeter.Start(); var byOwner = children.Select"),
               ("}).ToArray();\n            token.ThrowIfCancellationRequested();",
                '}).ToArray(); RebuildMeter.Stop("grouping");\n            token.ThrowIfCancellationRequested();'))
    substitute(author / "TypedPageProbe.cs",
               ("var indexes = new ForwardIndex", "RebuildMeter.Start(); var indexes = new ForwardIndex"),
               ("var documents = new TResult[roots.Length];",
                'RebuildMeter.Stop("forwardIndex"); RebuildMeter.Start(); var documents = new TResult[roots.Length];'),
               ("return documents;", 'RebuildMeter.Stop("materialize"); return documents;'))


def stage(output, builds, sdk, arm):
    """Archive the pinned SDK and rebuild the verified timing and qualification hosts for one arm."""
    folder = output / arm
    folder.mkdir()
    adapter = adapter_project(folder, sdk, REVISION)
    root = folder / REVISION
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, REVISION, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    meters(root / "src/Cohesive.Relations", arm == "trial")
    prior = read_json(HERE / "retirement-allocations.json")["conditions"]["hosts"]["compiled"]
    parent = builds / "build-compiled"
    for checks in (False, True):
        host = folder / ("checks" if checks else "work")
        source = parent / ("cohesive-checks" if checks else "cohesive")
        shutil.copytree(source, host, ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
        if sha(host / "references/Cohesive.cs") != prior["references/Cohesive.cs"]:
            raise ValueError("Changed binding")
        original = read_json(HERE / "retirement.json")["conditions"]["revision"]
        substitute(host / "LoadSearch.csproj", (str(parent / original), str(root)))
        if not checks:
            substitute(host / "scorer/Program.cs",
                       ("builds = 5, cycles = 12", f"builds = {BUILDS}, cycles = {CYCLES}"),
                       ("long start = GC.", "RebuildMeter.Reset(); long start = GC."),
                       ("ms = timer.Elapsed.TotalMilliseconds, allocated, userMs, kernelMs, costs",
                        "allocated, intervals = RebuildMeter.Read()"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=host)
        enable_typed_pages(host, not checks)


def measure(output, builds, sdk):
    """Require both controls, then compare per-operation counters on independent flat and skewed stores."""
    prior = read_json(HERE / "page-setup.json")
    baseline = prior["conditions"]
    if baseline["revision"] != REVISION:
        raise ValueError("Unexpected SDK revision")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "structures", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        for arm in ARMS:
            stage(output, builds, sdk, arm)
        runs = []
        cases = {}
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            for arm in ARMS:
                for mode in ("reference", "drop-type", "drop-move"):
                    key = "_" + mode.replace("-", "_")
                    session.condition = arm + key
                    cmd = command(client, session, arm + "/checks/bin/Release/net10.0", session.condition)
                    result = json.loads(capture(*cmd, mode))
                    if result != baseline["cases"]["compiled" + key]:
                        raise pilot.VerdictError(session.condition, str(result))
                    cases[session.condition] = result
                    print(session.condition, result, flush=True)
            for shape in ("flat", "skew"):
                for arm in ARMS if shape == "flat" else reversed(ARMS):
                    session.condition = shape + arm
                    cmd = command(client, session, arm + "/work/bin/Release/net10.0", session.condition)
                    lines = capture(*cmd, input="run\n" * (BUILDS + CYCLES), timeout=480).splitlines()
                    if lines.pop(0) != "ready":
                        raise ValueError("Missing verifier barrier")
                    samples = [s for line in lines for s in json.loads(line)]
                    for sample in samples:
                        for interval in sample["intervals"].values():
                            interval.pop("ms")
                    runs.append(dict(arm=arm, shape=shape, samples=samples))
                    print(session.condition, len(samples), flush=True)
        paths = ("page_structures.py", "ChildPositions.cs", "RebuildMeter.cs", "page-setup.json",
                 "retirement-allocations.json", "retirement.json", "linux_spin.py")
        session.report(dict(revision=REVISION, linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.sdk.resolve())
