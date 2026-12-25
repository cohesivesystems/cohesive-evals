"""Reconcile the 18 frozen command traces and summarize manually reviewed request windows."""
import argparse
from collections import Counter
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.budget import CALIBRATION, Meter, token_updates

HERE = Path(__file__).resolve().parent
TOPICS = dict(R="inspection", S="sdk", I="application", B="build", T="verification",
              D="debugging", H="delivery", X="mixed")
# Each letter describes one response, in usage order. Spaces only aid review.
# Long tool payloads sometimes finish one boundary after their generation.
# Keep adjacent chunks of a split command together when reviewing the source trace.
LABELS = {
    "alchemy": {
        "partial-release": ["RRRR I B TT T H T H", "RRR I R TT HH H", "RRRRR I T X H"],
        "remainder": ["RRRRR II T HH", "RRRRR II TT HH", "RRRR II TT H T R HH"],
    },
    "alchemy-native": {
        "partial-release": [
            "RRR X R S I TT X T X T H",
            "RRR X S I T R R TT SSSS DD D SSS D T R X T T T T T H",
            "RRR XX S II TTT D TT T T T T TT H",
        ],
        "remainder": [
            "RRRRR I D TT R TT H TT H",
            "RRRRRRR III TTTT H D SSS D DD TT TT H",
            "RRRRRR I D B T X T R H",
        ],
    },
    "cohesive-compact": {
        "partial-release": [
            "RRRR X S I RR T SS TTT X T X TTT H",
            "RRRR X S I B B T SS TT S DD H R H T H",
            "RRRR X S I BB S T S TT DD TT H T HH",
        ],
        "remainder": [
            "RRRRRR X SS X II BB T SS D TT T X H B TT HH",
            "RRRRR II R T TT X T T D T H",
            "RRRRRR X SSS I S I DDD T DD X D X S D D T",
        ],
    },
}


def review(root, slot):
    """Join a pinned submission to consecutive usage updates, rejecting drift or missing labels."""
    folder = root / "transfer" / slot["id"] / "evidence"
    labels = LABELS[slot["arm"]][slot["task"]][slot["repeat"] - 1].replace(" ", "")
    saved = read_json(folder / "session.json")
    if sha(folder / "submission.patch") != slot["patch"]:
        raise ValueError(f"Patch drift in {slot['id']}")
    meter = Meter(CALIBRATION, require_last=True)
    totals = Counter()
    previous = "opening"
    before = 0
    for usage in token_updates(folder / "events.jsonl.gz"):
        count = meter.updates
        meter.update(*usage)
        if meter.updates == count:
            continue
        if count >= len(labels):
            raise ValueError(f"Unreviewed request in {slot['id']}")
        topic = TOPICS[labels[count]]
        incoming = meter.delta["inputTokens"] - meter.delta["cachedInputTokens"]
        # The next request usually includes the tool response to the preceding action.
        totals[previous] += incoming
        totals[topic] += meter.delta["outputTokens"]
        if count == labels.index("I"):
            before = meter.charged - meter.delta["outputTokens"]
        previous = topic
    if (meter.updates != len(labels) or meter.usage != saved["usage"]
            or meter.summary() != saved["budget"] or meter.charged != slot["tokens"]
            or meter.usage["totalTokens"] != slot["gross"] or sum(totals.values()) != meter.charged):
        raise ValueError(f"Usage or label mismatch in {slot['id']}")
    output = meter.usage["outputTokens"]
    return dict(id=slot["id"], requests=meter.updates, charged=meter.charged, output=output,
                uncached=meter.charged - output, beforeImplementation=before, estimated=totals)


def main():
    """Write aggregate counts and per-slot totals without commands, messages or raw outputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    slots = read_json(HERE / "author-results.json")["slots"]
    rows = []
    groups = {}
    for arm, tasks in LABELS.items():
        for task in tasks:
            group = [s for s in slots if s["arm"] == arm and s["task"] == task]
            if sorted(s["repeat"] for s in group) != [1, 2, 3]:
                raise ValueError(f"Incomplete group {arm} {task}")
            reviewed = [review(args.root, slot) for slot in group]
            rows.extend(reviewed)
            totals = Counter()
            for row in reviewed:
                totals.update(row["estimated"])
            keys = ("requests", "charged", "uncached", "output", "beforeImplementation")
            metrics = {k: sum(r[k] for r in reviewed) for k in keys}
            for kind in ("production", "tests"):
                metrics[kind] = sum(s["after"][kind] - s["before"][kind] for s in group)
            groups.setdefault(arm, {})[task] = dict(metrics, estimated=totals)
    dump(args.output, dict(groups=groups, slots=rows))


if __name__ == "__main__":
    main()
