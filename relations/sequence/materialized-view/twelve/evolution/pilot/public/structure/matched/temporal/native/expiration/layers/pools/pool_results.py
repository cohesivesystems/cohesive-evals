"""Recompute stage 23 paired measurements from archived grades, source profiles and usage."""
from collections import Counter
from statistics import median

from cohesive_evals.evidence import dump, read_json
from read_pools import HERE, oracle


def effort(row):
    """Keep verification cost separate and count method signature changes as removal and addition."""
    scope = row["final"]["scope"]
    profile = row["change"]
    return dict(writing=row["writing"]["charged"], verification=row["review"]["charged"],
                charged=row["charged"], added=scope["added"], removed=scope["removed"],
                lines=scope["added"] + scope["removed"], regions=scope["regions"],
                editedMethods=len(profile["edited"]), addedMethods=len(profile["added"]),
                droppedMethods=len(profile["dropped"]))


def summarize():
    """Require matched arm, repeat, condition and review identity before reporting any contrasts."""
    reviews = read_json(HERE / "reviews.json")["runs"]
    authors = read_json(HERE / "results/results.json")["runs"]
    key = oracle()
    arms = ("Conventional", "Cohesive")
    pairs = {}
    totals = {}
    for review, row in zip(reviews, authors, strict=True):
        if review["name"] != row["name"] or row["charged"] != sum(row[p]["charged"] for p in ("writing", "review")):
            raise ValueError(row["name"])
        pair = pairs.setdefault((row["trial"], row["repeat"], row["condition"]), {})
        if row["arm"] in pair:
            raise ValueError(row["name"])
        pair[row["arm"]] = effort(row)
    if len(pairs) != 8 or any(set(pair) != set(arms) for pair in pairs.values()):
        raise ValueError("Incomplete pairing")
    for arm in arms:
        group = [r for r in authors if r["arm"] == arm]
        predictions = [r for r in reviews if r["arm"] == arm]
        valid = [r for r in predictions if r["grade"]["kind"] == "graded"]
        scores = {k: sum(r["grade"][k] for r in valid) for k in key}
        counts = {k: dict(Counter(r[k]["kind"] for r in group)) for k in ("draft", "final")}
        totals[arm] = dict(
            valid=len(valid), exact=sum(r["answer"] == key for r in predictions),
            readTokens=sum(r["charged"] for r in predictions), scores=scores, grades=counts,
            corrected={kind: sum(r["draft"]["kind"] == kind and r["final"]["kind"] == "passed" for r in group)
                       for kind in ("behavior", "runtime")},
            revised=sum(r["draft"]["source"] != r["final"]["source"] for r in group),
            medianTokens=median(r["charged"] for r in group),
            effort={k: sum(pair[arm][k] for pair in pairs.values()) for k in effort(group[0])})
    return dict(totals=totals, pairs=[dict(trial=t, repeat=r, condition=c, **values)
                                     for (t, r, c), values in pairs.items()])


if __name__ == "__main__":
    dump(HERE / "summary.json", summarize())
