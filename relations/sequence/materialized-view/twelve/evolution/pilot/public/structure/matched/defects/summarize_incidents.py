"""Reconcile archived symptom diagnoses and report individual and paired outcomes."""
from pathlib import Path

from seeds import ARMS
from summarize_defects import verified
from symptoms import diagnose, schedule


def score(text, kind, lines):
    """Score only submitted locations, independently of the incident label."""
    return diagnose(text, lines)


def runs():
    """Return verified results in the frozen pair order."""
    return verified(Path(__file__).resolve().parent/"incidents", schedule, score)


def totals(group):
    """Separate exact site sets from repairs and include all attempts in costs."""
    scores = [r["diagnosis"] for r in group]
    if any(s["status"] != "scored" for s in scores):
        raise ValueError("Report malformed attempts separately")
    return dict(n=len(group), exact=sum(s["exact"] for s in scores),
                hits=sum(len(s["hits"]) for s in scores), extra=sum(len(s["extra"]) for s in scores),
                passed=sum(r["passed"] for r in group), restored=sum(r["restored"] for r in group),
                both=sum(r["diagnosis"]["exact"] and r["passed"] for r in group),
                edited=sum(r["source"] != r["seal"]["initial"] for r in group),
                added=sum(r["added"] for r in group), removed=sum(r["removed"] for r in group),
                opening=sum(r["review"]["openingUncached"] for r in group),
                **{phase:{k:round(sum(r[phase][k] for r in group), 3)
                          for k in ("charged", "output", "commands", "seconds", "shellBytes")}
                   for phase in ("review", "repair")})


def sites(row):
    """Count the seeded locations without consulting a candidate answer."""
    if row["fault"] == "clean":
        return 0
    return 2 if row["fault"].endswith("-both") else 1


def compare(group):
    """Print phase totals and paired combined token differences in the scheduled order."""
    for arm in ARMS:
        print(arm, totals([r for r in group if r["arm"] == arm]))
    cost = {(r["trial"], r["fault"], r["arm"]): r["review"]["charged"] + r["repair"]["charged"]
            for r in group}
    print("Cohesive minus conventional", [cost[t,k,ARMS[1]] - cost[t,k,ARMS[0]]
                                         for t,k,a in cost if a == ARMS[0]])


if __name__ == "__main__":
    rows = runs()
    for counts in ((0,), (1,), (2,), (1,2), (0,1,2)):
        print("Sites", counts)
        compare([r for r in rows if sites(r) in counts])
