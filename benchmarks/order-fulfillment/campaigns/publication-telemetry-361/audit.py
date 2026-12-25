"""Verify all fifteen private telemetry records and report comparable measurements by configuration."""
import csv
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/publication-telemetry"))
from checkpoint import ARMS, read_json, sha
from transfer import sizes
from trial import activity


def audit(root, slot, entry):
    """Check the author manifest, saved patch, live grade, usage and net lines for a single slot."""
    label, arm = entry["id"], entry["arm"]
    session = root / "runs" / label
    saved = root / "frozen" / label
    metrics = read_json(saved / "metrics.json")
    grade = read_json(saved / "grade.json")
    dispatch = read_json(saved / "dispatch.json")
    summary = read_json(saved / "session.json")
    manifest = read_json(root / "stages" / arm / "evidence" / arm / "checkpoint.json")
    if (grade.get("wireControl", False) or grade != read_json(session / "grade.json") or
            dispatch["source"] != manifest["source"] or dispatch["databaseSha256"] != manifest["databaseSha256"]):
        raise ValueError(f"Invalid grade or dispatch for {label}")
    baseline = sizes(root / "trees" / arm / "work")
    actual = sizes(session / "work")
    usage = summary["usage"]
    checks = dict(slot=slot, arm=arm, trial=entry["repeat"], patch=sha(saved / "submission.patch"),
                  kind=grade["kind"], assertion=grade.get("assertion"), reads=grade.get("reads"),
                  charged=usage["inputTokens"] - usage["cachedInputTokens"] + usage["outputTokens"],
                  gross=usage["totalTokens"], seconds=summary["elapsedSeconds"], stop=summary["stop"],
                  production=actual["production"] - baseline["production"], tests=actual["tests"] - baseline["tests"])
    if metrics != checks:
        raise ValueError(f"Measurement drift for {label}")
    observations = [row for wave in grade.get("waves", []) for row in wave["rows"]]
    deliveries = sum(row["status"] == 204 for row in observations)
    retries = sum(row["event"] == "index" and row["status"] == 503 for row in observations)
    if grade["kind"] == "passed" and (deliveries != 5 or retries != 2 or not 0 < grade["reads"] <= 48000):
        raise ValueError(f"Incomplete passing evidence for {label}")
    calls = activity(session / "events.jsonl")
    return dict(metrics, exports=deliveries, searchFailures=retries,
                mcpCalls=sum(count for name, count in calls.items() if name.startswith("mcp.")))


def report(root, output):
    """Reject incomplete blocks and produce public rows without source or controller transcripts."""
    order = read_json(HERE / "order.json")
    if read_json(root / "pins.json") != read_json(HERE / "pins.json") or sha(root / "order.json") != read_json(
            HERE / "pins.json")["order"]:
        raise ValueError("Unexpected campaign")
    if len(order) != 15 or {(e["arm"], e["repeat"]) for e in order} != {
            (a, n) for a in ARMS for n in range(1, 6)}:
        raise ValueError("Incomplete comparison")
    rows = [audit(root, i, entry) for i, entry in enumerate(order)]
    with output.open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    for arm in ARMS:
        sample = [row for row in rows if row["arm"] == arm]
        passed = [row for row in sample if row["kind"] == "passed"]
        print(arm, len(passed), {key: median(row[key] for row in sample)
                                 for key in ("charged", "gross", "production", "tests", "seconds", "mcpCalls")},
              "passing reads", median(row["reads"] for row in passed) if passed else None)


if __name__ == "__main__":
    report(Path(sys.argv[1]), Path(sys.argv[2]))
