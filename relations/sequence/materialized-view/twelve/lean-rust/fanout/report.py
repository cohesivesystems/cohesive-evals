"""Summarize high-fanout refreshes without folding cursor declaration into row counts."""
import argparse
from math import ceil
from pathlib import Path
from statistics import median
import sys

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
from summary import ARMS, measurements


def sessions(mode):
    """Return verified resident and candidate reports for one reverse policy."""
    return [read_json(root / f"{mode}.json") for root in (BASE / "incremental", HERE)]


def activity(data, sample):
    """Classify observed top-level PostgreSQL costs for a Lean/Rust delivery."""
    result = dict(opens=0, reads=0, owners=0, writes=0, persist=0)
    for i, calls, rows, _, elapsed, _ in sample["sql"]:
        sql = data["statements"][i]
        if sql.startswith("DECLARE cohesive_owners "):
            result["opens"] += calls
        elif sql.startswith(("SELECT root FROM public.cohesive_paged_groups",
                             'SELECT r."id" COLLATE "C" FROM "public"."loads"', "FETCH FORWARD ")):
            result["reads"] += calls
            result["owners"] += rows
        elif sql.startswith(("INSERT INTO public.cohesive_paged_documents", "WITH packed AS (",
                             "WITH refreshed AS (")):
            result["writes"] += calls
            result["persist"] += elapsed
    return result


def render():
    """Reconstruct client and server tables from the raw schedules."""
    lines = ["# High-fanout Load Search at 100,000 loads", "",
             "All times are milliseconds except replacement in seconds. Each session includes both",
             "C# controls. Busiest is the median of 12 renames. The slowest of 12 is shown separately.",
             "See the [protocol](README.md) for the workload and comparison limits.", "",
             "| Policy | Shape | Session | Implementation | Busiest | Max | Other rename | Move | Cycle | Replace (s) |",
             "|---|---|---|---|---:|---:|---:|---:|---:|---:|"]
    server = []
    traces = []
    for mode in ("grouped", "indexed"):
        pair = sessions(mode)
        for shape in ("flat", "skew"):
            for label, report in zip(("Before", "After"), pair, strict=True):
                data = report["conditions"]
                for arm, name in ARMS.items():
                    m = measurements(data["runs"], shape, arm)
                    busy = [s for run in data["runs"] if run["shape"] == shape and run["arm"] == arm
                            for s in run["samples"] if s["mode"] == "busy"]
                    if len(busy) != 12:
                        raise ValueError("Incomplete rename schedule")
                    peak = max(s["ms"] for s in busy)
                    lines.append(f"| {mode} | {shape} | {label} | {name} | {m['busy']:.2f} | {peak:.2f} | "
                                 f"{m['smaller']:.2f} | {m['move']:.2f} | {m['cycle']:.2f} | {m['replacement']:.2f} |")
                    if arm != "leanrust":
                        continue
                    costs = [activity(data, s) for s in busy]
                    a = {key: median(c[key] for c in costs) for key in costs[0]}
                    owners = busy[0]["roots"]
                    # Top-level counters include DECLARE but omit FETCH. Only compare
                    # statement types that PostgreSQL reports for both implementations.
                    server.append(f"| {mode} | {shape} | {label} | {owners:,} | {ceil(owners/50)} | "
                                  f"{a['writes']:g} | {a['persist']:.2f} |")
                    if mode == "grouped":
                        trace = read_json(HERE / f"{label.lower()}-{shape}.json")["conditions"]
                        observations = [s for s in trace["samples"] if s["mode"] == "busy"]
                        opens = median(len(s["openMs"]) for s in observations)
                        reads = median(len(s["readMs"]) for s in observations)
                        elapsed = median(sum(s["openMs"]) + sum(s["readMs"]) for s in observations)
                        traces.append(f"| {shape} | {label} | {owners:,} | {opens:g} | {reads:g} | {elapsed:.3f} |")
    lines.extend(["", "## Lean/Rust PostgreSQL work per busiest rename", "",
                  "Median top-level write calls and execution time from pg_stat_statements. One compound",
                  "statement includes both documents and dependencies. Execution times exclude network waits.",
                  "", "| Policy | Shape | Session | Owners | Pages | Write calls | Writes (ms) |",
                  "|---|---|---|---:|---:|---:|---:|", *server,
                  "", "## Grouped owner discovery in separate logging runs", "",
                  "Median PostgreSQL execute durations summed per busiest rename. Before uses keyset SELECTs.",
                  "After includes DECLARE and every FETCH. Both count the terminal empty page.",
                  "", "| Shape | Session | Owners | Declarations | Owner reads | Discovery (ms) |",
                  "|---|---|---:|---:|---:|---:|", *traces])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    if parser.parse_args().write:
        (HERE / "Results.md").write_text(render())
    else:
        print(render(), end="")
