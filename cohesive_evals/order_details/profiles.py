"""Collect and replay rotated direct Linux, forwarding and HTTP dispatch comparisons."""

import argparse
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details import bursts as stalls
from cohesive_evals.order_details import dispatch, scheduler, tails
from cohesive_evals.order_details.build import (
    ASP_NET,
    CORE,
    OPERATION_FILES,
    Builder,
    context_services,
    matched_hosts,
)
from cohesive_evals.order_details.experiments import (
    ADAPTER,
    BUILD,
    CONTEXT_BUILDS,
    LEASED,
    PRINCIPAL_BUILDS,
    QUEUED,
    REBOUND,
    REQUEST_SCOPE,
    Comparison,
    Timing,
    concurrent_studies,
)
from cohesive_evals.order_details.fixture import APP, BIN, PROJECT
from cohesive_evals.order_details.load import (
    POOL,
    allocation_groups,
    build,
    bursts,
    concurrent,
    concurrent_summary,
    concurrent_trial,
    expected_hosts,
    read_trials,
    sensitivity,
)
from cohesive_evals.order_details.placement import check_route, runner
from cohesive_evals.paired import TRIALS
from cohesive_evals.runtime import capture, run

ROUTES = ("direct", "forwarded", "host")
DISPATCH = tuple(concurrent_studies(Comparison.DISPATCH).values())
ROUTING = tuple(concurrent_studies(Comparison.ROUTING).values())


def verified_summary(trials, folder, hosts, study, route, identities):
    """Check provenance and payloads before reducing any concurrent measurements."""
    if study.comparison is Comparison.DISPATCH:
        dispatch.check_queues(read_json(folder / "queues.json"), study)
        inputs = read_json(folder / "inputs.json")
        identities.add(inputs["client"])
    for data in trials.values():
        if ("eventPipe" in data) != study.trace_allocations:
            raise ValueError("Unexpected allocation tracing mode")
        check_route(route, data.get("placement"), hosts, POOL + study.extra_connections)
        identities.add(data["clientSha256"])
        if study.comparison is Comparison.DISPATCH:
            for batch in data["observations"]:
                dispatch.check_batch(batch, study, inputs.get("version", 1))
    if len(identities) != 1:
        raise ValueError(f"Changed {study.name} client DLL")
    # Validate the exact body, warm pools and batch schedules on both protocols.
    return concurrent_summary(
        trials,
        hosts,
        study.load,
        candidate=study.candidate,
        extra_pairs=study.extra_pairs,
    )


def reports(folder, hosts, study, route, identities):
    """Read each trial once for provenance checks, paired metrics and optional timing details."""
    trials = read_trials(folder)
    summary = verified_summary(trials, folder, hosts, study, route, identities)
    if study.trace_allocations:
        # Keep instrumented latencies out of the published comparison.
        return {"allocations": allocation_groups(folder, trials, study)}
    values = {
        "summary": summary,
        "sensitivity": sensitivity(trials, study.labels),
        "bursts": bursts(trials, study.labels),
    }
    reducer = {Timing.IDLE: stalls.stages, Timing.INGRESS: dispatch.stages}.get(
        study.timing
    )
    if reducer:
        values["stages"] = reducer(trials, values["sensitivity"]["allP99Us"])
    return values


def check_reports(folder, hosts, study, route, identities, *, collecting):
    """Save a fresh comparison or fail replay on the first changed report."""
    for name, value in reports(folder, hosts, study, route, identities).items():
        path = folder / f"{name}.json"
        if collecting:
            dump(path, value)
        elif read_json(path) != value:
            raise ValueError(f"Stale {study.name} {route} {name}")


@dataclass(frozen=True)
class Profiles:
    """Collect or replay studies against one fixture and optional SDK checkout."""

    builder: Builder
    sdk: Path | None = None

    @property
    def app(self):
        """Locate the same sources for building, fingerprinting and replay."""
        return self.builder.app

    @property
    def client(self):
        """Return the HTTP load generator shared by all studies."""
        return self.app / "allocation/Client"

    def build_idle(self, root):
        """Instrument the pinned parallel reader and clone its bounded control."""
        if not self.sdk:
            raise ValueError("The idle probe requires an SDK checkout")
        root.mkdir()
        return self.builder.build_profile(
            root,
            self.sdk,
            source_dir=self.app / "tail",
            study="parallel",
            baseline=self.app / "io/serial",
            reader="leased",
            variants=("limited",),
            pool_patch=self.app / "burst/pulse.patch",
        )

    def prepare_pair(self, root, prepared, study):
        """Rebuild disposable services, leaving the serial controls and their SDK untouched."""
        source = self.app / "dispatch"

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
        hosts = matched_hosts(root, hosts, reader="leased", variants=(study.candidate,))
        return {key: hosts[key] for key in study.labels}

    def sources(self, study, pins=None):
        """Hash live inputs except for superseded files pinned by the archive protocol."""
        files = ["dispatch/queue.patch", "allocation/Client/Program.cs"]
        if study.traced:
            files.extend(["dispatch/ingress.patch", "dispatch/Ingress.cs.in"])
        if study.timing.client_patch:
            files.append(study.timing.client_patch)
        if study.no_gc:
            files.append("dispatch/pause.patch")
        pins = pins or {}
        return {
            path: pins[path] if path in pins else sha(self.app / path) for path in files
        }

    def collect(self, work, root, hosts, study, destinations, *, client=None):
        """Rotate the placements while holding the executable and workload fixed."""
        patch = (
            self.app / study.timing.client_patch if study.timing.client_patch else None
        )
        if client is None:
            client = build(self.client, work, patch=patch)
        analyzer = (
            build(self.app / "cpu/Stacks", work) if study.trace_allocations else None
        )
        reference = {}
        for folder in destinations.values():
            folder.mkdir()
            if study.comparison is Comparison.DISPATCH:
                dump(
                    folder / "inputs.json",
                    {
                        "version": 2,
                        "sources": self.sources(study),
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
                        trace="allocations" if analyzer else False,
                    )
                if analyzer:
                    directory = destinations[route]
                    sites = {
                        label: json.loads(
                            capture(
                                "dotnet",
                                analyzer,
                                directory / trial / label / "sample.nettrace",
                                "--allocations",
                            )
                        )
                        for label in study.labels
                    }
                    dump(directory / f"{trial}-sites.json", sites)
        if study.comparison is Comparison.DISPATCH:
            for folder in destinations.values():
                dump(folder / "queues.json", dispatch.queues(folder, study))

    def verified_hosts(self, serial, study, folder):
        """Recover service identities from the serial baseline and the optional rebuilt entry point."""
        if study.timing is Timing.IDLE:
            return self.diagnostic_hosts(folder.parent.parent)
        baseline = expected_hosts(serial, "queued")
        hosts = {k: baseline[k] for k in LEASED}
        if study.comparison is Comparison.DISPATCH:
            inputs = read_json(folder / "inputs.json")
            files = inputs["services"]
            version = inputs.get("version", 1)
            archive = read_json(self.app / "dispatch/source-pins.json").get(
                str(version), {}
            )
            if (
                version not in (1, 2)
                or inputs["sources"] != self.sources(study, archive.get("sha256"))
                or tuple(files) != study.labels
                or files["leased"] != files[study.candidate]
                or any(files[k] == hosts[k]["binaries"][APP] for k in LEASED)
            ):
                raise ValueError("Changed dispatch inputs")
            for name, host in hosts.items():
                host["binaries"][APP] = files[name]
            hosts[study.candidate] = hosts["leased"]
        return {key: hosts[key] for key in study.labels}

    def workspace(self, work, study, prepared):
        """Return the build root with its matching host fingerprints for this collection."""
        folder = work / study.name
        if study.comparison is Comparison.DISPATCH:
            return folder, self.prepare_pair(folder, prepared, study)
        folder.mkdir()
        if study.timing is Timing.IDLE:
            root = work / "probe"
            hosts = self.build_idle(root)
            dump(work / "inputs.json", self.provenance(root, hosts))
            return root, hosts
        return prepared, self.verified_hosts(prepared / "results", study, folder)

    def compare(self, work, studies, prepared=None):
        """Collect fresh workspaces or replay the corresponding compact published archive."""
        serial = prepared / "results" if prepared else self.app / "burst/serial"
        for study in studies:
            folder = work / study.name
            destinations = (
                {"direct": folder / "results" if prepared else folder}
                if study.comparison is Comparison.DISPATCH
                else {route: folder / route for route in ROUTES}
            )
            if prepared:
                root, hosts = self.workspace(work, study, prepared)
                self.collect(folder, root, hosts, study, destinations)
            identities = set()
            for route, destination in destinations.items():
                hosts = self.verified_hosts(serial, study, destination)
                check_reports(
                    destination,
                    hosts,
                    study,
                    route,
                    identities,
                    collecting=bool(prepared),
                )

    def allocation_sources(self):
        """Fingerprint the actual load generator and EventPipe analyzer sources."""
        sources = [
            "allocation/Client/Client.csproj",
            "allocation/Client/Program.cs",
            "cpu/Stacks/Stacks.csproj",
            "cpu/Stacks/AllocationStacks.cs",
            "cpu/Stacks/Program.cs",
        ]
        return {name: sha(self.app / name) for name in sources}

    def context_inputs(self, revision, digest):
        """Pin the SDK pair, changed assembly and both sides of trace collection."""
        return {
            "baseline": QUEUED,
            "middleware": revision,
            "adapter": digest,
            "sources": self.allocation_sources(),
        }

    def context_hosts(self, work, serial, revision):
        """Authorize only a single ASP.NET DLL change against the queued serial fixture."""
        baseline = expected_hosts(serial, "queued")
        manifest = read_json(work / "inputs.json")
        if (
            manifest != self.context_inputs(revision, manifest["adapter"])
            or read_json(serial / "sdk.json")["revision"] != QUEUED
            or manifest["adapter"] == baseline["leased"]["binaries"][ASP_NET]
        ):
            raise ValueError("Unexpected request context build")
        hosts = {label: baseline[label] for label in LEASED}
        original = hosts["leased"]
        hosts["context"] = {
            **original,
            "binaries": {**original["binaries"], ASP_NET: manifest["adapter"]},
        }
        return hosts

    def context(self, work, prepared=None):
        """Compare each ASP.NET change with the original queued serial fixture."""
        serial = prepared / "results" if prepared else self.app / "burst/serial"
        for variant, revision in CONTEXT_BUILDS.items():
            root = work / variant
            if prepared:
                root.mkdir()
                digest = context_services(root, prepared, self.sdk, revision)
                dump(root / "inputs.json", self.context_inputs(revision, digest))
            hosts = self.context_hosts(root, serial, revision)
            self.allocation_pair(
                root, hosts, Comparison.ALLOCATION, root if prepared else None
            )

    def rebind(self, work, prepared=None):
        """Use the verified serial hosts directly for both command lifetime studies."""
        serial = prepared / "results" if prepared else work / "serial"
        hosts = expected_hosts(serial, "rebind")
        sources = self.allocation_sources()
        if prepared:
            dump(work / "inputs.json", sources)
        elif read_json(work / "inputs.json") != sources:
            raise ValueError("Changed allocation sources")
        self.allocation_pair(work, hosts, Comparison.REBIND, prepared)

    def scope(self, work, prepared=None):
        """Isolate ambient HTTP access with a matched add-back on the scoped host."""
        serial = (
            prepared / "results" if prepared else self.app / "allocation/rebind/serial"
        )
        hosts = expected_hosts(serial, "rebind")
        patch = "allocation/scope/registration.patch"
        inputs = {
            "baseline": REBOUND,
            "revision": REQUEST_SCOPE,
            "sources": {**self.allocation_sources(), patch: sha(self.app / patch)},
        }
        path = work / "inputs.json"
        if prepared:
            files = self.builder.scope_services(work, prepared, self.sdk, patch)
            dump(path, {**inputs, "changed": files})
        manifest = read_json(path)
        changes = manifest["changed"]
        original = hosts["rebound"]
        if (
            manifest != {**inputs, "changed": changes}
            or set(changes) != {ASP_NET, APP}
            or any(original["binaries"][k] == v for k, v in changes.items())
        ):
            raise ValueError("Unexpected request scope build")
        updated = {**original, "binaries": {**original["binaries"], **changes}}
        del hosts["leased"]
        hosts.update(accessor=updated, scoped=updated)
        self.allocation_pair(work, hosts, Comparison.SCOPE, work if prepared else None)

    def principal_hosts(self, work, prepared=None):
        """Check staged changes to the principal and ambient scope with one application."""
        serial = (
            prepared / "results" if prepared else self.app / "allocation/rebind/serial"
        )
        baseline = expected_hosts(serial, "rebind")
        patch = "allocation/principal/registration.patch"
        inputs = {
            "baseline": REBOUND,
            "revisions": dict(PRINCIPAL_BUILDS),
            "overlay": list(OPERATION_FILES),
            "sources": {**self.allocation_sources(), patch: sha(self.app / patch)},
        }
        path = work / "inputs.json"
        if prepared:
            files = self.builder.principal_services(
                work, prepared, self.sdk, patch, PRINCIPAL_BUILDS
            )
            dump(path, {**inputs, "changed": files})
        manifest = read_json(path)
        changes = manifest["changed"]
        if (
            manifest != {**inputs, "changed": changes}
            or set(changes) != set(PRINCIPAL_BUILDS)
            or any(set(files) != {APP, CORE, ASP_NET} for files in changes.values())
            or len({files[APP] for files in changes.values()}) != 1
            or any(
                len({files[name] for files in changes.values()}) != len(changes)
                for name in (CORE, ASP_NET)
            )
        ):
            raise ValueError("Unexpected principal build")
        original = baseline["rebound"]
        hosts = {"conventional": baseline["conventional"]}
        for label in PRINCIPAL_BUILDS:
            hosts[label] = {
                **original,
                "binaries": {**original["binaries"], **changes[label]},
            }
        return hosts

    def principal(self, work, prepared=None):
        """Verify allocation controls independently of any latency analysis."""
        hosts = self.principal_hosts(work, prepared)
        self.allocation_pair(
            work, hosts, Comparison.PRINCIPAL, work if prepared else None
        )

    def pooling(self, work, prepared=None):
        """Compare ordinary pooling and parallel sessions with identical SDK binaries."""
        study = concurrent_studies(Comparison.POOLING)["pooling"]
        if prepared:
            shutil.copy2(prepared / "inputs.json", work / "inputs.json")
        baseline = self.principal_hosts(work)
        hosts = {
            label: baseline["conventional" if label == "conventional" else "flow"]
            for label in study.labels
        }
        folder = work / "native"
        if prepared:
            for script in ("native.mjs", "layout.mjs", "fixture.mjs"):
                shutil.copy2(prepared / script, work / script)
            for label in hosts:
                source = "conventional" if label == "conventional" else "flow"
                shutil.copytree(
                    prepared / "conditions" / source / BIN,
                    work / "conditions" / label / BIN,
                )
            self.collect(work, work, hosts, study, {"direct": folder})
            dump(
                work / "client.json",
                {"sha256": sha(work / "Client/bin/Release/net10.0/Client.dll")},
            )
        check_reports(
            folder,
            hosts,
            study,
            "direct",
            {read_json(work / "client.json")["sha256"]},
            collecting=bool(prepared),
        )

    def monitored_hosts(self, work, prepared=None):
        """Build or verify the same heartbeat services for either client placement."""
        study = concurrent_studies(Comparison.STALLS)["ingress"]
        path = self.app / "allocation/principal"
        overlay = path / "stalls"
        if prepared:
            shutil.copy2(prepared / "inputs.json", work / "inputs.json")
        baseline = self.principal_hosts(work)
        files = [
            "dispatch/queue.patch",
            "dispatch/ingress.patch",
            "dispatch/Ingress.cs.in",
            study.timing.client_patch,
            *(
                f"allocation/principal/stalls/{name}"
                for name in ("client.patch", "server.patch", "Heartbeat.cs.in")
            ),
        ]
        sources = {name: sha(self.app / name) for name in files}
        sources["principal"] = sha(work / "inputs.json")
        manifest = work / "monitor.json"
        if prepared:
            for script in ("native.mjs", "layout.mjs", "fixture.mjs"):
                shutil.copy2(prepared / script, work / script)
            client = build(
                self.client,
                work,
                patch=self.app / study.timing.client_patch,
                overlay=overlay,
            )
            apps = self.builder.heartbeat_services(work, prepared, overlay, study)
            dump(
                manifest,
                {
                    "sources": sources,
                    "apps": apps,
                    "client": sha(client),
                    "originalClient": sha(
                        prepared / "Client/bin/Release/net10.0/Client.dll"
                    ),
                },
            )
        inputs = read_json(manifest)
        apps = inputs["apps"]
        if (
            inputs["sources"] != sources
            or set(apps) != set(study.labels)
            or apps["scoped"] != apps["flow"]
            or any(apps[l] == baseline[l]["binaries"][APP] for l in study.labels)
        ):
            raise ValueError("Unexpected heartbeat inputs")
        hosts = {
            label: {
                **baseline[label],
                "binaries": {**baseline[label]["binaries"], APP: apps[label]},
            }
            for label in study.labels
        }
        return study, hosts, baseline, inputs

    def stalls(self, work, prepared=None):
        """Record client and service heartbeat gaps on the verified principal hosts."""
        study, hosts, baseline, inputs = self.monitored_hosts(work, prepared)
        client = work / "Client/bin/Release/net10.0/Client.dll"
        target = work / study.name
        if prepared:
            self.collect(work, work, hosts, study, {"direct": target}, client=client)
            self.repeat_native(work, prepared)
        self.stall_reports(work, hosts, baseline, inputs, collecting=bool(prepared))

    def stall_reports(self, work, hosts, baseline, inputs, *, collecting):
        """Keep repeated clean timings separate from instrumented and legacy evidence."""
        study = concurrent_studies(Comparison.STALLS)["ingress"]
        native = concurrent_studies(Comparison.PRINCIPAL)["native"]
        archive = self.app / "allocation/principal"
        original = read_trials(archive / "native")
        previous = self.principal_hosts(archive)
        verified_summary(
            original, archive / "native", previous, native, "direct", set()
        )
        values = {"historical": tails.historical(archive, original, previous, native)}
        repeat = read_trials(work / "repeat")
        values["summary"] = verified_summary(
            repeat,
            work / "repeat",
            baseline,
            native,
            "direct",
            {inputs["originalClient"]},
        )
        values["latency"] = tails.latency(repeat, native)
        timed = read_trials(work / study.name)
        values["ingress-summary"] = verified_summary(
            timed, work / study.name, hosts, study, "direct", {inputs["client"]}
        )
        values["heartbeat"] = tails.monitors(timed, study)
        for name, value in values.items():
            path = work / f"{name}.json"
            if collecting:
                dump(path, value)
            elif read_json(path) != value:
                raise ValueError(f"Stale {name} report")

    def placement(self, work, prepared=None):
        """Alternate client location while keeping the server and SQL binaries fixed."""
        self.client_comparison(work, prepared, (scheduler.PLACEMENTS,))

    def paced(self, work, prepared=None):
        """Repeat capped and unrestricted measurements using one client build."""
        self.client_comparison(
            work,
            prepared,
            scheduler.PACED,
            pacing=self.app / "allocation/principal/stalls/paced/client.patch",
        )

    def client_comparison(self, work, prepared, blocks, *, pacing=None):
        """Interleave fresh trials, reusing the heartbeat services and independent clocks."""
        source = self.app / "allocation/principal/stalls/scheduler"
        if prepared:
            for name in ("inputs.json", "monitor.json"):
                shutil.copy2(prepared / name, work / name)
        study, hosts, _, inputs = self.monitored_hosts(work)
        files = {
            name: sha(source / name)
            for name in ("Host.c", "Guest/Guest.csproj", "Guest/Program.cs")
        }
        if pacing:
            files["pacing"] = sha(pacing)
        if prepared:
            guest = build(source / "Guest", work)
            host = work / "vm-usage"
            run("cc", "-O2", source / "Host.c", "-o", host)
            client = prepared / "Client/bin/Release/net10.0/Client.dll"
            if sha(client) != inputs["client"]:
                raise ValueError("Expected original heartbeat client")
            if pacing:
                client = build(
                    self.client,
                    work,
                    patch=self.app / study.timing.client_patch,
                    overlay=source.parent,
                    pacing=pacing,
                )
            dump(
                work / "samplers.json",
                {
                    "client": sha(client),
                    "host": sha(host),
                    "guest": sha(guest),
                    "sources": files,
                },
            )
            for arms in blocks:
                self.collect_block(
                    work, prepared, arms, hosts, study, client, host, guest
                )

        samplers = read_json(work / "samplers.json")
        if samplers["sources"] != files:
            raise ValueError("Changed scheduler monitor sources")
        arms = {name: settings for block in blocks for name, settings in block.items()}
        for arm, (location, rate) in arms.items():
            self.placement_reports(
                work / arm,
                location,
                hosts,
                study,
                samplers["client"] if pacing else inputs["client"],
                rate=rate if pacing else None,
                collecting=bool(prepared),
            )

    @staticmethod
    def collect_block(work, prepared, arms, hosts, study, client, host, guest):
        """Reverse trial order on the middle pass, sharing the reference body."""
        order = tuple(arms)
        for arm in order:
            (work / arm).mkdir()
        reference = {}
        for i, trial in enumerate(TRIALS):
            for arm in order if i % 2 == 0 else order[::-1]:
                location, rate = arms[arm]
                print(arm, trial, flush=True)
                with runner("direct", hosts) as linux:
                    concurrent_trial(
                        prepared,
                        work / arm,
                        trial,
                        hosts,
                        client,
                        study.load,
                        reference,
                        placement=scheduler.Split(linux, location, host, guest, rate),
                    )

    def placement_reports(
        self, folder, location, hosts, study, client, *, rate, collecting
    ):
        """Verify every measured service and correlate raw timestamps once per trial."""
        trials = read_trials(folder)
        summary = verified_summary(trials, folder, hosts, study, "direct", {client})
        latency = tails.latency(trials, study)
        cutoffs = {label: latency[label]["pooledUs"]["99"] for label in study.labels}
        observations = {
            name: scheduler.analyze(data, location, cutoffs)
            for name, data in trials.items()
        }
        values = {"summary": summary, "latency": latency, "scheduling": observations}
        if rate is not None:
            arrivals = scheduler.pacing(trials, study, rate)
            if arrivals:
                values["pacing"] = arrivals
            values["near-p99"] = scheduler.stage_differences(observations, study)
        for name, value in values.items():
            path = folder / f"{name}.json"
            if collecting:
                dump(path, value)
            elif read_json(path) != value:
                raise ValueError(f"Stale {location} {name} report")

    def repeat_native(self, work, prepared):
        """Run the original unmodified binaries for a fixed three trials, with no retries."""
        study = concurrent_studies(Comparison.PRINCIPAL)["native"]
        hosts = self.principal_hosts(prepared)
        client = prepared / "Client/bin/Release/net10.0/Client.dll"
        self.collect(
            work, prepared, hosts, study, {"direct": work / "repeat"}, client=client
        )

    def allocation_pair(self, work, hosts, comparison, prepared):
        """Hold client and service binaries fixed across separate native and traced runs."""
        client = build(self.client, work) if prepared else None
        identities = set()
        for study in concurrent_studies(comparison).values():
            destination = work / study.name
            if prepared:
                self.collect(
                    work, prepared, hosts, study, {"direct": destination}, client=client
                )
            check_reports(
                destination,
                hosts,
                study,
                "direct",
                identities,
                collecting=bool(prepared),
            )

    def provenance(self, root, hosts):
        """Identify the SDK export, timing changes and binaries used by the hosts."""
        files = [
            self.app / "tail" / name
            for name in (
                "TailTiming.cs.in",
                "program.patch",
                "sdk.patch",
                "control.patch",
            )
        ]
        files.extend(
            (
                self.app / "burst/pulse.patch",
                self.app / stalls.ROUTE_PROFILE.timing.client_patch,
                self.app / "allocation/Client/Program.cs",
            )
        )
        return {
            "sdk": read_json(root / "sdk.json"),
            "probes": {str(p.relative_to(self.app)): sha(p) for p in files},
            "binaries": {label: host["binaries"] for label, host in hosts.items()},
        }

    def bench(self, work, prepared):
        """Compare two admission limits with unrestricted leases at the published revision."""
        hosts = stalls.session_hosts(prepared / "results")
        # The fixture selects the policy from the launcher-provided host label.
        conditions = prepared / "conditions"
        if not (conditions / "queued24").exists():
            shutil.copytree(conditions / "queued", conditions / "queued24")
        for name, load in stalls.SCHEDULES.items():
            destination = work / name
            destination.mkdir()
            concurrent(prepared, destination, hosts, self.client, load)
            folder = destination / "concurrent"
            for report, value in stalls.reports(folder, hosts, load).items():
                dump(folder / f"{report}.json", value)

    def profile(self, work):
        """Build the previous SDK with timing headers, independent probes and an admission control."""
        root = work / "probe"
        hosts = self.build_idle(root)
        destination = work / "profile"
        destination.mkdir()
        concurrent(
            root,
            destination,
            hosts,
            self.client,
            stalls.PROFILE,
            patch=self.app / stalls.ROUTE_PROFILE.timing.client_patch,
        )
        folder = destination / "concurrent"
        dump(folder / "inputs.json", self.provenance(root, hosts))
        for key, value in stalls.signal_reports(folder, hosts).items():
            dump(folder / f"{key}.json", value)

    def diagnostic_hosts(self, folder):
        """Check the instrumented builds against the pinned SDK and probe sources."""
        inputs = read_json(folder / "inputs.json")
        baseline = expected_hosts(self.app / "io/serial", "parallel")
        bins = inputs["binaries"]
        if (
            tuple(bins) != stalls.LABELS
            or bins["limited"] != bins["leased"]
            or bins["leased"][ADAPTER] == baseline["leased"]["binaries"][ADAPTER]
        ):
            raise ValueError("Mismatched admission controls")
        hosts = {}
        for label, files in bins.items():
            original = baseline["leased" if label == "limited" else label]
            if files["Npgsql.dll"] != original["binaries"]["Npgsql.dll"]:
                raise ValueError("Changed driver")
            hosts[label] = {**original, "binaries": files}
        if inputs != self.provenance(self.app / "io/serial", hosts):
            raise ValueError("Changed timing inputs")
        return hosts

    def verify(self, root):
        """Validate the pinned diagnostic controls and replay every session comparison."""
        folder = root / "profile"
        hosts = self.diagnostic_hosts(folder)
        for key, value in stalls.signal_reports(folder, hosts).items():
            if read_json(folder / f"{key}.json") != value:
                raise ValueError("Stale diagnostic timings")
        hosts = stalls.session_hosts(root / "serial")
        for name, load in stalls.SCHEDULES.items():
            for report, value in stalls.reports(root / name, hosts, load).items():
                if value != read_json(root / name / f"{report}.json"):
                    raise ValueError(f"Stale {name} {report}")


def main(builder, checkout, studies=()):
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
        if folder.is_relative_to(checkout):
            parser.error("Choose an external work directory")
        if any(study.timing is Timing.IDLE for study in args.studies):
            if not sdk or not prepared:
                parser.error("Collecting routes requires --sdk and --prepared")
        elif sdk and prepared:
            parser.error("Use --routes to combine --sdk and --prepared")
        folder.mkdir()
    profiles = Profiles(builder, sdk)
    if args.studies:
        profiles.compare(folder, args.studies, prepared)
    elif sdk:
        profiles.profile(folder)
    elif prepared:
        profiles.bench(folder, prepared)
    else:
        profiles.verify(folder)
    print("Verified", folder)
