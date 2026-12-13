"""Run the indexed compiler comparison or verify saved samples, statements and plans."""

import argparse
from pathlib import Path
from statistics import mean

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.fixture import (
    COUNTS,
    expanded_counts,
    guard_limits,
    services,
)
from cohesive_evals.order_details.indexed import KEYS, run
from cohesive_evals.paired import batch_medians


def verify_hosts(root, hosts):
    """Require the intended SQL changes and identical application and dependency binaries."""
    prior = hosts["prior"]
    (original,) = prior["trace"]["statements"]
    if original.count(" IS NOT DISTINCT FROM ") != 2 or not original.endswith(
        "LIMIT $5"
    ):
        raise ValueError("Unexpected baseline")
    variants = read_json(root / "lowering.json")
    if (
        set(variants) != {"direct", "equality", "limit", "prior"}
        or len({v["adapterSha256"] for v in variants.values()}) != 4
    ):
        raise ValueError("Missing adapter variants")
    for label, host in hosts.items():
        if host["version"] != prior["version"] or any(
            host["layout"][k] != v for k, v in expanded_counts().items()
        ):
            raise ValueError("Mismatched fixtures")
        if label == "conventional":
            continue
        if host["binaries"] != {
            **prior["binaries"],
            ADAPTER: variants[label]["adapterSha256"],
        }:
            raise ValueError("Unexpected binary difference")
        expected = original
        if label in ("direct", "equality"):
            expected = expected.replace(" IS NOT DISTINCT FROM ", " = ")
        if label in ("direct", "limit"):
            expected = expected.removesuffix("$5") + "2147483647"
        if (
            host["trace"]["statements"] != [expected]
            or host["trace"]["binds"]
            != hosts["limit" if label in ("direct", "limit") else "prior"]["trace"][
                "binds"
            ]
        ):
            raise ValueError(f"Unexpected SQL or bindings for {label}")


def report(root):
    """Recompute means of round medians after checking plans, raw timings and controls."""
    result = {}
    baseline = read_json(root / "prepared.json")
    verify_hosts(root, baseline["hosts"])
    labels = services(root / "conditions")
    if set(baseline["hosts"]) != set(labels):
        raise ValueError("Unexpected hosts")
    guard = read_json(root / "guard/checked.json")
    boundaries = read_json(root / "boundaries/checked.json")
    if (
        guard["adapterSha256"] != baseline["hosts"]["direct"]["binaries"][ADAPTER]
        or guard["transaction"] != guard_limits()["transaction"]
        or guard["rejectedLimits"] != guard_limits()["rejectedLimits"]
        or set(guard["noFallback"]) != {"missing", *COUNTS}
        or boundaries["labels"] != list(labels)
    ):
        raise ValueError("Missing bounds checks")
    for mode in ("prepared", "default"):
        trial = read_json(root / f"{mode}.json")
        if (
            trial["hosts"] != baseline["hosts"]
            or trial["seed"] != baseline["seed"]
            or trial["prepared"] != (mode == "prepared")
        ):
            raise ValueError("Inconsistent trials")
        rows = {}
        if len(trial["blocks"]) != 2:
            raise ValueError("Missing block")
        for block in trial["blocks"]:
            if len(block["samples"]) != len(labels) * len(KEYS) * 10:
                raise ValueError("Unexpected batch count")
        for key in KEYS:
            row = {}
            for label in labels:
                times = []
                for block in trial["blocks"]:
                    plan = block["plans"][label][key]
                    if (
                        block["mode"] != "index"
                        or plan["Plan"]["Actual Rows"] != COUNTS[key]
                        or "reservations_by_order" not in str(plan["Plan"])
                    ):
                        raise ValueError(f"Unexpected plan for {label} {key}")
                    times.extend(
                        batch_medians(
                            block["samples"], label, key, batches=10, count=30
                        )
                    )
                row[label] = mean(times)
            rows[key] = row
        result[mode] = rows
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify:
        if report(args.verify) != read_json(args.verify / "summary.json"):
            raise ValueError("Summary mismatch")
    else:
        root = Path.cwd()
        reference = {}
        for prepared in (True, False):
            name = "prepared" if prepared else "default"
            data = run(
                root,
                prepared,
                reference,
                services(root / "conditions"),
                ("index", "index"),
            )
            dump(root / f"{name}.json", data)
            verify_hosts(root, data["hosts"])
        dump(root / "summary.json", report(root))
