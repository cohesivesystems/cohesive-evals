"""Sample warm .NET readers separately from timed HTTP trials and validate their builds."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.experiments import PROVIDER
from cohesive_evals.order_details.sampling import SAMPLED, profile


def summarize(trial):
    """Match stack hosts to prepared timings and reject missing or impossible samples."""
    reference = read_json(trial / "prepared.json")
    stacks = trial / "stacks"
    counts = {}
    for label in PROVIDER:
        metadata = read_json(stacks / f"{label}.json")
        host = reference["hosts"][label]
        if metadata != {k: v for k, v in host.items() if k != "transfer"}:
            raise ValueError(f"Trace host differs from timed host for {label}")
        stats = read_json(stacks / f"{label}-samples.json")
        if (
            stats["durationMs"] <= 0
            or stats["managed"] <= 0
            or max(stats["inclusive"].values()) > stats["managed"]
        ):
            raise ValueError("Invalid managed stack counts")
        counts[label] = {
            "requests": SAMPLED,
            "managed": stats["managed"],
            "unresolvedLeaves": stats["topLeaves"].get("<unknown>", 0),
            **stats["inclusive"],
        }
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    path = args.trial / "stacks/summary.json"
    if args.verify:
        if summarize(args.trial) != read_json(path):
            raise ValueError("Stack summary changed")
    else:
        engine = read_json(args.trial / "prepared.json")["engine"]
        profile(Path.cwd(), args.trial.resolve(), engine, {}, PROVIDER)
        dump(path, summarize(args.trial))
