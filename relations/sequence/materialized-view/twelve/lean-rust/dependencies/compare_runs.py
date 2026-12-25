"""Compare the indexed twelve-input controls and candidate from their raw PostgreSQL samples."""
import argparse
from pathlib import Path
from statistics import median
import sys

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from summary import ARMS, measurements


def build_costs(data, shape, append):
    """Extract one top-level counter record per statement and publication."""
    costs = {
        "Documents": "INSERT INTO public.cohesive_paged_documents",
        "Dependencies": "INSERT INTO public.cohesive_paged_dependencies" if append else "WITH wanted AS",
        "Retirement": "DELETE FROM public.cohesive_paged_generations",
    }
    builds = [r["samples"][0] for r in data["runs"]
              if r["arm"] == "leanrust" and r["shape"] == shape and r["step"] < 5]
    for name, prefix in costs.items():
        rows = []
        for sample in builds:
            row, = [cost[1:] for cost in sample["sql"] if data["statements"][cost[0]].startswith(prefix)]
            rows.append(row)
        yield name, rows


def statements(data, shape, append):
    """Report the first publication separately from the four replacement medians."""
    for name, rows in build_costs(data, shape, append):
        yield name, "First", rows[0]
        yield name, "Replace", [median(values) for values in zip(*rows[1:], strict=True)]


def render(before, after):
    """Render comparable client durations and attributed server costs without rounding upstream."""
    lines = [
        "# Indexed Load Search at 100,000 loads",
        "",
        "Each run covers all three implementations. The first build is a single observation.",
        "Replacement values are medians of four builds. Cycle values are medians of twelve",
        "seven-delivery cycles. See the [method and interpretation](README.md).",
        "",
        "| Shape | Run | Implementation | First (s) | Replace (s) | Replace WAL (MiB) | Move (ms) | Busiest (ms) | Cycle (ms) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    details = []
    for shape in ("flat", "skew"):
        for label, data in (("Before", before), ("After", after)):
            for arm, title in ARMS.items():
                m = measurements(data["runs"], shape, arm)
                lines.append(f"| {shape} | {label} | {title} | {m['initial']:.2f} | {m['replacement']:.2f} | "
                             f"{m['build_wal_mib']:.2f} | {m['move']:.2f} | {m['busy']:.2f} | {m['cycle']:.2f} |")
            for name, phase, counts in statements(data, shape, label == "After"):
                calls, rows, plan, elapsed, wal = counts
                details.append(f"| {shape} | {label} | {name} | {phase} | {calls:,.0f} | {rows:,.0f} | "
                               f"{plan:.2f} | {elapsed / 1000:.3f} | {wal / 2**20:.2f} |")
    lines.extend([
        "",
        "## PostgreSQL statements in Lean/Rust",
        "",
        "Counters come from top-level statements. The retirement row count covers generation",
        "records only. Execution time and WAL include cascading document and dependency deletes.",
        "The first build has no old generation. Each replacement counter is a separate median.",
        "",
        "| Shape | Run | Statement | Phase | Calls | Rows | Planning (ms) | Execution (s) | WAL (MiB) |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
        *details,
    ])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate Results.md")
    args = parser.parse_args()
    result = render(*(read_json(d / "performance.json")["conditions"] for d in (HERE.parent, HERE)))
    if args.write:
        (HERE / "Results.md").write_text(result)
    else:
        print(result, end="")
