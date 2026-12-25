"""Compare sealed warehouse submissions on common checks and report the added schedule separately."""
import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from measure import metrics
from registration_results import archive, measure
from repeat import report
from second_site import DATA, PRIOR, assignment, baseline, dispatch_prompt


def exposure(root, row):
    """Record command ordinals for manual review. A mention in output alone cannot establish use."""
    items = []
    usage = metrics(root / "frozen" / row["slot"], observe_command=items.append)
    if usage["trace"] != row["trace"]:
        raise ValueError("Wrong trace for the submitted app")
    mentions = {}
    for symbol in ("AddPostgresPartition", "InitializePartitionAsync"):
        mentions[symbol] = dict(
            commands=[i for i, item in enumerate(items, 1) if symbol in item["command"]],
            outputs=[i for i, item in enumerate(items, 1) if symbol in (item.get("aggregatedOutput") or "")],
        )
    return mentions


def second_result(root, row):
    """Require a result when runnable and refuse unearned or missing observations."""
    path = root / "other" / row["slot"] / "control.scope.json"
    if row["checks"]["control.authority"]["kind"] in ("build", "setup"):
        if path.exists():
            raise ValueError("Unexpected second-site result after the host failed")
        return dict(kind="blocked", prerequisite="control.authority")
    result = read_json(path)
    return {key: result[key] for key in ("kind", "assertion", "status", "expected", "observed") if key in result}


def main():
    """Reconcile both sets of private traces and publish only compact results and frozen deltas."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "prior", "archive", "previous", "binary", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    pins = assignment(args)
    if read_json(DATA / "pins.json") != pins:
        raise ValueError("Assignment changed")
    publish(args, pins, PRIOR)


def publish(args, pins, prior):
    """Reconcile matching slots against the supplied prior campaign and write fresh evidence."""
    rows = []
    pairs = {}
    for old, slot in zip(read_json(prior / "results.json"), baseline.ORDER, strict=True):
        with dispatch_prompt():
            row = report(args, slot, pins)
        if old["slot"] != slot or old["checks"].keys() != row["checks"].keys():
            raise ValueError("Different slot or obligations")
        row["secondWarehouse"] = second_result(args.root, row)
        rows.append(row)
        pairs[slot] = {}
        for label, root, record in (("previous", args.prior, old), ("current", args.root, row)):
            pairs[slot][label] = measure(root, record) | dict(mentions=exposure(root, record))
    submissions = args.destination / "submissions"
    submissions.mkdir(parents=True)
    for slot in baseline.ORDER:
        archive(args.root, slot, submissions)
    dump(args.destination / "results.json", rows)
    dump(args.destination / "comparison.json", pairs)


if __name__ == "__main__":
    main()
