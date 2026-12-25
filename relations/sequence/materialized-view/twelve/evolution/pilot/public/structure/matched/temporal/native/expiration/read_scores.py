"""Grade exact displays and distinct owner sets, keeping current and proposed behavior separate."""
import json
from pathlib import Path
import sys
from cohesive_evals.evidence import dump, read_json, sha
from collect import counters
from review21 import HERE, oracle


def score(answer):
    """Score each observation and compare predicted changes with actual changes."""
    key = oracle()
    if not isinstance(answer, dict) or set(answer) != set(key):
        return {"kind": "malformed"}
    totals = {}
    for field, expected in key.items():
        if not isinstance(answer[field], list) or len(answer[field]) != len(expected):
            return {"kind": "malformed"}
        totals[field] = sum(x == y for x, y in zip(answer[field], expected, strict=True))
    tp = fp = fn = 0
    for before, after in (("names", "future"), ("owners", "refresh")):
        for i, value in enumerate(key[before]):
            actual = value != key[after][i]
            predicted = answer[before][i] != answer[after][i]
            tp += predicted and actual
            fp += predicted and not actual
            fn += actual and not predicted
    return dict(kind="graded", **totals, tp=tp, fp=fp, fn=fn)


def collect(root):
    """Check the sealed input hashes and usage before retaining structured answers only."""
    manifest = read_json(HERE / "reading.json")
    if manifest["answers"] != oracle() or manifest["script"] != sha(HERE / "review21.py"):
        raise ValueError("Review drift")
    rows = []
    for slot in manifest["records"]:
        name = slot["name"]
        for path, digest in slot["files"].items():
            if sha(root / "reading" / name / path) != digest:
                raise ValueError(name)
        folder = root / "reviews" / name
        session = read_json(folder / "session.json")
        answers = []
        for event in map(json.loads, (folder / "events.jsonl").read_text().splitlines()):
            item = event["params"].get("item", {})
            if event["method"] == "item/completed" and item.get("phase") == "final_answer":
                answers.append(item["text"])
        try:
            answer = json.loads(answers[0]) if len(answers) == 1 else None
        except ValueError:
            answer = None
        rows.append(dict(name=name, arm=slot["arm"], stop=session["stop"], answer=answer,
                         **counters(folder, session), grade=score(answer)))
    dump(HERE / "reviews.json", dict(manifest=sha(HERE / "reading.json"), runs=rows))


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
