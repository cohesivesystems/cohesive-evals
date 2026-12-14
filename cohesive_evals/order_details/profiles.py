"""Collect and replay rotated direct Linux, forwarding and HTTP dispatch comparisons."""

import argparse
import shutil
from functools import partial
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import bursts as stalls
from cohesive_evals.order_details import dispatch
from cohesive_evals.order_details.experiments import (
    BUILD,
    LEASED,
    Comparison,
    Timing,
    concurrent_studies,
)
from cohesive_evals.order_details.fixture import APP, BIN, PROJECT
from cohesive_evals.order_details.load import (
    POOL,
    build,
    bursts,
    concurrent_summary,
    concurrent_trial,
    expected_hosts,
    read_trials,
    sensitivity,
)
from cohesive_evals.order_details.placement import check_route, runner
from cohesive_evals.paired import TRIALS
from cohesive_evals.runtime import run

ROUTES = ("direct", "forwarded", "host")
DISPATCH = tuple(concurrent_studies(Comparison.DISPATCH).values())
ROUTING = tuple(concurrent_studies(Comparison.ROUTING).values())


def prepare_pair(app, root, prepared, study):
    """Rebuild disposable services, leaving the serial controls and their SDK untouched."""
    source = app / "dispatch"

    root.mkdir()
    for script in ("native.mjs", "layout.mjs", "fixture.mjs"):
        shutil.copy2(prepared / script, root)
    hosts = expected_hosts(prepared / "results", "queued")
    for label in LEASED:
        service = root / "conditions" / label
        shutil.copytree(
            prepared / "conditions" / label,
            service,
            ignore=shutil.ignore_patterns("bin", "obj"),
        )
        folder = service / PROJECT.parent
        run("git", "apply", source / "queue.patch", cwd=folder)
        if study.traced:
            run("git", "apply", source / "ingress.patch", cwd=folder)
            shutil.copy2(source / "Ingress.cs.in", folder / "Ingress.cs")
        if study.no_gc:
            run("git", "apply", source / "pause.patch", cwd=folder)
        run("dotnet", "build", PROJECT, *BUILD, cwd=service, timeout=300)
        files = {p.name: sha(p) for p in sorted((service / BIN).glob("*.dll"))}
        original = hosts[label]["binaries"]
        if files != {**original, APP: files[APP]} or original[APP] == files[APP]:
            raise ValueError("Expected only the service entry point to change")
        hosts[label]["binaries"] = files
    shutil.copytree(root / "conditions/leased", root / "conditions" / study.candidate)
    hosts[study.candidate] = hosts["leased"]
    return {key: hosts[key] for key in study.labels}


def sources(app, study, pins=None):
    """Hash live inputs except for superseded files pinned by the archive protocol."""
    files = ["dispatch/queue.patch", "allocation/Client/Program.cs"]
    if study.traced:
        files.extend(["dispatch/ingress.patch", "dispatch/Ingress.cs.in"])
    if study.client_patch:
        files.append(study.client_patch)
    if study.no_gc:
        files.append("dispatch/pause.patch")
    pins = pins or {}
    return {path: pins[path] if path in pins else sha(app / path) for path in files}


def collect(app, work, root, hosts, study, destinations):
    """Rotate the placements while holding the executable and workload fixed."""
    patch = app / study.client_patch if study.client_patch else None
    client = build(app / "allocation/Client", work, patch=patch)
    reference = {}
    for folder in destinations.values():
        folder.mkdir()
        if study.comparison is Comparison.DISPATCH:
            dump(
                folder / "inputs.json",
                {
                    "version": 2,
                    "sources": sources(app, study),
                    "client": sha(client),
                    "services": {k: v["binaries"][APP] for k, v in hosts.items()},
                },
            )
    routes = tuple(destinations)
    for i, trial in enumerate(TRIALS):
        for route in routes[i:] + routes[:i]:
            print(study.name, trial, route, flush=True)
            with runner(route, hosts) as placement:
                concurrent_trial(
                    root,
                    destinations[route],
                    trial,
                    hosts,
                    client,
                    study.load,
                    reference,
                    placement=placement,
                )
    if study.comparison is Comparison.DISPATCH:
        for folder in destinations.values():
            dump(folder / "queues.json", dispatch.queues(folder, study))


def verified_hosts(app, serial, study, folder):
    """Recover service identities from the serial baseline and the optional rebuilt entry point."""
    if study.timing is Timing.IDLE:
        return stalls.diagnostic_hosts(app, folder.parent.parent)
    baseline = expected_hosts(serial, "queued")
    hosts = {k: baseline[k] for k in LEASED}
    if study.comparison is Comparison.DISPATCH:
        inputs = read_json(folder / "inputs.json")
        files = inputs["services"]
        version = inputs.get("version", 1)
        archive = read_json(app / "dispatch/source-pins.json").get(str(version), {})
        if (
            version not in (1, 2)
            or inputs["sources"] != sources(app, study, archive.get("sha256"))
            or tuple(files) != study.labels
            or files["leased"] != files[study.candidate]
            or any(files[k] == hosts[k]["binaries"][APP] for k in LEASED)
        ):
            raise ValueError("Changed dispatch inputs")
        for name, host in hosts.items():
            host["binaries"][APP] = files[name]
        hosts[study.candidate] = hosts["leased"]
    return {key: hosts[key] for key in study.labels}


def reports(folder, hosts, study, route, identities):
    """Read each trial once for provenance checks, paired metrics and optional timing details."""
    trials = read_trials(folder)
    if study.comparison is Comparison.DISPATCH:
        dispatch.check_queues(read_json(folder / "queues.json"), study)
        inputs = read_json(folder / "inputs.json")
        identities.add(inputs["client"])
    for data in trials.values():
        check_route(route, data.get("placement"), hosts, POOL + study.extra_connections)
        identities.add(data["clientSha256"])
        if study.comparison is Comparison.DISPATCH:
            for batch in data["observations"]:
                dispatch.check_batch(batch, study, inputs.get("version", 1))
    if len(identities) != 1:
        raise ValueError(f"Changed {study.name} client DLL")
    values = {
        "summary": concurrent_summary(
            trials,
            hosts,
            study.load,
            candidate=study.candidate,
            extra_pairs=study.extra_pairs,
        ),
        "sensitivity": sensitivity(trials, study.labels),
        "bursts": bursts(trials, study.labels),
    }
    reducer = {Timing.IDLE: stalls.stages, Timing.INGRESS: dispatch.stages}.get(
        study.timing
    )
    if reducer:
        values["stages"] = reducer(trials, values["sensitivity"]["allP99Us"])
    return values


def workspace(app, work, study, prepared, build_probes):
    """Return the build root with its matching host fingerprints for this collection."""
    folder = work / study.name
    if study.comparison is Comparison.DISPATCH:
        return folder, prepare_pair(app, folder, prepared, study)
    folder.mkdir()
    if study.timing is Timing.IDLE:
        root = work / "probe"
        hosts = build_probes(root)
        dump(work / "inputs.json", stalls.provenance(app, root, hosts))
        return root, hosts
    return prepared, verified_hosts(app, prepared / "results", study, folder)


def compare(app, work, studies, prepared=None, build_probes=None):
    """Collect fresh workspaces or replay the corresponding compact published archive."""
    serial = prepared / "results" if prepared else app / "burst/serial"
    for study in studies:
        folder = work / study.name
        destinations = (
            {"direct": folder / "results" if prepared else folder}
            if study.comparison is Comparison.DISPATCH
            else {route: folder / route for route in ROUTES}
        )
        if prepared:
            root, hosts = workspace(app, work, study, prepared, build_probes)
            collect(app, folder, root, hosts, study, destinations)
        identities = set()
        for route, destination in destinations.items():
            hosts = verified_hosts(app, serial, study, destination)
            for key, value in reports(
                destination, hosts, study, route, identities
            ).items():
                path = destination / f"{key}.json"
                if prepared:
                    dump(path, value)
                elif read_json(path) != value:
                    raise ValueError(f"Stale {study.name} {route} {key}")


def main(app, checkout, studies=(), *, build_probes=None):
    """Keep existing entry points and reject incomplete collection requests before setup."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepared", type=Path, help="Completed --queued workspace")
    parser.set_defaults(sdk=None, studies=studies)
    if build_probes:
        parser.add_argument(
            "--sdk", type=Path, help="SDK repository for diagnostic exports"
        )
        parser.add_argument(
            "--routes",
            dest="studies",
            action="store_const",
            const=ROUTING,
            help="Compare host and Linux routes",
        )
    args = parser.parse_args()
    folder = args.folder.resolve()
    prepared = args.prepared.resolve() if args.prepared else None
    sdk = args.sdk.resolve() if args.sdk else None
    if prepared or sdk:
        if folder.is_relative_to(checkout):
            parser.error("Choose an external work directory")
        if any(study.timing is Timing.IDLE for study in args.studies):
            if not sdk or not prepared:
                parser.error("Collecting routes requires --sdk and --prepared")
        elif sdk and prepared:
            parser.error("Use --routes to combine --sdk and --prepared")
        folder.mkdir()
    if sdk:
        build_probes = partial(build_probes, sdk=sdk)
    if args.studies:
        compare(app, folder, args.studies, prepared, build_probes)
    elif sdk:
        stalls.profile(app, folder, build_probes)
    elif prepared:
        stalls.bench(app, folder, prepared)
    else:
        stalls.verify(app, folder)
    print("Verified", folder)
