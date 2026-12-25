"""Reconcile output, charged effort and paired contrasts with the original exact JSON grader."""
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
from lab import BASE, HERE
import read_layers
from discovery import exposure

CONDITIONS = ("Read-Conventional", "Run-Conventional", "Read-Cohesive", "Run-Cohesive")


def execution(folder):
    """Detect actual two-stage command output separately from mere references to run.sh."""
    starts = errors = 0
    both = False
    observed = None
    for line in (folder / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        item = event["params"].get("item", {})
        if event["method"] != "item/completed" or item.get("type") != "commandExecution":
            continue
        output = item.get("aggregatedOutput") or ""
        if "Stage 21" not in output.splitlines() or "run.sh" not in item["command"]:
            continue
        starts += 1
        errors += item.get("exitCode") != 0
        arrays = []
        for value in output.splitlines():
            if value.startswith("["):
                try:
                    data = json.loads(value)
                except ValueError:
                    continue
                if isinstance(data, list):
                    arrays.append(data)
        if "Stage 22" in output.splitlines() and len(arrays) >= 4:
            both = True
            # Secondary diagnostic only. Compare the last complete output to the independent key.
            if [len(a) for a in arrays[:4]] == [18, 10, 18, 10]:
                values = dict(names=arrays[0], owners=["".join(ids) for ids in arrays[1]],
                              future=arrays[2], refresh=["".join(ids) for ids in arrays[3]])
                observed = {k: sum(a == b for a, b in zip(values[k], expected, strict=True))
                            for k, expected in read_layers.oracle().items()}
    return dict(starts=starts, errors=errors, both=both, full=observed is not None, observed=observed)


def summary(rows):
    """Keep invalid answers in cost and whole-response counts and omit only affected contrasts."""
    totals = {}
    key = read_layers.oracle()
    for condition in CONDITIONS:
        group = [r for r in rows if r["condition"] == condition]
        valid = [r for r in group if r["grade"]["kind"] == "graded"]
        events = [sum(r["answer"]["refresh"][i] == expected for r in valid)
                  for i, expected in enumerate(key["refresh"])]
        scores = {k: sum(r["grade"][k] for r in valid)
                  for k in ("names", "owners", "future", "refresh", "tp", "fp", "fn")}
        observed = {k: sum(r["execution"][k] for r in group) for k in ("starts", "errors", "both", "full")}
        totals[condition] = dict(**scores, **observed, valid=len(valid), events=events,
                                 exact=sum(r["answer"] == key for r in group),
                                 renames=sum(events[n] for n in (0, 1, 4, 8)),
                                 charged=sum(r["charged"] for r in group),
                                 median=median(r["charged"] for r in group))
    scores = []
    for block in range(1, 9):
        pair = {r["condition"]: r for r in rows if r["block"] == block}
        scores.append([pair[c]["grade"].get("refresh") for c in CONDITIONS])
    contrasts = []
    for i, j in ((0, 1), (2, 3), (1, 3)):
        pairs = [(s[i], s[j]) for s in scores if s[i] is not None and s[j] is not None]
        contrasts.append(dict(left=CONDITIONS[i], right=CONDITIONS[j], pairs=len(pairs),
                              first=sum(x for x, y in pairs), second=sum(y for x, y in pairs),
                              differences=[y-x for x, y in pairs]))
    return dict(totals=totals, scores=scores, contrasts=contrasts)


def collect(root):
    """Reuse original score and token reconciliation with an ephemeral answer-key manifest."""
    manifest = read_json(HERE / "manifest.json")
    with TemporaryDirectory() as folder, patch.object(read_layers, "HERE", Path(folder)):
        old = read_json(BASE / "reading.json")
        dump(Path(folder) / "reading.json", dict(old, records=manifest["records"]))
        read_layers.collect(root)
        data = read_json(Path(folder) / "reviews.json")
    data["manifest"] = sha(HERE / "manifest.json")
    for row, slot in zip(data["runs"], manifest["records"], strict=True):
        if row["name"] != slot["name"]:
            raise ValueError(row["name"])
        row.update(condition=slot["mode"] + "-" + slot["arm"], block=slot["block"],
                   ruleRetrieved=exposure(root / "reviews" / slot["name"])["original"],
                   execution=execution(root / "reviews" / slot["name"]))
    dump(HERE / "reviews.json", data)
    dump(HERE / "summary.json", summary(data["runs"]))


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
