"""Recompute matched timing and PostgreSQL tables from the recorded observations."""
import argparse
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
ARMS = {"conventional": "Conventional C#", "cohesive": "Cohesive C#", "leanrust": "Lean/Rust"}


def counters(samples):
    """Sum the top-level statement counters within one operation or cycle."""
    costs = [cost for sample in samples for cost in sample["sql"]]
    return dict(calls=sum(c[1] for c in costs), exec_ms=sum(c[4] for c in costs),
                wal_mib=sum(c[5] for c in costs) / 2**20)


def measurements(runs, shape, arm):
    """Return initial, replacement and mixed-cycle statistics for one resident worker."""
    group = [step["samples"] for step in runs if step["shape"] == shape and step["arm"] == arm]
    initial, builds, cycles = group[0][0], group[1:5], group[5:]
    totals = [sum(s["ms"] for s in row) for row in cycles]
    samples = [s for row in cycles for s in row]
    result = dict(initial=initial["ms"] / 1000, replacement=median(row[0]["ms"] for row in builds) / 1000,
                  move=median(s["ms"] for s in samples if s["mode"] == "move"),
                  smaller=median(s["ms"] for s in samples if s["mode"] not in ("busy", "move")),
                  busy=median(s["ms"] for s in samples if s["mode"] == "busy"),
                  cycle=median(totals), cycle_total=sum(totals) / 1000)
    for label, series in (("build", builds), ("mixed", cycles)):
        records = list(map(counters, series))
        for metric in ("calls", "exec_ms", "wal_mib"):
            result[label + "_" + metric] = median(r[metric] for r in records)
    return result


def statement_total(data, samples, prefix):
    """Accumulate elapsed PostgreSQL execution time under a known query prefix."""
    return sum(c[4] for sample in samples for c in sample["sql"]
               if data["statements"][c[0]].lstrip().lower().startswith(prefix))


def render(data, stock):
    """Emit the human-readable tables checked against the full result files."""
    lines = ["# Twelve-input Load Search at 100,000 loads", "",
             "Recreate these tables with [summary.py](summary.py). See the [method](Benchmark.md) for timing boundaries.",
             "", "## Original indexes", "",
             "One initial flat publication per implementation with the extended deadline.", "",
             "| Implementation | Initial (s) | PostgreSQL execution (s) | WAL (MiB) |",
             "|---|---:|---:|---:|"]
    for arm, name in ARMS.items():
        sample = stock["samples"][arm]
        sql = sample["costs"]
        seconds = sum(c["execMs"] for c in sql) / 1000
        wal = sum(c["walBytes"] for c in sql) / 2**20
        lines.append(f'| {name} | {sample["ms"]/1000:.2f} | {seconds:.2f} | {wal:.1f} |')
    indexed = next(r["samples"][0] for r in data["runs"] if r["shape"] == "flat"
                   and r["step"] == 0 and r["arm"] == "leanrust")
    baseline = stock["samples"]["leanrust"]
    lines.extend(["", "### Rust child acquisition during the first flat publication", "",
                  "PostgreSQL execution seconds across 2,000 calls per table in each run.", "",
                  "| Table | Original indexes (s) | With ordinal indexes (s) |", "|---|---:|---:|"])
    totals = [0.0, 0.0]
    for table in ("shipments", "tracking_events", "dispatch_notes"):
        token = f'FROM "public"."{table}" AS t'
        full, = [c for c in baseline["costs"] if token in c["query"]]
        alternative, = [c for c in indexed["sql"] if token in data["statements"][c[0]]]
        if full["calls"] != 2000 or alternative[1] != 2000:
            raise ValueError("Incomplete child scan series")
        original, improved = full["execMs"] / 1000, alternative[4] / 1000
        totals[0] += original
        totals[1] += improved
        lines.append(f"| {table} | {original:.3f} | {improved:.3f} |")
    lines.append(f"| **Total** | **{totals[0]:.3f}** | **{totals[1]:.3f}** |")
    lines.extend(["", "## With supplemental ordinal indexes", "",
                  "Initial publication is a single observation. Replacement and cycle times are medians.",
                  "Each cycle contains two moves, four smaller renames and one busiest-key rename.", "",
                  "| Shape | Implementation | Initial (s) | Replacement (s) | Move (ms) | Smaller rename (ms) | Busiest (ms) | Cycle (ms) | All 12 cycles (s) |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|"])
    sql_rows = []
    for shape in ("flat", "skew"):
        for arm, name in ARMS.items():
            metrics = measurements(data["runs"], shape, arm)
            prefix = f"| {shape} | {name} | "
            columns = ("initial", "replacement", "move", "smaller", "busy", "cycle", "cycle_total")
            lines.append(prefix + " | ".join(f"{metrics[k]:.2f}" for k in columns) + " |")
            sql_rows.append(prefix + " | ".join(f"{metrics[k]:.1f}" for k in (
                "build_calls", "build_exec_ms", "build_wal_mib",
                "mixed_calls", "mixed_exec_ms", "mixed_wal_mib")) + " |")
    lines.extend(["", "### PostgreSQL work", "",
                  "Each column is a separate median of per-replacement or per-cycle sums.",
                  "Statement counts include transaction control. Execution time excludes planning.",
                  "", "| Shape | Implementation | Replacement calls | Execution (ms) | WAL (MiB) | Cycle calls | Execution (ms) | WAL (MiB) |",
                  "|---|---|---:|---:|---:|---:|---:|---:|", *sql_rows, "",
                  "### Lean/Rust replacement costs", "",
                  "Median PostgreSQL execution time for two statements in each replacement.", "",
                  "| Shape | Reconcile lookup dependencies (s) | Retire previous generation (s) |",
                  "|---|---:|---:|"])
    for shape in ("flat", "skew"):
        builds = [r["samples"] for r in data["runs"] if r["shape"] == shape and r["arm"] == "leanrust"
                  and 1 <= r["step"] <= 4]
        times = [median(statement_total(data, samples, prefix) for samples in builds) / 1000
                 for prefix in ("with wanted as", "delete from public.cohesive_paged_generations")]
        if min(times) <= 0:
            raise ValueError("Expected the measured dependency and retirement statements")
        lines.append(f"| {shape} | {times[0]:.2f} | {times[1]:.2f} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update Results.md from the checked-in evidence")
    args = parser.parse_args()
    result = render(read_json(HERE / "performance.json")["conditions"], read_json(HERE / "stock.json")["conditions"])
    if args.write:
        (HERE / "Results.md").write_text(result)
    else:
        print(result, end="")
