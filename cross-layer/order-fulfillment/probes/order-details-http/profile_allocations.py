"""Collect or replay native allocation and concurrent runs on pinned binaries."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.load import (
    concurrent,
    concurrent_summary,
    expected_hosts,
    trace_summary,
    traces,
)

HERE = Path(__file__).resolve().parent


def main():
    """Collect either diagnostic separately or verify both against the serial evidence."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        type=Path,
        help="Serial archive or completed --allocation scratch directory",
    )
    parser.add_argument(
        "--work", type=Path, help="Fresh diagnostic directory outside the checkout"
    )
    parser.add_argument("--study", choices=("traces", "concurrent"))
    args = parser.parse_args()
    root = args.root.resolve()
    if bool(args.work) != bool(args.study):
        parser.error("Use --work with --study for fresh collections")
    if args.work:
        work = args.work.resolve()
        if work.is_relative_to(HERE.parents[3]):
            parser.error("Choose an external directory")
        hosts = expected_hosts(root / "results")
        work.mkdir()
        if args.study == "traces":
            traces(root, work, hosts, HERE / "cpu/Stacks")
        else:
            concurrent(root, work, hosts, HERE / "allocation/Client")
    else:
        hosts = expected_hosts(root)
        work = root
    for name, summary in (
        ("traces", trace_summary),
        ("concurrent", concurrent_summary),
    ):
        if args.study and args.study != name:
            continue
        folder = work / name
        values = summary(folder, hosts)
        if args.work:
            dump(folder / "summary.json", values)
        elif read_json(folder / "summary.json") != values:
            raise ValueError(f"Stale {name} summary")
        print(name, "verified")


if __name__ == "__main__":
    main()
