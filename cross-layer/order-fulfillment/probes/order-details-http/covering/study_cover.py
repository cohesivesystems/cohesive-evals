"""Compare the two reservation indexes on unchanged readers and controlled heap visibility."""

import argparse
import json
import shutil
from contextlib import ExitStack
from itertools import product
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json
from measure import KEYS, LABELS, open_hosts
from plans import explain
from profile_readers import WARM, batch, counters
from summary_cpu import summarize

from probe import control
from runprobe import COUNTS, check, checked

SIZE = 150
STATES = ("vacuum", "churn")
INDEXES = ("plain", "cover")
MODES = ("prepared", "default")


def schedule(reverse):
    """Reverse the visibility phases between trials, keeping each index crossover balanced."""
    for state in STATES[::-1] if reverse else STATES:
        pair = INDEXES if state == "vacuum" else INDEXES[::-1]
        order = pair + pair[::-1]
        for kind in order:
            yield state, kind


def rounds(i):
    """Rotate host order within each size and alternate the first size."""
    for j in range(4):
        for key in KEYS if (i + j) % 2 else KEYS[::-1]:
            for label in LABELS if (i + j) % 2 else LABELS[::-1]:
                yield label, key


def inspect(client, pg, host, prepared, label, reference):
    """Check the hot execution mode and inspect both plans outside timed batches."""
    control(pg, "trace")
    checked(client, "small", reference["small"])
    trace = control(pg, "stop")
    original = host["trace"]["statements"]
    if trace["executes"] != 1 or trace["statements"] != ([] if prepared else original):
        raise ValueError("Unexpected warm protocol")
    (sql,) = original
    return {
        key: control(pg, "prepared " + json.dumps({"sql": sql, "key": key}))
        if prepared
        else explain(pg, sql, key, label == "conventional")
        for key in KEYS
    }


def run(root, directory, prepared, reverse, reference):
    """Rebuild only the index between blocks. Keep both databases and services alive."""
    directory.mkdir()
    with ExitStack() as stack:
        hosts, expected, result = open_hosts(
            stack, root, directory, prepared, reference, LABELS
        )
        for client, pg in hosts.values():
            control(pg, "vacuum")
            for j in range(WARM):
                key = KEYS[j % 2]
                checked(client, key, reference[key])
            counters(client)
        last = None
        for i, (state, kind) in enumerate(schedule(reverse)):
            block = {
                "state": state,
                "kind": kind,
                "layouts": {},
                "plans": {},
                "samples": [],
            }
            for label, (client, pg) in hosts.items():
                if state != last:
                    changed = control(pg, state)
                    if state == "churn":
                        result["hosts"][label]["changed"] = changed
                block["layouts"][label] = control(pg, kind)
                check(client, expected, reference)
                for j in range(120):
                    key = KEYS[j % 2]
                    checked(client, key, reference[key])
                block["plans"][label] = inspect(
                    client, pg, result["hosts"][label], prepared, label, reference
                )
            for label, key in rounds(i):
                block["samples"].append(
                    {
                        "label": label,
                        "key": key,
                        **batch(hosts[label][0], key, reference, SIZE),
                    }
                )
            result["blocks"].append(block)
            last = state
            print(directory.name, i, state, kind, flush=True)
        for client, _ in hosts.values():
            check(client, expected, reference)
        return result


def collect(root, out):
    """Use fresh hosts per trial and mode, checking every body against shared references."""
    out.mkdir()
    shutil.copy2(root / "sdk.json", out / "sdk.json")
    reference = {}
    for trial in ("first", "second"):
        reverse = trial == "second"
        for mode in MODES[::-1] if reverse else MODES:
            name = f"{trial}-{mode}"
            result = run(root, out / name, mode == "prepared", reverse, reference)
            dump(out / f"{name}.json", result)


def nodes(plan):
    """Walk an EXPLAIN tree, including bitmap index children."""
    yield plan
    for child in plan.get("Plans", []):
        yield from nodes(child)


def scan_metrics(explanation, table, key, prepared):
    """Validate cardinalities and record the planner's actual reservation access path."""
    root = explanation["Plan"]
    (scan,) = [node for node in nodes(root) if node.get("Relation Name") == table]
    if any(
        n["Actual Rows"] != COUNTS[key] or n["Actual Loops"] != 1 for n in (root, scan)
    ):
        raise ValueError("Unexpected query cardinality")
    if prepared and explanation["generic"] < 1:
        raise ValueError("Expected a warmed generic statement")
    if not any(n.get("Index Name") == "reservations_by_order" for n in nodes(scan)):
        raise ValueError("Reservation index unused")
    return {
        "scan": scan["Node Type"],
        "hits": scan["Shared Hit Blocks"],
        "reads": scan["Shared Read Blocks"],
        "heapFetches": scan.get("Heap Fetches"),
    }


def verify_trial(data, base, reverse, prepared):
    """Reject changes in the fixtures, binaries, query protocol or crossover schedule."""
    if (
        data["prepared"] != prepared
        or data["seed"] != base["seed"]
        or data["hosts"] != base["hosts"]
        or set(data["hosts"]) != set(LABELS)
    ):
        raise ValueError("Unexpected hosts, seed or mode")
    if [(b["state"], b["kind"]) for b in data["blocks"]] != list(schedule(reverse)):
        raise ValueError("Bad crossover order")
    for i, b in enumerate(data["blocks"]):
        if [(s["label"], s["key"]) for s in b["samples"]] != list(rounds(i)):
            raise ValueError("Unbalanced batches")
    for label, host in data["hosts"].items():
        table, identity = (
            ("reservations", "id")
            if label == "conventional"
            else ("cohesive_reservations", "reservation_id")
        )
        ddl = f"CREATE INDEX reservations_by_order ON public.{table} USING btree (order_id)"
        if (
            host["layout"] != {"ddl": ddl, "reservations": 35805, "parents": 4102}
            or host["trace"]["executes"] != 1
            or not host["binaries"]
        ):
            raise ValueError("Bad fixture")
        heaps = {}
        for block in data["blocks"]:
            state = block["state"]
            layout = block["layouts"][label]
            suffix = (
                f" INCLUDE ({identity}, sku, quantity)"
                if block["kind"] == "cover"
                else ""
            )
            if layout["ddl"] != ddl + suffix or layout["indexBytes"] <= 0:
                raise ValueError("Bad index")
            if heaps.setdefault(state, layout["heapBytes"]) != layout["heapBytes"]:
                raise ValueError("Heap size changed during comparison")
            if state == "vacuum":
                if layout["visible"] != layout["pages"]:
                    raise ValueError("Incomplete vacuum")
            elif not (
                0 < host["changed"] <= layout["pages"]
                and layout["visible"] < layout["pages"]
            ):
                raise ValueError("Missing background writes")


def measurement(blocks, label, key, prepared):
    """Combine eight equal batches, preserving both observations of the plan and layout."""
    table = "reservations" if label == "conventional" else "cohesive_reservations"
    batches = [
        s
        for b in blocks
        for s in b["samples"]
        if (s["label"], s["key"]) == (label, key)
    ]
    return {
        "reader": label,
        "key": key,
        "medianBatchUs": median(median(s["ns"]) for s in batches) / 1000,
        **summarize(batches, SIZE),
        "plans": [
            {
                **b["layouts"][label],
                **scan_metrics(b["plans"][label][key], table, key, prepared),
            }
            for b in blocks
        ],
    }


def report(out):
    """Compute per-trial medians from validated crossover blocks."""
    base = read_json(out / "first-prepared.json")
    rows = []
    for trial, mode in product(("first", "second"), MODES):
        data = read_json(out / f"{trial}-{mode}.json")
        verify_trial(data, base, trial == "second", mode == "prepared")
        for state, kind in dict.fromkeys(schedule(False)):
            blocks = [
                b for b in data["blocks"] if (b["state"], b["kind"]) == (state, kind)
            ]
            for label, key in product(LABELS, KEYS):
                rows.append(
                    {
                        "trial": trial,
                        "mode": mode,
                        "state": state,
                        "index": kind,
                        **measurement(blocks, label, key, data["prepared"]),
                    }
                )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not args.verify:
        collect(Path.cwd(), args.out.resolve())
    summary = report(args.out)
    path = args.out / "summary.json"
    if args.verify:
        if summary != read_json(path):
            raise ValueError("Stale covering index summary")
        print(f"Verified {len(summary)} measurements")
    else:
        dump(path, summary)
