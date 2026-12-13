"""Measure server CPU and wall time separately from managed stack sampling."""

import json
import shutil
from contextlib import ExitStack

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.fixture import (
    COUNTS,
    LABELS,
    application,
    check,
    checked,
    control,
    expanded_counts,
    fixture,
    guard_limits,
)
from cohesive_evals.runtime import capture

KEYS = ("small", "wide")
ADAPTER = "Cohesive.Adapters.Postgres.dll"
BATCH = 300
WARM = 3000
SAMPLED = 6000


def counters(client):
    """Read process CPU ticks and allocated bytes between batches, outside the timer."""
    client.request("GET", "/__probe/counters")
    response = client.getresponse()
    if response.status != 200:
        raise RuntimeError("Counter endpoint unavailable")
    return json.loads(response.read())


def prepared_snapshot(client):
    """Read PostgreSQL plan counters from the benchmark service's pooled session."""
    client.request("GET", "/__probe/prepared")
    response = client.getresponse()
    if response.status != 200:
        raise RuntimeError("No unique warm prepared lookup")
    return json.loads(response.read())


def batch(client, key, reference, count):
    """Verify every body and reject a restarted host or unusable CPU counter."""
    start = counters(client)
    elapsed = [checked(client, key, reference[key]) for _ in range(count)]
    end = counters(client)
    if start["pid"] != end["pid"] or end["ticks"] <= start["ticks"]:
        raise RuntimeError("Invalid process CPU interval")
    return {
        "ns": elapsed,
        "ticks": end["ticks"] - start["ticks"],
        "allocated": end["allocated"] - start["allocated"],
    }


def opened(
    stack,
    root,
    directory,
    label,
    engine,
    prepared,
    reference,
    trace=False,
    wire=False,
    keys=KEYS,
):
    """Start one disposable indexed fixture and verify both the layout and result contract."""
    folder = root / "conditions" / label
    binaries = folder / "src/Fulfillment.Application/bin/Release/net10.0"
    if (binaries / "dto-control").exists() != (label == "cohesive"):
        raise ValueError("Wrong response strategy")
    if (binaries / "flat-control").exists() != (label == "flat"):
        raise ValueError("Wrong query strategy")
    if (binaries / "grouped-control").exists() != (label == "grouped"):
        raise ValueError("Wrong aggregation strategy")
    if (binaries / "decode-control").exists() != (
        label == "decode" and not (root / "readers.json").exists()
    ):
        raise ValueError("Wrong singleton decoding strategy")
    seed = directory / "seed.json"
    data, expected = fixture(COUNTS)
    dump(seed, data)
    meta = {
        "binaries": {p.name: sha(p) for p in sorted(binaries.glob("*.dll"))},
        "seed": sha(seed),
    }

    def expand(pg, container):
        """Run the same shuffled expansion on both backends before Kestrel starts."""
        layout = (
            control(pg, "expand")
            if pg
            else json.loads(capture("node", root / "native.mjs", container))
        )
        if any(layout[k] != v for k, v in expanded_counts().items()):
            raise ValueError("Invalid scaled fixture")
        meta["layout"] = layout

    client, pg, version = stack.enter_context(
        application(
            folder,
            directory / label,
            seed,
            engine,
            prepared,
            setup=expand,
            trace_samples=trace,
        )
    )
    meta["version"] = version
    if pg and (root / "readers.json").exists():
        control(pg, "trace")
        check(client, {"small": expected["small"]}, reference)
        meta["initial"] = control(pg, "stop")
    check(client, expected, reference)
    for j in range(WARM):
        key = keys[j % len(keys)]
        checked(client, key, reference[key])
    if pg:
        control(pg, "trace")
        checked(client, "small", reference["small"])
        protocol = control(pg, "stop")
        if protocol["executes"] != 1 or len(protocol["statements"]) != int(
            not prepared
        ):
            raise ValueError("Unexpected warm protocol")
        meta["protocol"] = protocol
        if wire:
            meta["transfer"] = {}
            for key in keys:
                control(pg, "wire")
                checked(client, key, reference[key])
                meta["transfer"][key] = control(pg, "stop")["wire"]
    return client, meta


def schedule(labels=LABELS, keys=KEYS):
    """Rotate and reverse order to balance positions and vary fixture order."""
    for i in range(10 if len(labels) == 5 else 12):
        start = i % len(labels)
        order = labels[start:] + labels[:start]
        for key in keys if i % 2 else keys[::-1]:
            for label in order if (i // len(labels)) % 2 else order[::-1]:
                yield label, key


def measure(
    root,
    out,
    engine,
    prepared,
    reference,
    labels=LABELS,
    wire=False,
    keys=KEYS,
    inspect_plans=False,
):
    """Time only untraced hosts. Keep all samples and CPU deltas for paired review."""
    name = "prepared" if prepared else "default"
    directory = out / name
    directory.mkdir()
    with ExitStack() as stack:
        hosts = {
            label: opened(
                stack,
                root,
                directory,
                label,
                engine,
                prepared,
                reference,
                wire=wire,
                keys=keys,
            )
            for label in labels
        }
        inspect = prepared and (root / "readers.json").exists()
        for client, meta in hosts.values():
            if inspect:
                meta["before"] = prepared_snapshot(client)
            counters(client)
        samples = []
        for label, key in schedule(labels, keys):
            samples.append(
                {
                    "label": label,
                    "key": key,
                    **batch(hosts[label][0], key, reference, BATCH),
                }
            )
        for client, meta in hosts.values():
            if inspect:
                meta["after"] = prepared_snapshot(client)
            check(client, fixture(COUNTS)[1], reference)
        if inspect_plans:
            # EXPLAIN ANALYZE executes the lookup. Keep it outside both snapshots.
            plans = {}
            for label, (client, _) in hosts.items():
                client.request("GET", "/__probe/plan")
                response = client.getresponse()
                if response.status != 200:
                    raise RuntimeError(f"Prepared plan unavailable for {label}")
                plans[label] = json.loads(response.read())
            dump(out / "plans.json", plans)
        dump(
            out / f"{name}.json",
            {
                "engine": engine,
                "prepared": prepared,
                "hosts": {k: v[1] for k, v in hosts.items()},
                "samples": samples,
            },
        )
    print(name, "verified", flush=True)


def profile(root, out, engine, reference, labels=LABELS):
    """Record only the wide case between two markers on independent prepared hosts."""
    directory = out / "stacks"
    directory.mkdir()
    for label in labels:
        with ExitStack() as stack:
            client, meta = opened(
                stack, root, directory, label, engine, True, reference, trace=True
            )
            batch(client, "wide", reference, SAMPLED)
        dump(directory / f"{label}.json", meta)
        trace = directory / label / "sample.nettrace"
        summary = json.loads(
            capture("dotnet", root / "Stacks/bin/Release/net10.0/Stacks.dll", trace)
        )
        dump(directory / f"{label}-samples.json", summary)
        print(label, "trace complete", flush=True)


def check_protocol(host, prepared):
    """Reject changed preparation modes and multiple statements."""
    protocol = host["protocol"]
    if (
        protocol["executes"] != 1
        or len(protocol["statements"]) != int(not prepared)
        or len(protocol["binds"]) != 1
    ):
        raise ValueError("Unexpected preparation mode")
    return protocol


def stage_evidence(root, out, *extra):
    """Copy verification and provenance into a new collection before timing."""
    out.mkdir()
    for name in ("guard/checked.json", "boundaries/checked.json", "sdk.json", *extra):
        (out / name).parent.mkdir(exist_ok=True)
        shutil.copy2(root / name, out / name)


def check_guards(out, engine, base, labels):
    """Check the candidate adapter and every boundary response before reporting."""
    guard = read_json(out / "guard/checked.json")
    limits = read_json(out / "boundaries/checked.json")
    if (
        guard["engine"] != engine
        or limits["engine"] != engine
        or tuple(limits["labels"]) != labels
        or guard["database"] != base["version"]
        or limits["version"] != base["version"]
        or guard["adapterSha256"] != base["binaries"][ADAPTER]
        or guard["noFallback"] != ["missing", *COUNTS, "chunks"]
        or guard["rejectedLimits"] != guard_limits()["rejectedLimits"]
        or guard["transaction"] != guard_limits()["transaction"]
        or {k: v["status"] for k, v in limits["observations"].items()}
        != {
            f"bytes-{route}-{size}": status
            for route in ("availability", "details")
            for size, status in ((1000000, 200), (1000001, 422))
        }
    ):
        raise ValueError("Guard or limit mismatch")
