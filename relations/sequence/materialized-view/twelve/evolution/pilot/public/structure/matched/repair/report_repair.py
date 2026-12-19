"""Recompute matched repair outcomes from the archived sources and structured answers."""
from collections import Counter

from cohesive_evals.evidence import read_json
from variants import ARMS, HERE


def classified(row, result):
    """Keep an earlier failure distinct from an observed escape of the seeded fault."""
    grade = result["grade"]
    if grade["kind"] != "behavior":
        return grade["kind"]
    if grade["failed"] == row["baseline"]["failed"]:
        return "escape"
    if row["case"] == "clean" or grade["passed"] < row["baseline"]["passed"]:
        return "regression"
    return "different failure"


def describe(group):
    """Charge failed attempts to the group and leave zero-success ratios undefined."""
    grades = Counter(classified(row,r) for row,r in group)
    totals = {phase:sum(r[phase]["charged"] for _,r in group) for phase in ("review","repair")}
    tokens = sum(totals.values())
    lines = sum(r["scope"]["added"] + r["scope"]["removed"] for _,r in group)
    scores = [r["detection"] for _,r in group]
    return dict(n=len(group), exact=sum(bool(s.get("exact")) for s in scores),
                hits=sum(bool(s.get("hits")) for s in scores),
                extras=sum(bool(s.get("extra")) for s in scores),
                malformed=sum(s["status"] != "scored" for s in scores),
                edited=sum(r["source"] != r["seal"]["initial"] for _,r in group),
                capped=sum(r["stop"] == "token-budget" for _,r in group),
                grades=dict(grades), **totals, tokens=tokens, lines=lines,
                tokens_per_pass=tokens/grades["passed"] if grades["passed"] else None,
                lines_per_pass=lines/grades["passed"] if grades["passed"] else None)


def summarize(pairs):
    """Compare assignments on exactly the same stack, application fault and repetition."""
    for arm in ARMS:
        for clean in (False,True):
            stack = [(row,res) for row,res in pairs if row["arm"] == arm and (row["case"] == "clean") == clean]
            for condition in ("build","exercise"):
                group = [(row,r) for row,r in stack if row["condition"] == condition]
                print(arm, "clean" if clean else "faulty", condition, describe(group))
            matched = {(row["case"],row["repeat"],row["condition"]):r for row,r in stack}
            for metric in ("exact","pass"):
                counts = Counter()
                for case,repeat,condition in matched:
                    if condition != "build":
                        continue
                    both = [matched[case,repeat,c] for c in ("build","exercise")]
                    if metric == "exact":
                        flags = [bool(r["detection"].get("exact")) for r in both]
                    else:
                        flags = [r["grade"]["kind"] == "passed" for r in both]
                    counts[tuple(flags)] += 1
                print(metric, dict(counts))


if __name__ == "__main__":
    records = read_json(HERE/"manifest.json")["records"]
    results = read_json(HERE/"results/results.json")["runs"]
    pairs = list(zip(records,results,strict=True))
    if any(row["name"] != r["name"] for row,r in pairs):
        raise ValueError("Wrong session order")
    summarize(pairs)
