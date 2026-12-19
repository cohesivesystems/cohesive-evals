"""Reconcile cache intervals and compute within-block differences for stage 24."""
import json
from pathlib import Path
from statistics import mean
import sys
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import context_results
from factorial_study import HERE, VARIANTS, context, delivery_slot, schedule
import fleet_results
import index_results
import overview_results


def initial_usage(root):
    """Extend the first-request input checks with generated tokens for the same event."""
    rows = context_results.initial_usage(root)
    for row in rows:
        path = root / "live" / row["name"] / "draft/events.jsonl"
        with path.open() as stream:
            usage = next(event["params"]["tokenUsage"] for event in map(json.loads, stream)
                         if event["method"] == "thread/tokenUsage/updated")
        if usage["total"]["outputTokens"] != usage["last"]["outputTokens"]:
            raise ValueError(row["name"])
        row["output"] = usage["last"]["outputTokens"]
    return rows


def usage(row, first):
    """Split observed inputs at the first response and reject inconsistent usage counters."""
    totals = {k: row["writing"][k] + row["review"][k] for k in ("uncached", "cached", "output")}
    opening = first["input"] - first["cached"]
    if (row["name"] != first["name"] or opening != row["writing"]["openingUncached"]
            or totals["uncached"] + totals["output"] != row["charged"]):
        raise ValueError(row["name"])
    result = dict(firstOutput=first["output"], laterOutput=totals["output"] - first["output"],
                  firstUncached=opening, firstCached=first["cached"],
                  laterUncached=totals["uncached"] - opening,
                  laterCached=totals["cached"] - first["cached"], **totals)
    if min(result.values()) < 0:
        raise ValueError(row["name"])
    return result


def cache_totals(rows):
    """Return token-weighted reuse for each interval, leaving zero-input rates undefined."""
    stats = {}
    for interval, cached, uncached in (("first", "firstCached", "firstUncached"),
                                       ("later", "laterCached", "laterUncached"),
                                       ("all", "cached", "uncached")):
        hits = sum(r[cached] for r in rows)
        misses = sum(r[uncached] for r in rows)
        total = hits + misses
        stats[interval] = dict(input=total, cached=hits, uncached=misses,
                               reuse=hits / total if total else None)
    return stats


def contrasts(groups):
    """Average simple effects and their interaction over complete matched blocks."""
    effects = {}
    for label, positive, negative in (
            ("commentOnly", ["Comment"], ["Plain"]),
            ("commentWithAutomatic", ["Both"], ["Automatic"]),
            ("automaticOnly", ["Automatic"], ["Plain"]),
            ("automaticWithComment", ["Both"], ["Comment"]),
            ("interaction", ["Both", "Plain"], ["Comment", "Automatic"])):
        effects[label] = {}
        for key in ("used", "passed", "lines", "charged", "firstUncached", "laterUncached", "output"):
            effects[label][key] = mean(sum(g[v][key] for v in positive) - sum(g[v][key] for v in negative)
                                       for g in groups)
    return effects


def summary():
    """Join each scheduled session to its own opening request and verification evidence."""
    with patch.object(overview_results, "HERE", HERE):
        data = overview_results.summarize()
    blocks = {(g["trial"], g["repeat"], g["condition"]): g for g in data["groups"]}
    rows = read_json(HERE / "results/results.json")["runs"]
    for row, first in zip(rows, read_json(HERE / "initial_usage.json"), strict=True):
        block = blocks[row["trial"], row["repeat"], row["condition"]]
        block[row["variant"]].update(usage(row, first), passed=row["final"]["kind"] == "passed")
    for variant in VARIANTS:
        cells = [g[variant] for g in data["groups"]]
        cache = cache_totals(cells)
        for period, key in (("first", "firstOutput"), ("later", "laterOutput"), ("all", "output")):
            cache[period]["output"] = sum(c[key] for c in cells)
            cache[period]["charged"] = cache[period]["uncached"] + cache[period]["output"]
        data["totals"][variant]["cache"] = cache
    data["effects"] = contrasts(data["groups"])
    return data


def receipt(slot, work, paths):
    """Check automatic context only for the two scheduled automatic variants."""
    return context.receipt(delivery_slot(slot), work, paths)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    with patch.object(context_results, "schedule", schedule), patch.object(context_results, "receipt", receipt):
        dump(HERE / "delivery.json", context_results.deliveries(root))
        dump(HERE / "initial_usage.json", initial_usage(root))
    with patch.object(fleet_results, "HERE", HERE):
        dump(HERE / "measurements.json", fleet_results.collect(root))
    with patch.object(index_results, "HERE", HERE):
        dump(HERE / "adoption.json", index_results.adoption(root))
    dump(HERE / "summary.json", summary())
