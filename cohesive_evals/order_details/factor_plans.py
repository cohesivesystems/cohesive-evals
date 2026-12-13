"""Replay prepared queries in isolated indexed PGlite hosts, outside the HTTP trial."""

import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.fixture import (
    COUNTS,
    application,
    check,
    checked,
    control,
    fixture,
)


def replay(root, out):
    """Match each first parse to the measured SQL before inspecting its prepared plan."""
    trial = read_json(out / "default.json")
    result = {}
    data, expected = fixture(COUNTS)
    reference = {}
    labels = (
        ("flat", "grouped", "direct")
        if "grouped" in trial["hosts"]
        else ("flat", "direct")
    )
    if "flat" not in trial["hosts"]:
        labels = ("conventional", "decode", "direct")
    for label in labels:
        host = trial["hosts"][label]
        folder = root / "conditions" / label
        with TemporaryDirectory(dir=root) as scratch:
            seed = Path(scratch) / "seed.json"
            dump(seed, data)
            binaries = folder / "src/Fulfillment.Application/bin/Release/net10.0"
            if (
                sha(seed) != host["seed"]
                or {p.name: sha(p) for p in binaries.glob("*.dll")} != host["binaries"]
            ):
                raise ValueError("Plan replay inputs changed")
            with application(folder, Path(scratch) / label, seed, "pglite", True) as (
                client,
                pg,
                version,
            ):
                if (
                    version != host["version"]
                    or control(pg, "expand") != host["layout"]
                ):
                    raise ValueError("Plan replay database changed")
                control(pg, "trace")
                check(client, {"small": expected["small"]}, reference)
                trace = control(pg, "stop")
                if trace != host["protocol"]:
                    raise ValueError("Plan replay SQL or bindings changed")
                check(client, expected, reference)
                for i in range(120):
                    key = ("small", "wide")[i % 2]
                    checked(client, key, reference[key])
                command = "prepared " + json.dumps(
                    {"sql": trace["statements"][0], "key": "wide"}
                )
                runs = [control(pg, command) for _ in range(25)]
                result[label] = {
                    "example": runs[0],
                    "executionMs": [r["Execution Time"] for r in runs[1:]],
                }
    dump(out / "plans.json", result)


def summarize_plans(out, keyed=False, provider=False):
    """Check representative operator cardinalities and summarize separate execution times."""
    plans = read_json(out / "plans.json")
    summary = {}
    grouped = "grouped" if keyed else "direct"
    sizes = {"flat": 512, "direct": 512, grouped: 1}
    if provider:
        sizes = {"conventional": 512, "decode": 512, "direct": 512}
    for label, rows in sizes.items():
        example = plans[label]["example"]
        plan = example["Plan"]
        times = plans[label]["executionMs"]
        if plan["Actual Rows"] != rows or len(times) != 24 or min(times) <= 0:
            raise ValueError("Invalid plan or timings")
        if provider and label == "direct" and plan["Node Type"] != "Limit":
            raise ValueError("Unexpected extra projection above LIMIT")
        if (
            keyed
            and label == "direct"
            and (
                plan["Node Type"] != "WindowAgg"
                or plan["Plans"][0]["Node Type"] != "Limit"
            )
        ):
            raise ValueError("Unexpected singleton plan")
        if (
            not provider
            and label == grouped
            and (
                plan["Plans"][0]["Node Type"] != "Aggregate"
                or plan["Plans"][0]["Plans"][0]["Actual Rows"] != 512
            )
        ):
            raise ValueError("Unexpected aggregation shape")
        summary[label] = median(times)
    return summary
