"""Verify matched trials, then compare readers within each rotation of the HTTP probe."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.experiments import PROVIDER
from cohesive_evals.order_details.factor import report
from cohesive_evals.order_details.sampling import KEYS
from cohesive_evals.paired import TRIALS, batch_medians, paired_summary


def summarize_trials(root):
    """Validate raw runs and combine equally sized trials without weighting by elapsed time."""
    inputs = {}
    sql_bytes = {}
    observations = {}
    for trial in TRIALS:
        folder = root / trial
        summary = report(folder)
        if summary != read_json(folder / "summary.json") or not summary.get(
            "flattenJoins"
        ):
            raise ValueError(f"Summary or experiment mismatch in {trial}")
        for mode in ("prepared", "default"):
            data = read_json(folder / f"{mode}.json")
            if data["engine"] != "pglite":
                raise ValueError("The SQL comparison needs protocol capture")
            for label, host in data["hosts"].items():
                identity = (
                    host["seed"],
                    host["version"],
                    host["binaries"],
                    host["protocol"],
                )
                if inputs.setdefault((mode, label), identity) != identity:
                    raise ValueError("Changed build, SQL, bindings or fixture")
                if mode == "default":
                    sql_bytes[label] = len(host["protocol"]["statements"][0].encode())
            for key in KEYS:
                cases = observations.setdefault(mode, {}).setdefault(key, {})
                for label in PROVIDER:
                    times = cases.setdefault(label, [])
                    times.extend(batch_medians(data["samples"], label, key))
    result = {"sqlBytes": sql_bytes}
    for mode, sizes in observations.items():
        result[mode] = {
            key: paired_summary(
                batches,
                "direct",
                {"vsNested": "decode", "vsConventional": "conventional"},
            )
            for key, batches in sizes.items()
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    path = args.root / "comparison.json"
    result = summarize_trials(args.root)
    if args.verify:
        if read_json(path) != result:
            raise ValueError("Comparison does not match samples")
        print("Verified three trials and all paired comparisons")
    else:
        dump(path, result)
