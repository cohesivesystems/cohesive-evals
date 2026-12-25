"""Collect successful fleet measurements separately from the inherited grades."""
from collections import Counter
from pathlib import Path
from statistics import median
import sys

from cohesive_evals.evidence import dump, read_json
from fleet import HERE, IDS
from pool_results import effort


def collect(root):
    """Match the local runner measurements to the archived checkpoints and sealed scorer."""
    slots = read_json(HERE / "manifest.json")["records"]
    results = read_json(HERE / "results/results.json")["runs"]
    measurements = []
    for slot, row in zip(slots, results, strict=True):
        for phase in ("draft", "final"):
            path = root / phase / "grades" / row["name"]
            grade = read_json(path / "grade.json")
            if (grade["name"] != slot["name"] or grade["scorer"] != slot["scorer"]
                    or grade["images"] != slot["images"] or grade["source"] != row[phase]["source"]
                    or grade["kind"] != row[phase]["kind"]):
                raise ValueError(path)
            if grade["kind"] != "passed":
                continue
            observed = read_json(path / "runtime.log")
            if observed != grade["verdicts"] or observed["passed"] != list(IDS):
                raise ValueError(path)
            measurements.append(dict(name=row["name"], phase=phase, source=grade["source"],
                                     allocatedBytes=observed["bytes24"], elapsedTicks=observed["ticks24"]))
    return measurements


def summarize():
    """Report effort for every scheduled pair and allocations only for successful finals."""
    results = read_json(HERE / "results/results.json")["runs"]
    metrics = read_json(HERE / "measurements.json")
    final = {m["name"]: m["allocatedBytes"] for m in metrics if m["phase"] == "final"}
    arms = ("Conventional", "Cohesive")
    pairs = {}
    totals = {}
    for row in results:
        key = (row["trial"], row["repeat"], row["condition"])
        pair = pairs.setdefault(key, {})
        if row["arm"] in pair:
            raise ValueError(key)
        pair[row["arm"]] = dict(**effort(row), allocatedBytes=final.get(row["name"]))
    if len(pairs) != 8 or any(set(pair) != set(arms) for pair in pairs.values()):
        raise ValueError("Incomplete pairing")
    for arm in arms:
        rows = [r for r in results if r["arm"] == arm]
        allocations = [final[r["name"]] for r in rows if r["name"] in final]
        totals[arm] = dict(
            outcomes={p: dict(Counter(r[p]["kind"] for r in rows)) for p in ("draft", "final")},
            revised=sum(r["draft"]["source"] != r["final"]["source"] for r in rows),
            medianTokens=median(r["charged"] for r in rows),
            medianAllocatedBytes=median(allocations) if allocations else None,
            effort={k: sum(pair[arm][k] for pair in pairs.values()) for k in effort(rows[0])})
    return dict(totals=totals, pairs=[dict(trial=t, repeat=r, condition=c, **values)
                                     for (t, r, c), values in pairs.items()])


if __name__ == "__main__":
    dump(HERE / "measurements.json", collect(Path(sys.argv[1])))
    dump(HERE / "summary.json", summarize())
