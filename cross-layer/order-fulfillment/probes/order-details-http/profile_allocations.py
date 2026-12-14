"""Collect or replay native allocation and concurrent runs on pinned binaries."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.build import Builder
from cohesive_evals.order_details.load import (
    concurrent,
    concurrent_summary,
    expected_hosts,
    trace_summary,
    traces,
)
from cohesive_evals.order_details.profiles import Profiles

HERE = Path(__file__).resolve().parent


def main():
    """Collect one allocation study or verify the published evidence offline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        type=Path,
        help="Archive or prepared workspace (--queued for context, --rebind for rebind or scope, --allocation otherwise)",
    )
    parser.add_argument(
        "--work", type=Path, help="Fresh diagnostic directory outside the checkout"
    )
    parser.add_argument(
        "--study", choices=("traces", "concurrent", "context", "rebind", "scope")
    )
    parser.add_argument(
        "--sdk", type=Path, help="SDK checkout for a fresh context or scope run"
    )
    args = parser.parse_args()
    root = args.root.resolve()
    if args.study in ("context", "rebind", "scope"):
        if args.study == "rebind" and args.sdk:
            parser.error("Use the prepared --rebind workspace without --sdk")
        if args.study != "rebind" and bool(args.work) != bool(args.sdk):
            parser.error(
                f"Collect {args.study} with both --work and --sdk, or omit both to replay"
            )
        profiles = Profiles(
            Builder(HERE, HERE.parents[1] / "conditions"),
            args.sdk.resolve() if args.sdk else None,
        )
        compare = {
            "context": profiles.context,
            "rebind": profiles.rebind,
            "scope": profiles.scope,
        }[args.study]
        if args.work:
            work = args.work.resolve()
            if work.is_relative_to(HERE.parents[3]):
                parser.error("Choose an external directory")
            work.mkdir()
            compare(work, root)
        else:
            compare(root)
        print(f"Verified {args.study} allocations")
        return
    if args.sdk:
        parser.error("--sdk requires --study context or scope")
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
