"""Record native instruction receipts separately from visible command output."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
from context_study import HERE, receipt, schedule
import fleet_results
import index_results
import overview_results


def deliveries(root):
    """Require every session's thread-start evidence and check the final workspace content."""
    rows = []
    for slot in schedule():
        folder = root / "live" / slot["name"]
        recorded = read_json(folder / "delivery.json")
        if recorded != receipt(slot, folder / "work", recorded["sources"]):
            raise ValueError(slot["name"])
        rows.append(recorded)
    return rows


def initial_usage(root):
    """Retain first-request cache counts for post hoc analysis, without changing charged usage."""
    rows = []
    for slot in schedule():
        name = slot["name"]
        path = root / "live" / name / "draft/events.jsonl"
        with path.open() as stream:
            first = next(event["params"]["tokenUsage"] for event in map(json.loads, stream)
                         if event["method"] == "thread/tokenUsage/updated")
        usage = first["last"]
        if any(first["total"][key] != usage[key] for key in ("inputTokens", "cachedInputTokens")):
            raise ValueError(f"Missing first request for {name}")
        rows.append(dict(name=name, input=usage["inputTokens"], cached=usage["cachedInputTokens"]))
    return rows


def summary():
    """Use the previous matched-block accounting on the new archive only."""
    with patch.object(overview_results, "HERE", HERE):
        return overview_results.summarize()


if __name__ == "__main__":
    root = Path(sys.argv[1])
    dump(HERE / "delivery.json", deliveries(root))
    dump(HERE / "initial_usage.json", initial_usage(root))
    with patch.object(fleet_results, "HERE", HERE):
        dump(HERE / "measurements.json", fleet_results.collect(root))
    with patch.object(index_results, "HERE", HERE):
        dump(HERE / "adoption.json", index_results.adoption(root))
    dump(HERE / "summary.json", summary())
