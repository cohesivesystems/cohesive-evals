"""Time serialized HTTP calls, verifying every payload outside the timed interval."""

import argparse
import hashlib
import json
import platform
import time
from contextlib import ExitStack
from pathlib import Path
from statistics import mean, median

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture

from probe import application, control, fixture, request

LABELS = ("conventional", "cohesive", "direct")
STREAMING = ("conventional", "cohesive", "stream", "direct")
COUNTS = {
    "empty": 0,
    "small": 8,
    "wide": 512,
    "random": 512,
    "unicode": 4,
    "limit": 1000,
    "over": 1001,
}
TIMED = ("empty", "small", "wide", "random")


def services(conditions):
    """Include the streaming-only control when the experimental copy exists."""
    if (conditions / "grouped").is_dir():
        return ("conventional", "flat", "grouped", "decode", "direct")
    if (conditions / "decode").is_dir():
        return ("conventional", "decode", "direct")
    if (conditions / "flat").is_dir():
        return ("conventional", "cohesive", "flat", "direct")
    if (conditions.parent / "lowering.json").exists():
        return ("conventional", "prior", "equality", "limit", "direct")
    return STREAMING if (conditions / "stream").is_dir() else LABELS


def checked(connection, key, reference):
    """Measure the HTTP request and fully buffered response, excluding equality checks."""
    before = time.perf_counter_ns()
    result = request(connection, key)
    elapsed = time.perf_counter_ns() - before
    if result != reference:
        raise ValueError(f"Changed response for {key}, status {result[0]}")
    return elapsed


def check(connection, expected, reference):
    """Validate each HTTP response against the independently generated hierarchy and across hosts."""
    for key, target in expected.items():
        status, body = request(connection, key)
        if (status, json.loads(body) if body else None) != target:
            raise ValueError(
                f"Wrong response for {key}, status {status}, length {len(body)}"
            )
        if reference.setdefault(key, (status, body)) != (status, body):
            raise ValueError(f"Wire mismatch on {key}")


def run_probe(conditions, output, engine, prepare):
    """Start isolated services and retain a completed result only if all checks pass."""
    output.mkdir()
    arms = services(conditions)
    seed, expected = fixture(COUNTS)
    seed_path = output / "seed.json"
    dump(seed_path, seed)
    meta = {
        "engine": engine,
        "autoPrepare": prepare,
        "seedSha256": sha(seed_path),
        "dotnet": capture("dotnet", "--version"),
        "node": capture("node", "--version") if engine == "pglite" else None,
        "system": platform.system(),
        "arch": platform.machine(),
        "binaries": {},
        "database": {},
        "warmupCalls": {},
        "trace": {},
    }
    reference = {}
    clients = {}
    servers = {}
    with ExitStack() as stack:
        for label in arms:
            folder = conditions / label
            dlls = folder / "src/Fulfillment.Application/bin/Release/net10.0"
            meta["binaries"][label] = {
                f.name: sha(f) for f in sorted(dlls.glob("*.dll"))
            }
            client, pg, version = stack.enter_context(
                application(folder, output / label, seed_path, engine, prepare)
            )
            clients[label] = client
            servers[label] = pg
            meta["database"][label] = version
            check(client, expected, reference)
            if pg is None:
                checked(client, "small", reference["small"])
                continue
            control(pg, "trace")
            checked(client, "small", reference["small"])
            trace = control(pg, "stop")
            if (
                len(trace["statements"]) != 1
                or trace["executes"] != 1
                or len(trace["binds"]) != 1
            ):
                raise ValueError(f"Expected one native statement on {label}")
            meta["trace"][label] = trace
            print("verified", label, flush=True)
        if engine == "pglite" and (conditions.parent / "sql-variants.json").exists():
            before, after = (meta["trace"][label] for label in ("cohesive", "direct"))
            if (
                before["binds"] != after["binds"]
                or before["statements"] == after["statements"]
            ):
                raise ValueError("Expected different SQL with identical binds")
        elif engine == "pglite" and any(
            meta["trace"][label] != meta["trace"]["cohesive"] for label in arms[1:]
        ):
            raise ValueError("Diagnostic changed SQL or bindings")
        meta["responses"] = {
            k: {"status": s, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest()}
            for k, (s, b) in reference.items()
        }
        for label, client in clients.items():
            deadline = time.monotonic() + 3
            calls = 0
            while time.monotonic() < deadline or calls < 800:
                for key in TIMED:
                    checked(client, key, reference[key])
                    calls += 1
            meta["warmupCalls"][label] = calls
            print("warm", label, calls, flush=True)
        meta["warmedProtocol"] = {}
        for label, pg in servers.items():
            if pg is None:
                continue
            control(pg, "trace")
            checked(clients[label], "small", reference["small"])
            trace = control(pg, "stop")
            if trace["executes"] != 1 or len(trace["statements"]) != int(not prepare):
                raise ValueError(f"Unexpected prepared statement state for {label}")
            meta["warmedProtocol"][label] = {
                "executes": trace["executes"],
                "parses": len(trace["statements"]),
            }
        samples = []
        for repeat in range(2 * len(arms)):
            start = repeat % len(arms)
            labels = arms[start:] + arms[:start]
            if repeat >= len(arms):
                labels = labels[::-1]
            start = repeat % len(TIMED)
            for key in TIMED[start:] + TIMED[:start]:
                for label in labels:
                    elapsed = [
                        checked(clients[label], key, reference[key]) for _ in range(60)
                    ]
                    samples.append(
                        {"repeat": repeat, "key": key, "label": label, "ns": elapsed}
                    )
                    print(
                        repeat, key, label, round(median(elapsed) / 1000, 1), flush=True
                    )
        for client in clients.values():
            check(client, expected, reference)
    dump(output / "samples.json", samples)
    meta["samplesSha256"] = sha(output / "samples.json")
    meta["mediansUs"] = {
        key: {
            label: [
                median(r["ns"]) / 1000
                for r in samples
                if r["key"] == key and r["label"] == label
            ]
            for label in arms
        }
        for key in TIMED
    }
    meta["meanUs"] = {
        k: {l: mean(v) for l, v in row.items()} for k, row in meta["mediansUs"].items()
    }
    dump(output / "results.json", meta)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("conditions", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    run_probe(
        args.conditions.resolve(), args.output.resolve(), args.engine, args.prepare
    )
