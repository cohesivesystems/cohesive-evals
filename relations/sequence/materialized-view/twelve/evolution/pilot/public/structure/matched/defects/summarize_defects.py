"""Recompute diagnosis scores, check the archived applications and print matched outcomes."""
import json
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import read_json, sha
from design import diagnosis
from seeds import ARMS, TARGETS, schedule

HERE = Path(__file__).resolve().parent


def verified(root=HERE, plan=schedule, score_answer=diagnosis):
    """Reject changed answers, unmatched submissions and incomplete passing grades."""
    manifest = read_json(root/"manifest.json")
    archive = read_json(root/"results/results.json")
    if archive["manifest"] != sha(root/"manifest.json") or manifest["schedule"] != list(plan()):
        raise ValueError("Changed schedule or inputs")
    rows = []
    for slot, row in zip(plan(), archive["runs"], strict=True):
        name = slot["name"]
        control = manifest["controls"][len(rows)]
        grade = row["grade"]
        score = score_answer(json.dumps(row["answer"]), slot["kind"], control["line"])
        phases = [row["review"], row["repair"]]
        if (row["name"] != name or any(control[k] != v for k, v in slot.items())
                or sha(root/"results"/f"{name}.cs") != row["source"]
                or row["seal"]["initial"] != control["supplied"] or row["diagnosis"] != score
                or row["review"]["fileChanges"] or row["stop"] != "completed"
                or any(p["charged"] != p["uncached"] + p["output"] for p in phases)
                or sum(p["charged"] for p in phases) > manifest["tokens"]
                or sum(p["seconds"] for p in phases) > manifest["seconds"]
                or (row["source"] == control["supplied"]) != (row["added"] + row["removed"] == 0)
                or grade["kind"] == "passed" and (grade["passed"] != 31 or grade["failed"] or not grade["reopened"])):
            raise ValueError(name)
        rows.append(dict(**row, arm=slot["arm"], trial=slot["trial"], fault=slot["kind"],
                         restored=row["source"] == control["clean"], passed=grade["kind"] == "passed"))
    return rows


def totals(group):
    """Count predictions and grades independently and keep clean edits visible."""
    scores = [r["diagnosis"] for r in group]
    if any(s["status"] != "scored" for s in scores):
        raise ValueError("Report malformed diagnoses separately")
    return dict(n=len(group), exact=sum(s["exact"] for s in scores),
                localized=sum(s["localized"] is True for s in scores),
                predictions={k:sum(s["predictions"][k] for s in scores) for k in TARGETS},
                passed=sum(r["passed"] for r in group),
                both=sum(r["passed"] and r["diagnosis"]["exact"] for r in group),
                restored=sum(r["restored"] for r in group),
                opening=sum(r["review"]["openingUncached"] for r in group),
                edits=sum(r["source"] != r["seal"]["initial"] for r in group),
                added=sum(r["added"] for r in group), removed=sum(r["removed"] for r in group),
                **{phase:{key:round(sum(r[phase][key] for r in group), 3)
                          for key in ("charged", "output", "cached", "seconds", "commands", "shellBytes")}
                   for phase in ("review", "repair")})


def compare(rows):
    """Pair costs by trial and symptom, always subtracting conventional from Cohesive."""
    for arm in ARMS:
        group = [r for r in rows if r["arm"] == arm]
        print(arm, totals(group))
    for phases in (("review",), ("repair",), ("review", "repair")):
        costs = {(r["trial"], r["fault"], r["arm"]):sum(r[p]["charged"] for p in phases) for r in rows}
        differences = [costs[t,k,ARMS[1]] - costs[t,k,ARMS[0]] for t,k,a in costs if a == ARMS[0]]
        print(phases, differences, "median", median(differences))


if __name__ == "__main__":
    runs = verified()
    for label in ("faulty", "clean", "all"):
        print(label)
        compare([r for r in runs if label == "all" or (label == "clean") == (r["fault"] == "clean")])
