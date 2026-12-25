"""Verify the archived predictions and calculate stage, paired and sensitivity comparisons."""
import json
from statistics import median
from cohesive_evals.evidence import read_json, sha
from score import score
from study import HERE, ARMS, plan, source


def verify_archive():
    """Reconcile every answer with the registered oracle and the original cumulative code."""
    manifest = read_json(HERE / "manifest.json")
    archive = read_json(HERE / "results.json")
    answers = read_json(HERE / "answers.json")
    if archive["manifest"] != sha(HERE / "manifest.json") or manifest["schedule"] != list(plan()):
        raise ValueError("Changed manifest")
    for filename, digest in manifest["sealed"].items():
        if sha(HERE / filename) != digest:
            raise ValueError(filename)
    if set(answers) != set(manifest["packets"]):
        raise ValueError("Unexpected answer inventory")
    for slot, row in zip(plan(), archive["runs"], strict=True):
        name = slot["name"]
        files = manifest["packets"][name]["files"]
        if (any(row[k] != v for k, v in slot.items()) or files["Search.cs"] != sha(source(HERE.parent, slot))
                or row["charged"] != row["uncached"] + row["output"] or row["fileChanges"] != 0
                or score(slot["stage"], json.dumps(answers[name])) != row["grade"]):
            raise ValueError(name)
    return archive["runs"]


def summarize(group):
    """Keep exact session results separate from individual answers and pooled impact counts."""
    grades = [row["grade"] for row in group]
    if any(g["kind"] != "scored" for g in grades):
        raise ValueError("Report unscored attempts separately")
    return dict(n=len(group),
                display=sum(g["correct"][k] for g in grades for k in "abcdefg"),
                refresh=sum(g["correct"][k] for g in grades for k in "hijklm"),
                impact=sum(g["correct"]["impact"] for g in grades),
                allCorrect=sum(all(g["correct"].values()) for g in grades),
                tp=sum(g["truePositive"] for g in grades),
                fp=sum(g["falsePositive"] for g in grades),
                fn=sum(g["falseNegative"] for g in grades),
                tokens=sum(r["charged"] for r in group),
                uncached=sum(r["uncached"] for r in group),
                output=sum(r["output"] for r in group),
                medianTokens=median(r["charged"] for r in group),
                seconds=median(r["seconds"] for r in group),
                commands=sum(r["commands"] for r in group),
                bytes=sum(r["shellBytes"] for r in group))


def report(rows):
    """Calculate paired direction counts without treating repeated stages as independent chains."""
    for label, subset in (("11", [r for r in rows if r["stage"] == 11]),
                          ("12", [r for r in rows if r["stage"] == 12]),
                          ("all", rows),
                          ("without diagnostic", [r for r in rows if (r["stage"], r["trial"]) != (12, 1)])):
        groups = []
        for arm in ARMS:
            group = sorted((r for r in subset if r["arm"] == arm), key=lambda r: (r["stage"], r["trial"]))
            print(label, arm, summarize(group))
            groups.append(group)
        for metric in ("allCorrect", "display", "refresh", "impact", "tokens", "seconds", "bytes"):
            pairs = [(summarize([left])[metric], summarize([right])[metric])
                     for left, right in zip(*groups, strict=True)]
            print(metric, "first higher", sum(a>b for a,b in pairs), "tie", sum(a==b for a,b in pairs),
                  "second higher", sum(a<b for a,b in pairs))


if __name__ == "__main__":
    report(verify_archive())
