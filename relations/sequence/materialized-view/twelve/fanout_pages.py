"""Rotate incremental page sizes on the same published skewed dataset in two mirrored runs."""
import argparse
from pathlib import Path
import shutil

from skew_tail import (ARMS, BUILDS, HERE, capture, containers, pair, pilot, prepare, read_json,
                       run, sha, substitute, verification_run)

SIZES = (50, 100, 200, 400, 800)
ROUNDS = 20


def tune(reference, arm):
    """Scale bounded provider reads for two children per root, preserving overflow detection."""
    if arm == "compiled":
        substitute(reference, ("SourceRows: 100, Dependencies: 1200",
                               "SourceRows: 2 * size, Dependencies: 24 * size"))
    else:
        substitute(reference, ("items.Count == 100", "items.Count == 2 * size"),
                   ("rows.Count > 100", "rows.Count > 2 * size"),
                   (".Limit(101)", ".Limit(2 * size + 1)"),
                   ('var stops = await Children("""', 'var stops = await Children($"""'),
                   ("sequence,id limit 101", "sequence,id limit {2 * size + 1}"),
                   ("order by id limit 101", "order by id limit {2 * size + 1}"))


def stage(output, builds, clients, baseline):
    """Keep the original verifier and counters, selecting a prebound view outside the timer."""
    prepare(output, builds, clients, baseline)
    manifests = {}
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        reference = folder / "references" / (variant + ".cs")
        tune(reference, arm)
        program = folder / "scorer/Program.cs"
        substitute(program, ("int cycles = 52;", f"int cycles = {ROUNDS * len(SIZES)};"),
                   ('var view = new Search(sql, db, "scale", 50, operators);\nawait view.InitializeAsync();',
                    """int[] sizesToTest = [""" + ", ".join(map(str, SIZES)) + """];
var views = sizesToTest.Select(n => new Search(sql, db, "scale", n, operators)).ToArray();
foreach (var binding in views) await binding.InitializeAsync();
int pageIndex = 0;
var view = views[pageIndex];"""),
                   ("int i = movers[(step - builds) % movers.Length];", """int cycle = step - builds;
        int width = views.Length;
        pageIndex = (cycle / width + cycle % width) % width;
        if (args[2].StartsWith("skew1")) pageIndex = width - 1 - pageIndex;
        view = views[pageIndex];
        int i = movers[cycle % movers.Length];"""),
                   ("new { mode, roots = expected.Length", "new { page = sizesToTest[pageIndex], mode, roots = expected.Length"))
        run("dotnet", "build", "-c", "Release", "--no-restore", "-p:Variant=" + variant, cwd=folder)
        target = output / arm / "LoadSearch.dll"
        shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", target)
        manifests[arm] = {p.name: sha(p) for p in (program, reference, target)}
    return manifests


def measure(output, builds, clients):
    """Require the prior runtime and image identities and verify every paired page assignment."""
    prior = read_json(HERE / "full-refresh.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "fanoutpages", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = stage(output, builds, clients, baseline)
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(2):
                runs.extend(pair(session, client, batch, statements, ROUNDS * len(SIZES)))
        for row in runs:
            cycle = row["step"] - BUILDS
            order = SIZES[::-1] if row["batch"] else SIZES
            expected = SIZES[0] if cycle < 0 else order[sum(divmod(cycle, len(order))) % len(order)]
            for result in row["results"].values():
                if any(s["page"] != expected for s in result["samples"]):
                    raise pilot.VerdictError("page", "Unexpected incremental page size")
        paths = ("fanout_pages.py", "skew_tail.py", "client_costs.py", "full-refresh.json",
                 "current-overlap.json", "retirement-allocations.json", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], hosts=hosts, runs=runs,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve())
