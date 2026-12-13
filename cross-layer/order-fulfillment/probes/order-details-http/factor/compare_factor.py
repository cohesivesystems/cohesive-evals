"""Verify grouped, keyed or compact projection trials against their matched controls."""

import argparse
import shutil
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json
from factor_plans import replay, summarize_plans
from profile_readers import BATCH, KEYS, measure, schedule
from summary_cpu import summarize

from runprobe import COUNTS, services

LABELS = ("conventional", "cohesive", "flat", "direct")
PROVIDER = ("conventional", "decode", "direct")
KEYED = ("conventional", "flat", "grouped", "decode", "direct")


def collect(root, out, engine):
    """Retain identity and guard results together with both untraced trials."""
    out.mkdir()
    for name in ("guard/checked.json", "boundaries/checked.json", "sdk.json"):
        (out / name).parent.mkdir(exist_ok=True)
        shutil.copy2(root / name, out / name)
    if (root / "flatten").exists():
        dump(out / "experiment.json", {"flattenJoins": True})
    reference = {}
    for prepared in (True, False):
        measure(
            root,
            out,
            engine,
            prepared,
            reference,
            services(root / "conditions"),
            wire=True,
        )
    if engine == "pglite":
        replay(root, out)


def report(out):
    """Verify host identities, limits, physical layouts and sample schedules."""
    guard = read_json(out / "guard/checked.json")
    limits = read_json(out / "boundaries/checked.json")
    base = read_json(out / "prepared.json")
    engine = base["engine"]
    flatten = (out / "experiment.json").exists()
    if flatten and read_json(out / "experiment.json") != {"flattenJoins": True}:
        raise ValueError("Unknown experiment")
    keyed = "grouped" in base["hosts"]
    provider = "decode" in base["hosts"] and not keyed
    labels = PROVIDER if provider else KEYED if keyed else LABELS
    grouped = "grouped" if keyed else "direct"
    direct = base["hosts"]["direct"]
    if (
        guard["engine"] != engine
        or limits["engine"] != engine
        or guard["database"] != direct["version"]
        or limits["version"] != direct["version"]
        or guard["adapterSha256"]
        != direct["binaries"]["Cohesive.Adapters.Postgres.dll"]
        or guard["noFallback"] != ["missing", *COUNTS, "chunks"]
        or guard["rejectedLimits"] != {"rows": 7, "bytes": 343}
        or guard["transaction"] != {"rows": 8, "bytes": 344}
        or tuple(limits["labels"]) != labels
        or {k: v["status"] for k, v in limits["observations"].items()}
        != {
            f"bytes-{route}-{size}": status
            for route in ("details", "availability")
            for size, status in ((1000000, 200), (1000001, 422))
        }
    ):
        raise ValueError("Guard or response boundary mismatch")
    result = {"engine": engine}
    if flatten:
        if not provider:
            raise ValueError("Expected matched provider controls")
        result["flattenJoins"] = True
    for mode in ("prepared", "default"):
        trial = read_json(out / f"{mode}.json")
        prepared = mode == "prepared"
        hosts = trial["hosts"]
        records = trial["samples"]
        if (
            trial["prepared"] != prepared
            or trial["engine"] != engine
            or set(hosts) != set(labels)
            or (
                not provider
                and hosts["flat"] != hosts["decode" if keyed else "cohesive"]
            )
            or [(s["label"], s["key"]) for s in records] != list(schedule(labels))
        ):
            raise ValueError("Host, mode or crossover mismatch")
        for label, h in hosts.items():
            table = (
                "reservations" if label == "conventional" else "cohesive_reservations"
            )
            if (
                h["seed"] != direct["seed"]
                or h["version"] != direct["version"]
                or h["binaries"] != base["hosts"][label]["binaries"]
                or (label != "conventional" and h["binaries"] != direct["binaries"])
                or h["layout"]
                != {
                    "parents": 4102,
                    "reservations": 35805,
                    "ddl": f"CREATE INDEX reservations_by_order ON public.{table} USING btree (order_id)",
                }
            ):
                raise ValueError("Input, binary or index mismatch")
            if engine == "pglite" and not provider:
                check_wire(h, hosts["flat"], label, prepared, grouped)
        if engine == "pglite" and provider:
            check_compact(hosts, prepared, flatten)
        result[mode] = {
            key: {
                label: {
                    **metrics(records, label, key, keyed or provider),
                    **host.get("transfer", {}).get(key, {}),
                }
                for label, host in hosts.items()
            }
            for key in KEYS
        }
    if engine == "pglite":
        result["preparedExplainMedianMs"] = summarize_plans(out, keyed, provider)
    return result


def metrics(records, label, key, include_range):
    """Preserve the historical mean and add a robust latency estimate for the new trials."""
    batches = [s for s in records if (s["label"], s["key"]) == (label, key)]
    result = summarize(batches, BATCH)
    if include_range:
        times = [median(s["ns"]) / 1000 for s in batches]
        result.update(
            medianBatchUs=median(times), minBatchUs=min(times), maxBatchUs=max(times)
        )
    return result


def check_compact(hosts, prepared, flatten=False):
    """Check the terminal projection, bindings and two five-byte marker removals per joined row."""
    for label, host in hosts.items():
        check_protocol(host, prepared)
        for key in KEYS:
            wire = host["transfer"][key]
            if (
                wire["rows"] != COUNTS[key]
                or wire["commands"][-1] != f"SELECT {COUNTS[key]}"
                or not 0 < wire["rowBytes"] <= wire["responseBytes"]
            ):
                raise ValueError(f"Unexpected transfer on {label}")
    before = hosts["decode"]
    after = hosts["direct"]
    if flatten:
        check_flattened(before["protocol"], after["protocol"], prepared)
        for key in KEYS:
            if len({h["transfer"][key]["rowBytes"] for h in hosts.values()}) != 1:
                raise ValueError("Flattening changed result bytes")
        return
    if before["protocol"]["binds"] != after["protocol"]["binds"]:
        raise ValueError("Input parameter mismatch")
    if not prepared:
        sql = before["protocol"]["statements"][0]
        fields, separator, source = sql.partition(" FROM (")
        columns = fields.split(", ")
        if (
            not separator
            or len(columns) != 8
            or any(
                not field.startswith('bounded_result."__presence__')
                for field in columns[-2:]
            )
        ):
            raise ValueError("Missing outer join markers in control")
        expected = ", ".join(columns[:-2]) + separator + source
        if after["protocol"]["statements"] != [expected]:
            raise ValueError(
                "Presence columns were not removed from the bounded statement"
            )
    for key in KEYS:
        size = after["transfer"][key]["rowBytes"]
        if (
            size != hosts["conventional"]["transfer"][key]["rowBytes"]
            or before["transfer"][key]["rowBytes"] - size != 10 * COUNTS[key]
        ):
            raise ValueError("Wrong compact result size")


def bind_values(protocol):
    """Read non-null values from the single captured PostgreSQL Bind frame."""
    (encoded,) = protocol["binds"]
    data = bytes.fromhex(encoded)
    if data[:1] != b"B" or int.from_bytes(data[1:5]) != len(data) - 1:
        raise ValueError("Invalid Bind frame")
    # Skip the portal and statement names, then per-parameter format codes.
    offset = data.index(0, data.index(0, 5) + 1) + 1
    offset += 2 + 2 * int.from_bytes(data[offset : offset + 2])
    count = int.from_bytes(data[offset : offset + 2])
    offset += 2
    values = []
    for _ in range(count):
        length = int.from_bytes(data[offset : offset + 4])
        offset += 4
        if offset + length > len(data):
            raise ValueError("Invalid Bind value")
        values.append(data[offset : offset + length])
        offset += length
    return values


def check_flattened(before, after, prepared):
    """Verify both lookup inputs, removed marker constants and the bounded join shape."""
    expected = [b"small", b"local"]
    if (
        bind_values(before) != expected + [bytes([1])] * 2
        or bind_values(after) != expected
    ):
        raise ValueError("Wrong flattened lookup inputs")
    if prepared:
        return
    (control,) = before["statements"]
    (sql,) = after["statements"]
    if (
        "FROM (" not in control
        or sql.count("SELECT ") != 1
        or sql.count("LEFT JOIN ") != 2
        or sql.count('COLLATE "C"') != 8
        or not all(term in sql for term in ('"partition_key"', "$1", "$2"))
        or "$3" in sql
        or not sql.endswith(" LIMIT 2147483647")
    ):
        raise ValueError("Expected a single bounded lookup with two left joins")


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


def check_wire(host, flat, label, prepared, grouped):
    """Require the expected outer wrapper and result row count."""
    protocol = check_protocol(host, prepared)
    if label in (grouped, "direct"):
        if protocol["binds"] != flat["protocol"]["binds"]:
            raise ValueError("Different input bindings")
        if not prepared:
            sql = protocol["statements"][0]
            if (
                sql.count("array_agg(") != (6 if label == grouped else 0)
                or (
                    label != grouped
                    and sql.count("CASE WHEN row_number() OVER () = 1") != 2
                )
                or flat["protocol"]["statements"][0] not in sql
            ):
                raise ValueError("Wrong factored query")
    for key in KEYS:
        transfer = host["transfer"][key]
        if label == "direct" and label != grouped:
            # Each omitted parent has the UTF-8 order ID and the status Submitted.
            saved = (COUNTS[key] - 1) * (len(key.encode()) + len("Submitted"))
            if flat["transfer"][key]["rowBytes"] - transfer["rowBytes"] != saved:
                raise ValueError("Unexpected singleton parent transfer")
        if (
            transfer["rows"] != (1 if label == grouped else COUNTS[key])
            or transfer["commands"][-1] != f"SELECT {transfer['rows']}"
            or not 0 < transfer["rowBytes"] <= transfer["responseBytes"]
        ):
            raise ValueError("Wrong PostgreSQL result size")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    args = parser.parse_args()
    if not args.verify:
        collect(Path.cwd(), args.out.resolve(), args.engine)
    summary = report(args.out)
    path = args.out / "summary.json"
    if args.verify:
        if read_json(path) != summary:
            raise ValueError("Summary mismatch")
        print("Verified", path)
    else:
        dump(path, summary)
