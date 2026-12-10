"""Audit archived author turns, keeping measured usage separate from phase estimates."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import re

from budget import CALIBRATION, ORIGINAL, Meter
from calibration import GRAPH, HERE, followup, report, replay
from cohesive_evals.evidence import dump, sha
from cohesive_evals.fulfillment_history import inventory

ROOT = HERE / "evidence"
REVIEW = ROOT / "transcripts/review.json"
TOOLS = {"commandExecution", "fileChange", "mcpToolCall"}
MILESTONES = ("firstEdit", "firstBuild", "firstTest")
PHASES = ("orientation", "domain", "api", "semantic", "implementation", "build",
          "verification", "repair", "delivery")
COUNTERS = ("inputTokens", "cachedInputTokens", "outputTokens", "totalTokens")


def sources():
    """Use the existing audited inventories, excluding fixtures and unrelated trial traces."""
    for row in inventory(GRAPH)["sessions"]:
        task, arm = row["task"], row["arm"]
        folder = (ROOT / "partial-release-01" / arm if task == "partial-release"
                  else HERE.parent / task / "evidence" / arm / "session")
        replay(folder / "events.jsonl.gz", row, ORIGINAL)
        yield "historical", folder, row
    for name, audit in (("budget-01", report), ("budget-02", followup)):
        root = ROOT / name
        checked = audit(root)
        if checked != json.loads((root / "report.json").read_bytes()):
            raise ValueError(f"Evidence differs from {name} report")
        for row in checked["sessions"]:
            task = row.get("task", "partial-release")
            folder = root / row["arm"] if name == "budget-01" else root / task / row["arm"]
            yield name, folder, dict(row, task=task, traceSha256=row["evidence"]["events.jsonl.gz"])


def labels(review, items):
    """Require one reviewed primary purpose per archived action and validate milestone anchors."""
    phases = {}
    for label, lines in review.items():
        if label in MILESTONES:
            continue
        if label not in PHASES:
            raise ValueError(f"Unknown phase {label}")
        for line in lines:
            if line in phases:
                raise ValueError(f"Duplicate action {line}")
            phases[line] = label
    if phases.keys() != items.keys():
        raise ValueError("Review does not cover the trace actions")
    for key in MILESTONES:
        if key not in review:
            continue
        line = review[key]
        item = items[line]
        output = item.get("aggregatedOutput") or ""
        if key == "firstEdit":
            valid = phases[line] == "implementation"
        elif key == "firstBuild":
            valid = "Build succeeded" in output and "dotnet build src/Fulfillment.Application" in item["command"]
        else:
            valid = "passed" in output and "dotnet run" in item["command"] and item["exitCode"] == 0
        if not valid:
            raise ValueError(f"Unconfirmed {key} at line {line}")
    return phases


def action(item, seen, snapshots):
    """Describe an observed action without copying its source, reasoning or response text."""
    kind = item["type"]
    result = dict(type=kind, failed=item["status"] != "completed")
    if kind == "mcpToolCall":
        content = (item.get("result") or {}).get("content", [])
        # Only credit observable chaining to a snapshot already returned in this turn.
        expected = item["arguments"].get("expectedSnapshot")
        result.update(tool=item["tool"], limit=item["arguments"].get("limit"),
                      snapshotFollowup=expected in snapshots,
                      characters=sum(len(part.get("text", "")) for part in content))
        for part in content:
            try:
                payload = json.loads(part.get("text", ""))
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and payload.get("snapshotId"):
                snapshots.add(payload["snapshotId"])
    if kind == "commandExecution":
        output = item.get("aggregatedOutput") or ""
        paths = {a["path"] for a in item["commandActions"] if a["type"] == "read" and a.get("path")}
        # Scratch programs can fail even when the supplied verification project restores.
        logging_projects = {line.split(" : error", 1)[0].strip() for line in output.splitlines()
                            if "Unable to find package Microsoft.Extensions.Logging.Abstractions." in line}
        result.update(characters=len(output), repeatedPaths=sorted(paths & seen),
                      exitCode=item["exitCode"],
                      loggingMissing=bool(logging_projects), loggingProjects=sorted(logging_projects),
                      errors=sorted(set(re.findall(r"\berror ((?:CS|NU|MSB)\d+)", output))),
                      missing=sorted(set(re.findall(r"(?:/bin/)?sh: \d+: ([\w.-]+): not found", output))))
        seen.update(paths)
    return result


def intervals(events, phases):
    """Group actions by the next usage boundary. Never attribute a trailing action to a prior update."""
    meter = Meter(CALIBRATION)
    previous = Counter()
    context = 0
    if not events:
        raise ValueError("Missing trace")
    start = events[0]["emittedAtMs"]
    seen = set()
    snapshots = set()
    pending = []
    rows = []
    for line, event in enumerate(events, 1):
        params = event["params"]
        if event["method"] == "item/completed" and params["item"]["type"] in TOOLS:
            pending.append(dict(line=line, phase=phases.get(line), **action(params["item"], seen, snapshots)))
        if event["method"] != "thread/tokenUsage/updated":
            continue
        usage = params["tokenUsage"]
        total = usage["total"]
        meter.update(total)
        delta = {k: total[k] - previous[k] for k in COUNTERS}
        if any(delta[k] != usage["last"][k] for k in COUNTERS):
            raise ValueError(f"Last usage disagrees with cumulative change at line {line}")
        cached = delta["cachedInputTokens"]
        incoming = delta["inputTokens"]
        if cached > incoming:
            raise ValueError(f"Impossible cache count at line {line}")
        # An arithmetic decomposition, not a claim about which prefix was evicted.
        # A compacted or extended cached prefix can make either difference negative.
        group = {a["phase"] for a in pending}
        phase = "unassigned"
        if pending and phases:
            phase = next(iter(group)) if len(group) == 1 else "mixed"
        rows.append(dict(update=meter.updates, line=line, phase=phase, actions=pending,
                         elapsedMs=event["emittedAtMs"] - start, counted=meter.summary()["charged"],
                         uncached=incoming - cached, cached=cached, output=delta["outputTokens"],
                         inputGrowth=incoming - context if rows else 0,
                         prefixGap=context - cached if rows else 0))
        pending = []
        previous = total
        context = delta["totalTokens"]
    if not rows or pending:
        raise ValueError("Incomplete usage boundaries")
    return rows


def analyze(cohort, folder, record, review):
    """Return a compact row and drill-down intervals for a single immutable session."""
    path = folder / "events.jsonl.gz"
    if sha(path) != record["traceSha256"]:
        raise ValueError(f"Changed transcript at {folder}")
    with gzip.open(path) as stream:
        events = [json.loads(line) for line in stream]
    items = {n: e["params"]["item"] for n, e in enumerate(events, 1)
             if e["method"] == "item/completed" and e["params"]["item"]["type"] in TOOLS}
    phases = labels(review, items) if review is not None else {}
    rows = intervals(events, phases)
    calls = [a for row in rows for a in row["actions"]]
    mcp = [a for a in calls if a["type"] == "mcpToolCall"]
    totals = Counter()
    for row in rows:
        totals.update({k: row[k] for k in ("uncached", "cached", "output", "inputGrowth", "prefixGap")})
    if (totals["uncached"] != rows[0]["uncached"] + totals["inputGrowth"] + totals["prefixGap"]
            or rows[-1]["counted"] != CALIBRATION.charge(record["usage"])):
        raise ValueError(f"Usage reconciliation failed for {folder}")
    grade = record["kind"] if cohort == "historical" else record["grade"]
    summary = dict(cohort=cohort, task=record["task"], arm=record["arm"], stop=record["stop"],
                   seconds=record["seconds"], grade=grade["kind"] if isinstance(grade, dict) else grade,
                   submittedTests=record.get("submittedTests"), emptyPatch=record["emptyPatch"],
                   updates=len(rows), counted=rows[-1]["counted"], initialUncached=rows[0]["uncached"],
                   **totals, largestGap=max(r["prefixGap"] for r in rows),
                   actions=len(calls), failed=sum(a["failed"] for a in calls),
                   mcp=len(mcp), snapshotFollowups=sum(a["snapshotFollowup"] for a in mcp),
                   maskedMissing=any(a.get("missing") and a["exitCode"] == 0 for a in calls),
                   loggingMissing=any(a.get("loggingMissing") for a in calls),
                   mcpChars=sum(a["characters"] for a in mcp),
                   shellChars=sum(a.get("characters", 0) for a in calls if a["type"] == "commandExecution"),
                   repeatedReads=sum(len(a.get("repeatedPaths", [])) for a in calls),
                   missingTools=" ".join(sorted({s for a in calls for s in a.get("missing", [])})),
                   errors=" ".join(sorted({s for a in calls for s in a.get("errors", [])})),
                   trace=path.relative_to(HERE.parent).as_posix(), sha256=record["traceSha256"])
    if review is None:
        return summary, rows
    for key in MILESTONES:
        boundary = next((r for r in rows if any(a["line"] == review.get(key) for a in r["actions"])), None)
        summary[key] = boundary["counted"] if boundary else None
    return summary, rows


def phase_rows(summary, rows):
    """Estimate usage by adjacent activity, separating input after a call from output near it."""
    buckets = defaultdict(Counter)
    previous = "initial"
    elapsed = 0
    for row in rows:
        current = row["phase"]
        buckets[previous]["uncached"] += row["uncached"]
        buckets[current]["output"] += row["output"]
        buckets[current]["elapsedMs"] += row["elapsedMs"] - elapsed
        elapsed = row["elapsedMs"]
        for call in row["actions"]:
            buckets[call["phase"]].update(actions=1, failed=int(call["failed"]), characters=call.get("characters", 0))
        previous = current
    for phase, values in buckets.items():
        yield dict(cohort=summary["cohort"], task=summary["task"], arm=summary["arm"], phase=phase,
                   **{k: values[k] for k in ("actions", "failed", "characters", "uncached", "output", "elapsedMs")})


def write_csv(path, rows):
    """Emit stable, flat tables with empty cells for unobserved measurements."""
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def generate(destination, details=False):
    """Reconcile the two cohorts and optionally export the measured intervals for inspection."""
    reviews = json.loads(REVIEW.read_bytes())
    sessions, phases, timelines, semantic = [], [], {}, []
    for cohort, folder, record in sources():
        key = f"{cohort}/{record['task']}/{record['arm']}"
        review = reviews.pop(key)
        summary, rows = analyze(cohort, folder, record, review)
        sessions.append(summary)
        timelines[key] = rows
        phases.extend(phase_rows(summary, rows))
        for row in rows:
            for call in row["actions"]:
                if call["type"] == "mcpToolCall":
                    semantic.append(dict(session=key, update=row["update"], **call))
    if reviews or len(timelines) != len(sessions):
        raise ValueError("Unexpected session inventory")
    destination.mkdir(parents=True, exist_ok=True)
    write_csv(destination / "sessions.csv", sessions)
    write_csv(destination / "phases.csv", phases)
    write_csv(destination / "mcp.csv", semantic)
    if details:
        dump(destination / "intervals.json", timelines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--details", action="store_true", help="Include every usage interval and action reference")
    args = parser.parse_args()
    generate(args.destination, args.details)
