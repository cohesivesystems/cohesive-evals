"""Compare prepared Order Details readers or partition collations with conventional C#."""

import argparse
import shutil
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json
from compare_factor import PROVIDER, check_protocol, metrics
from compare_rounds import TRIALS, compare
from profile_readers import BATCH, KEYS, WARM, measure, schedule

from probe import AUTO_PREPARE_MIN_USAGES, plan_nodes
from runprobe import COUNTS

ADAPTER = "Cohesive.Adapters.Postgres.dll"


def cases(out):
    """Include random hex IDs for ordering and partition experiments."""
    return (
        (*KEYS, "random")
        if read_json(out / "sdk.json").get("experiment") in ("order", "partition")
        else KEYS
    )


def collect(root, out, engine):
    """Verify each response against shared references across fresh host sets."""
    out.mkdir()
    for name in (
        "guard/checked.json",
        "boundaries/checked.json",
        "sdk.json",
        "readers.json",
    ):
        (out / name).parent.mkdir(exist_ok=True)
        shutil.copy2(root / name, out / name)
    reference = {}
    partition = read_json(out / "sdk.json").get("experiment") == "partition"
    if partition and engine != "native":
        raise ValueError("Partition comparison requires native PostgreSQL")
    for name in TRIALS:
        folder = out / name
        folder.mkdir()
        measure(
            root,
            folder,
            engine,
            True,
            reference,
            PROVIDER,
            wire=True,
            keys=cases(out),
            inspect_plans=partition,
        )


def checked_hosts(data, keys):
    """Check one prepared execution per timed request before comparing stable inputs."""
    engine = data["engine"]
    if engine not in ("pglite", "native"):
        raise ValueError("Unknown database engine")
    result = {}
    for label, raw in data["hosts"].items():
        host = dict(raw)
        # Earlier WebAssembly trials recorded protocol frames alone.
        if engine == "pglite" and "before" not in host and "after" not in host:
            result[label] = host
            continue
        if "before" not in host or "after" not in host:
            raise ValueError("Missing prepared statement snapshot")
        before, after = host.pop("before").copy(), host.pop("after").copy()
        start = [before.pop(k) for k in ("generic", "custom")]
        end = [after.pop(k) for k in ("generic", "custom")]
        calls = BATCH * sum(reader == label for reader, _ in schedule(PROVIDER, keys))
        if (
            before != after
            or min(start) < 0
            or sum(start) < WARM - AUTO_PREPARE_MIN_USAGES
            or any(b < a for a, b in zip(start, end, strict=True))
            or sum(end) - sum(start) != calls
        ):
            raise ValueError("Prepared execution count mismatch")
        conventional = label == "conventional"
        if (
            before["types"] != ("text" if conventional else "text,text,boolean,boolean")
            or ("reservations" if conventional else "cohesive_reservations")
            not in before["sql"]
        ):
            raise ValueError("Unexpected lookup SQL or parameter types")
        if engine == "native":
            image = host["version"]
            if not before["server"].startswith(
                "PostgreSQL 17.10 "
            ) or not image.startswith("sha256:"):
                raise ValueError("Unexpected native server or image")
        elif (
            before["sql"] != host["initial"]["statements"][0]
            or before["server"] != host["version"]
        ):
            raise ValueError("PostgreSQL session disagrees with captured protocol")
        host["lookup"] = before
        result[label] = host
    return result


def check_hosts(out, hosts, engine="pglite"):
    """Require matched fixtures and binaries, allowing only the selected treatment."""
    manifest = read_json(out / "readers.json")
    base = hosts["direct"]
    guard = read_json(out / "guard/checked.json")
    limits = read_json(out / "boundaries/checked.json")
    if (
        guard["engine"] != engine
        or limits["engine"] != engine
        or tuple(hosts) != PROVIDER
        or tuple(limits["labels"]) != PROVIDER
        or guard["database"] != base["version"]
        or limits["version"] != base["version"]
        or guard["adapterSha256"] != base["binaries"][ADAPTER]
        or guard["noFallback"] != ["missing", *COUNTS, "chunks"]
        or guard["rejectedLimits"] != {"rows": 7, "bytes": 343}
        or guard["transaction"] != {"rows": 8, "bytes": 344}
        or {k: v["status"] for k, v in limits["observations"].items()}
        != {
            f"bytes-{route}-{size}": status
            for route in ("availability", "details")
            for size, status in ((1000000, 200), (1000001, 422))
        }
    ):
        raise ValueError("Guard or limit mismatch")
    keys = cases(out)
    for label, host in hosts.items():
        table = "reservations" if label == "conventional" else "cohesive_reservations"
        if (
            host["seed"] != base["seed"]
            or host["version"] != base["version"]
            or host["layout"]
            != {
                "ddl": f"CREATE INDEX reservations_by_order ON public.{table} USING btree (order_id)",
                "reservations": 35805,
                "parents": 4102,
            }
        ):
            raise ValueError("Unexpected query or fixture")
        if engine == "native":
            continue
        check_protocol(host, True)
        if host["initial"]["executes"] != 1 or len(host["initial"]["statements"]) != 1:
            raise ValueError("Unexpected initial SQL")
        for key in keys:
            wire = host["transfer"][key]
            if (
                wire["rows"] != COUNTS[key]
                or wire["rowBytes"] != base["transfer"][key]["rowBytes"]
                or wire["commands"][-1] != f"SELECT {COUNTS[key]}"
            ):
                raise ValueError("Invalid result transfer")
    if read_json(out / "sdk.json").get("experiment") == "partition":
        if engine != "native" or hosts["decode"] != base:
            raise ValueError("Partition comparison requires identical native readers")
        for label, collation in (("decode", "default"), ("direct", "C")):
            if manifest[label] != {
                "partitionCollation": collation,
                "adapterSha256": base["binaries"][ADAPTER],
            }:
                raise ValueError("Wrong partition reader configuration")
        return
    for label, version in (("direct", "fused"), ("decode", "baseline")):
        digest = hosts[label]["binaries"][ADAPTER]
        if manifest[label] != {"version": version, "adapterSha256": digest}:
            raise ValueError("Wrong reader configuration")
    prior = hosts["decode"]
    if prior["binaries"][ADAPTER] == base["binaries"][ADAPTER] or prior != {
        **base,
        "binaries": {**base["binaries"], ADAPTER: prior["binaries"][ADAPTER]},
    }:
        raise ValueError("The two builds must differ only in their reader adapter")


def partition_scans(plans):
    """Check live collations and cardinalities, returning each reader's order scan.

    The access path is an observation. A planner that chooses a different scan
    on a fresh run must still be able to produce an honest timing report.
    """
    expected = {
        "conventional": None,
        "decode": "default,default,default",
        "direct": "C,C,C",
    }
    if set(plans) != set(expected):
        raise ValueError("Missing or unexpected partition plan")
    scans = {}
    for label, collations in expected.items():
        entry = plans[label]
        if entry["partitions"] != collations:
            raise ValueError(f"Wrong partition collations for {label}")
        (explanation,) = entry["plan"]
        root = explanation["Plan"]
        table = "orders" if label == "conventional" else "cohesive_orders"
        (scan,) = [n for n in plan_nodes(root) if n.get("Relation Name") == table]
        if (
            root["Actual Rows"] != COUNTS["small"]
            or root["Actual Loops"] != 1
            or scan["Actual Rows"] != 1
            or scan["Actual Loops"] != 1
        ):
            raise ValueError(f"Unexpected order lookup cardinality for {label}")
        scans[label] = scan
    return scans


def report(out):
    """Verify balanced trials, retaining latency ratios paired by rotation and CPU counters."""
    first = read_json(out / "first/prepared.json")
    engine = first["engine"]
    partition = read_json(out / "sdk.json").get("experiment") == "partition"
    keys = cases(out)
    hosts = checked_hosts(first, keys)
    check_hosts(out, hosts, engine)
    times = {key: {label: [] for label in PROVIDER} for key in keys}
    trials = {}
    for trial in TRIALS:
        data = read_json(out / trial / "prepared.json")
        if partition:
            partition_scans(read_json(out / trial / "plans.json"))
        samples = data["samples"]
        if (
            checked_hosts(data, keys) != hosts
            or not data["prepared"]
            or data["engine"] != engine
            or [(s["label"], s["key"]) for s in samples]
            != list(schedule(PROVIDER, keys))
        ):
            raise ValueError("Changed input or unbalanced batches")
        trials[trial] = {}
        for key in keys:
            trials[trial][key] = {}
            for label in PROVIDER:
                trials[trial][key][label] = metrics(samples, label, key, True)
                times[key][label].extend(
                    median(s["ns"]) / 1000
                    for s in samples
                    if (s["label"], s["key"]) == (label, key)
                )
    return {
        **(
            {"engine": engine, "server": hosts["direct"]["lookup"]["server"]}
            if "lookup" in hosts["direct"]
            else {}
        ),
        "trials": trials,
        "comparisons": {
            key: {
                "medianBatchUs": {
                    label: median(values) for label, values in row.items()
                },
                "previousVsConventional": compare(row["decode"], row["conventional"]),
                "vsPrevious": compare(row["direct"], row["decode"]),
                "vsConventional": compare(row["direct"], row["conventional"]),
            }
            for key, row in times.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--engine", choices=("native", "pglite"), default=None)
    args = parser.parse_args()
    if not args.verify:
        collect(Path.cwd(), args.out.resolve(), args.engine or "pglite")
    result = report(args.out)
    if args.engine and args.engine != result.get("engine", "pglite"):
        raise ValueError("Wrong engine for this evidence")
    path = args.out / "summary.json"
    if args.verify:
        if result != read_json(path):
            raise ValueError("Stale prepared comparison")
        print("Verified three prepared trials")
    else:
        dump(path, result)
