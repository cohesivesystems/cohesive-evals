"""Collect and replay rotated direct Linux, forwarding and HTTP dispatch comparisons."""

import argparse
import shutil
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import bursts as stalls
from cohesive_evals.order_details import dispatch
from cohesive_evals.order_details.bursts import CLIENT, HERE
from cohesive_evals.order_details.experiments import BUILD, LEASED, REGISTRY, Timing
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

SOURCE = HERE / "dispatch"
APP = "Fulfillment.Application.dll"
ROUTES = ("direct", "forwarded", "host")
DISPATCH = tuple(s for s in REGISTRY["queued"].concurrent if s.intervention)
ROUTING = tuple(
    s
    for key in ("queued", "parallel")
    for s in REGISTRY[key].concurrent
    if not s.intervention
)


def prepare_pair(root, prepared, study):
    """Rebuild disposable services, leaving the serial controls and their SDK untouched."""
    import prepare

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
        folder = service / prepare.PROJECT.parent
        run("git", "apply", SOURCE / "queue.patch", cwd=folder)
        if study.traced:
            run("git", "apply", SOURCE / "ingress.patch", cwd=folder)
            shutil.copy2(SOURCE / "Ingress.cs.in", folder / "Ingress.cs")
        if study.no_gc:
            run("git", "apply", SOURCE / "pause.patch", cwd=folder)
        run("dotnet", "build", prepare.PROJECT, *BUILD, cwd=service, timeout=300)
        files = {p.name: sha(p) for p in sorted((service / prepare.BIN).glob("*.dll"))}
        original = hosts[label]["binaries"]
        if files != {**original, APP: files[APP]} or original[APP] == files[APP]:
            raise ValueError("Expected only the service entry point to change")
        hosts[label]["binaries"] = files
    shutil.copytree(root / "conditions/leased", root / "conditions" / study.candidate)
    return {key: hosts[key] for key in LEASED} | {study.candidate: hosts["leased"]}


def sources(study, version):
    """Keep original source hashes for positional archives and pin new named captures."""
    files = [SOURCE / "queue.patch", CLIENT / "Program.cs"]
    if study.traced:
        files.extend(
            [
                SOURCE / "ingress.patch",
                SOURCE / "Ingress.cs.in",
                SOURCE / "client.patch",
            ]
        )
    if study.no_gc:
        files.append(SOURCE / "pause.patch")
    result = {}
    for path in files:
        origin = path
        if version == 1 and path.name in {"Ingress.cs.in", "client.patch"}:
            origin = SOURCE / "archive" / path.name
        result[str(path.relative_to(HERE))] = sha(origin)
    return result


def collect(work, root, hosts, study, destinations):
    """Rotate the placements while holding the executable and workload fixed."""
    patch = {
        Timing.INGRESS: SOURCE / "client.patch",
        Timing.IDLE: stalls.SOURCE / "client.patch",
    }.get(study.timing)
    client = build(CLIENT, work, patch=patch)
    reference = {}
    for folder in destinations.values():
        folder.mkdir()
        if study.intervention:
            dump(
                folder / "inputs.json",
                {
                    "version": 2,
                    "sources": sources(study, 2),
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
    if study.intervention:
        for folder in destinations.values():
            dump(folder / "queues.json", dispatch.queues(folder, study))


def verified_hosts(serial, study, folder):
    """Recover service identities from the serial baseline and the optional rebuilt entry point."""
    if study.timing is Timing.IDLE:
        return stalls.diagnostic_hosts(folder.parent.parent)
    baseline = expected_hosts(serial, "queued")
    hosts = {k: baseline[k] for k in LEASED}
    if study.intervention:
        inputs = read_json(folder / "inputs.json")
        files = inputs["services"]
        version = inputs.get("version", 1)
        if (
            version not in (1, 2)
            or inputs["sources"] != sources(study, version)
            or tuple(files) != study.labels
            or files["leased"] != files[study.candidate]
            or any(files[k] == hosts[k]["binaries"][APP] for k in LEASED)
        ):
            raise ValueError("Changed dispatch inputs")
        for name, host in hosts.items():
            host["binaries"][APP] = files[name]
        hosts[study.candidate] = hosts["leased"]
    return hosts


def reports(folder, hosts, study, route, identities):
    """Read each trial once for provenance checks, paired metrics and optional timing details."""
    trials = read_trials(folder)
    if study.intervention:
        dispatch.check_queues(read_json(folder / "queues.json"), study)
        inputs = read_json(folder / "inputs.json")
        identities.add(inputs["client"])
    for data in trials.values():
        check_route(route, data.get("placement"), hosts, POOL + study.extra_connections)
        identities.add(data["clientSha256"])
        if study.intervention:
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


def workspace(work, study, prepared, sdk):
    """Return the build root with its matching host fingerprints for this collection."""
    folder = work / study.name
    if study.intervention:
        return folder, prepare_pair(folder, prepared, study)
    folder.mkdir()
    if study.timing is Timing.IDLE:
        root = work / "probe"
        hosts = stalls.build_probes(root, sdk)
        dump(work / "inputs.json", stalls.provenance(root, hosts))
        return root, hosts
    return prepared, verified_hosts(prepared / "results", study, folder)


def compare(work, studies, prepared=None, sdk=None):
    """Collect fresh workspaces or replay the corresponding compact published archive."""
    serial = prepared / "results" if prepared else stalls.SOURCE / "serial"
    for study in studies:
        folder = work / study.name
        destinations = (
            {"direct": folder / "results" if prepared else folder}
            if study.intervention
            else {route: folder / route for route in ROUTES}
        )
        if prepared:
            root, hosts = workspace(work, study, prepared, sdk)
            collect(folder, root, hosts, study, destinations)
        identities = set()
        for route, destination in destinations.items():
            hosts = verified_hosts(serial, study, destination)
            for key, value in reports(
                destination, hosts, study, route, identities
            ).items():
                path = destination / f"{key}.json"
                if prepared:
                    dump(path, value)
                elif read_json(path) != value:
                    raise ValueError(f"Stale {study.name} {route} {key}")


def main(studies=()):
    """Keep existing entry points and reject incomplete collection requests before setup."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepared", type=Path, help="Completed --queued workspace")
    parser.set_defaults(sdk=None, studies=studies)
    if not studies:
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
        if folder.is_relative_to(HERE.parents[3]):
            parser.error("Choose an external work directory")
        if any(study.timing is Timing.IDLE for study in args.studies):
            if not sdk or not prepared:
                parser.error("Collecting routes requires --sdk and --prepared")
        elif sdk and prepared:
            parser.error("Use --routes to combine --sdk and --prepared")
        folder.mkdir()
    if args.studies:
        compare(folder, args.studies, prepared, sdk)
    elif sdk:
        stalls.profile(folder, sdk)
    elif prepared:
        stalls.bench(folder, prepared)
    else:
        stalls.verify(folder)
    print("Verified", folder)
