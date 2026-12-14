"""Reconcile the eight guide trials with their paired dispatches and reviewed shell actions."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha, trace_events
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


def guide_reads(path, *, required=None):
    """Require guide text in completed command output. A filename in a listing is insufficient."""
    marker = required if required is not None else GUIDE.read_text().splitlines()[0]
    if not marker.strip():
        raise ValueError("Missing guide excerpt")
    for line, event in enumerate(trace_events(path), 1):
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "commandExecution" and marker in (item.get("aggregatedOutput") or ""):
            yield line


def report():
    """Check the prepared workspace, frozen guide and eight reviews before emitting paired rows."""
    parent = ROOT / "environment.json"
    environment = read_json(parent)
    example = read_json(PILOT / "example.json")
    if example != dict(guide=sha(GUIDE), parent=sha(parent),
                       checks={stage: "Offline checks passed." for stage in STAGES}):
        raise ValueError("Unverified guide or environment")
    reviews = read_json(PILOT / "review.json")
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
