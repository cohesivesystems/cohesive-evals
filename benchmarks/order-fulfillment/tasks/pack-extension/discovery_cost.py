"""Audit token intervals and visible lookup output without publishing participant transcripts."""

import json
import re
from collections import Counter

import match_panel
import panel
import transcripts

from cohesive_evals.evidence import read_json
from cohesive_evals.harness.activity import SIGNALS, category

DEST = panel.HERE.parents[1] / "campaigns/pack-extension-03"


def responses(output):
    """Read only complete CLI lookup JSON lines. Filtered and truncated text stays in byte counts."""
    for line in output.splitlines():
        if not line.startswith('{"items":'):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "indexedPackages" in value and "total" in value:
            yield value


def inspect_session(root, row):
    """Reconcile uncached input with the saved session and classify adjacent tool observations."""
    folder = root / row["id"] / "session"
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    labels = {}
    counts = Counter()
    seen = set()
    for number, event in enumerate(events, 1):
        item = event["params"].get("item", {})
        if event["method"] != "item/completed" or item.get("type") not in transcripts.TOOLS:
            continue
        command = item.get("command") or ""
        output = item.get("aggregatedOutput") or ""
        size = len(output.encode())
        counts["bytes"] += size
        if "Expression result may be absent" in output:
            counts["presenceErrors"] += 1
        if not re.search(SIGNALS["catalog"], command.partition("<<")[0], re.IGNORECASE):
            labels[number] = "other"
            continue
        labels[number] = "catalog" if category(command) == "catalog" else "combined"
        counts["cliCommands"] += 1
        counts["cliBytes"] += size
        for response in responses(output):
            counts["lookupPages"] += 1
            counts["misses"] += int(response["total"] == 0)
            for hit in response["items"] + response.get("related", []):
                key = (hit["package"], hit["namespace"], hit["signature"])
                counts["hits"] += 1
                counts["apiExecution"] += int(hit["package"] == "Cohesive.Api.Execution")
                counts["processes"] += int(hit["package"] == "Cohesive.Processes")
                counts["repeated"] += int(key in seen)
                seen.add(key)
    for interval in transcripts.intervals(events, labels):
        phase = interval["phase"]
        # A boundary can include multiple concurrent tool returns. Keep ambiguous costs separate.
        if phase in ("combined", "mixed"):
            phase = "mixed"
        counts[phase] += interval["uncached"]
        counts["uncached"] += interval["uncached"]
    usage = read_json(folder / "session.json")["usage"]
    if counts["uncached"] != usage["inputTokens"] - usage["cachedInputTokens"]:
        raise ValueError("Usage boundary mismatch")
    keys = (
        "uncached",
        "catalog",
        "mixed",
        "other",
        "unassigned",
        "bytes",
        "cliCommands",
        "cliBytes",
        "lookupPages",
        "misses",
        "hits",
        "repeated",
        "apiExecution",
        "processes",
        "presenceErrors",
    )
    return {"cohort": root.name, "repeat": row["repeat"], **{k: counts[k] for k in keys}}


if __name__ == "__main__":
    roots = [panel.PRIVATE / name for name in ("match-961", "guard-964")]
    transcripts.write_csv(
        DEST / "discovery.csv", [inspect_session(root, row) for root in roots for row in match_panel.ROWS]
    )
