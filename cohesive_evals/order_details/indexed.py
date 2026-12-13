"""Compare matching order indexes on the same live HTTP hosts using disposable PGlite databases."""

import json
from contextlib import ExitStack
from statistics import mean

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.fixture import (
    COUNTS,
    application,
    check,
    checked,
    control,
    expanded_counts,
    fixture,
    indexed_layout,
    request,
)
from cohesive_evals.order_details.plans import explain
from cohesive_evals.paired import batch_medians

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
        if any(layout[k] != v for k, v in expanded_counts().items()):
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
                    times.extend(
                        batch_medians(block["samples"], label, key, batches=6, count=30)
                    )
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
            if host["layout"] != indexed_layout(label):
                raise ValueError("Different order index or fixture")
    return {name: summarize(data) for name, data in trials.items()}
