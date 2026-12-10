"""Reconcile the eight guide trials with their paired dispatches and reviewed shell actions."""

import argparse
import gzip
import json
from pathlib import Path

from cohesive_evals.evidence import dump, sha
from discovery import ARMS, GUIDE, ROOT, STAGES
from environment_report import expected_dispatch, read_observation

PILOT = ROOT.with_name("discovery-01")


def observations(intervals, review, reads):
    """Count each discovery command once and locate reviewed test invocations at usage boundaries."""
    shell = {a["line"]: (a, row) for row in intervals for a in row["actions"]
             if a["type"] == "commandExecution"}
    lines = review["sdkCommands"]
    if len(set(lines)) != len(lines) or not set(reads) <= set(lines) <= shell.keys():
        raise ValueError("Expected unique SDK command lines including all guide reads")
    first, passed = review["firstRun"], review["firstPass"]
    if passed is not None and (first is None or passed < first):
        raise ValueError("Pass precedes first test run")
    result = dict(guideReads=reads, sdkShellChars=sum(shell[n][0]["characters"] for n in lines))
    for key, line in (("firstRun", first), ("firstPass", passed)):
        result[key] = None
        if line is None:
            continue
        if line not in shell or line in lines:
            raise ValueError(f"Expected a separate test command at {line}")
        action, row = shell[line]
        if key == "firstPass" and (action["failed"] or action["exitCode"] != 0):
            raise ValueError("Failed command labelled as passing")
        result[key] = dict(line=line, elapsedMs=row["elapsedMs"], counted=row["counted"])
    return result


def guide_reads(path):
    """Require guide text in completed command output. A filename in a listing is insufficient."""
    title = GUIDE.read_text().splitlines()[0]
    with gzip.open(path) as stream:
        for line, raw in enumerate(stream, 1):
            event = json.loads(raw)
            if event["method"] != "item/completed":
                continue
            item = event["params"]["item"]
            if item["type"] == "commandExecution" and title in (item.get("aggregatedOutput") or ""):
                yield line


def report():
    """Check the prepared workspace, frozen guide and eight reviews before emitting paired rows."""
    parent = ROOT / "environment.json"
    environment = json.loads(parent.read_bytes())
    example = json.loads((PILOT / "example.json").read_bytes())
    if example != dict(guide=sha(GUIDE), parent=sha(parent),
                       checks={stage: "Offline checks passed." for stage in STAGES}):
        raise ValueError("Unverified guide or environment")
    reviews = json.loads((PILOT / "review.json").read_bytes())
    rows = []
    for stage in STAGES:
        for arm in ARMS:
            for profile in ("control", "guide"):
                key = f"{profile}/{stage}/{arm}"
                folder = PILOT / key
                expected = expected_dispatch(stage, arm, environment)
                if profile == "guide":
                    expected["source"][GUIDE.name] = example["guide"]
                summary, intervals = read_observation(folder, profile, stage, arm, expected)
                # The initial prompt can have different cache hits even for identical task packets.
                summary["initialCached"] = intervals[0]["cached"]
                reads = list(guide_reads(folder / "events.jsonl.gz"))
                if profile == "control" and reads:
                    raise ValueError(f"Unexpected guide exposure at {key}")
                summary.update(observations(intervals, reviews.pop(key), reads))
                rows.append(summary)
    if reviews:
        raise ValueError("Unexpected session review")
    return dict(scope="sdk-discovery", example=example, reviewSha256=sha(PILOT / "review.json"),
                sessions=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    dump(parser.parse_args().output, report())
