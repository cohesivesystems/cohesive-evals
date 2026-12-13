"""Compare matching order indexes on the same live HTTP hosts using disposable PGlite databases."""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from statistics import mean, median

from cohesive_evals.evidence import dump, read_json, sha
from plans import explain

from probe import application, control, fixture, request
from runprobe import COUNTS, check, checked

LABELS = ("conventional", "direct")
KEYS = ("small", "wide")
BLOCKS = ("index", "scan", "scan", "index")


def open_hosts(stack, root, directory, prepared, reference, labels):
    """Seed matched hosts, check results, and capture the first query before auto-prepare."""
    seed = directory / "seed.json"
    data, expected = fixture(COUNTS)
    dump(seed, data)
    result = {"seed": sha(seed), "prepared": prepared, "hosts": {}, "blocks": []}
    hosts = {}
    for label in labels:
        folder = root / "conditions" / label
        client, pg, version = stack.enter_context(
            application(
                folder, directory / f"{label}-{prepared}", seed, "pglite", prepared
            )
        )
        hosts[label] = client, pg
        layout = control(pg, "expand")
        if layout["reservations"] != 35805 or layout["parents"] != 4102:
            raise ValueError(layout)
        control(pg, "trace")
        if request(client, "small")[0] != 200:
            raise ValueError("Trace request failed")
        trace = control(pg, "stop")
        check(client, expected, reference)
        result["hosts"][label] = {
            "layout": layout,
            "version": version,
            "trace": trace,
            "binaries": {
                p.name: sha(p)
                for p in sorted(
                    (folder / "src/Fulfillment.Application/bin/Release/net10.0").glob(
                        "*.dll"
                    )
                )
            },
        }
    return hosts, expected, result


def run(root, prepared, reference, labels=LABELS, blocks=BLOCKS, initial_warmup=120):
    """Alternate layouts in balanced blocks, checking wire equality and actual plans."""
    with ExitStack() as stack:
        hosts, expected, result = open_hosts(
            stack, root, root, prepared, reference, labels
        )
        for i, mode in enumerate(blocks):
            block = {"mode": mode, "plans": {}, "samples": []}
            for label, (client, pg) in hosts.items():
                if control(pg, mode)["indexed"] != (mode == "index"):
                    raise ValueError(mode)
                check(client, expected, reference)
                for j in range(initial_warmup if i == 0 else 120):
                    key = KEYS[j % 2]
                    checked(client, key, reference[key])
                control(pg, "trace")
                checked(client, "small", reference["small"])
                trace = control(pg, "stop")
                original = result["hosts"][label]["trace"]
                if trace["executes"] != 1 or trace["statements"] != (
                    [] if prepared else original["statements"]
                ):
                    raise ValueError("Unexpected warmed protocol")
                (sql,) = original["statements"]
                plans = {}
                for key in KEYS:
                    plans[key] = (
                        control(pg, "prepared " + json.dumps({"sql": sql, "key": key}))
                        if prepared
                        else explain(pg, sql, key, label == "conventional")
                    )
                block["plans"][label] = plans
            for repeat in range(6 if labels == LABELS else 2 * len(labels)):
                start = repeat % len(labels) if labels != LABELS else 0
                order = labels[start:] + labels[:start]
                reverse = (
                    (repeat + i) % 2 == 0 if labels == LABELS else repeat >= len(labels)
                )
                for key in KEYS if repeat % 2 else KEYS[::-1]:
                    for label in order[::-1] if reverse else order:
                        times = [
                            checked(hosts[label][0], key, reference[key])
                            for _ in range(30)
                        ]
                        block["samples"].append(
                            {"key": key, "label": label, "ns": times}
                        )
            result["blocks"].append(block)
            print(prepared, i, mode, flush=True)
    return result


def summarize(data):
    """Recompute equally weighted round medians and verify layout, cardinality and sample counts."""
    rows = []
    if tuple(b["mode"] for b in data["blocks"]) != BLOCKS:
        raise ValueError("Bad block order")
    for label in LABELS:
        for key in KEYS:
            row = {"label": label, "key": key}
            for mode in ("scan", "index"):
                times = []
                for block in data["blocks"]:
                    if block["mode"] != mode:
                        continue
                    plan = block["plans"][label][key]["Plan"]
                    if plan["Actual Rows"] != COUNTS[key] or (
                        "reservations_by_order" in json.dumps(plan)
                    ) != (mode == "index"):
                        raise ValueError((label, key, mode))
                    batches = [
                        s["ns"]
                        for s in block["samples"]
                        if s["label"] == label and s["key"] == key
                    ]
                    if len(batches) != 6 or any(
                        len(b) != 30 or min(b) <= 0 for b in batches
                    ):
                        raise ValueError("Invalid samples")
                    times.extend(median(b) / 1000 for b in batches)
                row[mode] = mean(times)
            row["speedup"] = row["scan"] / row["index"]
            rows.append(row)
    return rows


def report(evidence):
    """Verify both protocol modes use identical builds and fixture, then summarize raw timings."""
    trials = {
        name: read_json(evidence / f"{name}.json") for name in ("prepared", "default")
    }
    if (
        trials["prepared"]["hosts"] != trials["default"]["hosts"]
        or trials["prepared"]["seed"] != trials["default"]["seed"]
    ):
        raise ValueError("Fixture or host mismatch")
    for name, trial in trials.items():
        if trial["prepared"] != (name == "prepared"):
            raise ValueError("Protocol mismatch")
        for label, host in trial["hosts"].items():
            table = (
                "reservations" if label == "conventional" else "cohesive_reservations"
            )
            if host["layout"] != {
                "ddl": f"CREATE INDEX reservations_by_order ON public.{table} USING btree (order_id)",
                "reservations": 35805,
                "parents": 4102,
            }:
                raise ValueError("Different order index or fixture")
    return {name: summarize(data) for name, data in trials.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", type=Path, help="Recompute and compare a retained summary"
    )
    args = parser.parse_args()
    if args.verify:
        if report(args.verify) != read_json(args.verify / "summary.json"):
            raise ValueError("Summary changed")
    else:
        root = Path.cwd()
        evidence = root / "results"
        evidence.mkdir()
        reference = {}
        for prepared in (True, False):
            name = "prepared" if prepared else "default"
            dump(evidence / f"{name}.json", run(root, prepared, reference))
        dump(evidence / "summary.json", report(evidence))
