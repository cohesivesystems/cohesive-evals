"""Render the two matched strategy runs alongside the ordered-edge baseline."""
import argparse
from pathlib import Path
from statistics import median
import sys

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from summary import ARMS, measurements

REPORTS = {"edges": HERE.parent / "dependencies/performance.json",
           "indexed": HERE / "indexed.json", "grouped": HERE / "grouped.json"}


def publications(data, shape):
    """Return individual PostgreSQL counter rows keyed by their write destination."""
    for row in data["runs"]:
        if row["shape"] != shape or row["arm"] != "leanrust" or row["step"] >= 5:
            continue
        sample, = row["samples"]
        writes = {}
        for index, calls, rows, plan, elapsed, wal in sample["sql"]:
            sql = data["statements"][index]
            for name, token in (("documents", "INSERT INTO public.cohesive_paged_documents"),
                                ("edges", "INSERT INTO public.cohesive_paged_dependencies"),
                                ("grouped", "INSERT INTO public.cohesive_paged_groups"),
                                ("retire", "DELETE FROM public.cohesive_paged_generations")):
                if token in sql:
                    if name in writes:
                        raise ValueError(f"Multiple {name} statements")
                    writes[name] = (calls, rows, plan, elapsed, wal)
        yield writes


def render():
    """Compute client and PostgreSQL medians directly from the three result files."""
    lines = ["# Load Search with 100,000 loads", "",
             "Each session includes both C# controls. The edge session is the [previous run](../dependencies/README.md).",
             "See the [method](README.md) for assumptions and timing boundaries.", "",
             "| Data | Session | Implementation | First (s) | Replace (s) | Replace WAL (MiB) | Move (ms) | Busiest (ms) | Cycle (ms) |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|"]
    costs = []
    for shape in ("flat", "skew"):
        for mode, path in REPORTS.items():
            data = read_json(path)["conditions"]
            for arm, label in ARMS.items():
                m = measurements(data["runs"], shape, arm)
                lines.append(f"| {shape} | {mode} | {label} | {m['initial']:.2f} | {m['replacement']:.2f} | "
                             f"{m['build_wal_mib']:.2f} | {m['move']:.2f} | {m['busy']:.2f} | {m['cycle']:.2f} |")
            _, *rebuilds = publications(data, shape)
            for name in ("documents", "edges", "grouped", "retire"):
                if name not in rebuilds[0]:
                    continue
                samples = [r[name] for r in rebuilds]
                calls, rows, planning, elapsed, wal = map(median, zip(*samples, strict=True))
                costs.append(f"| {shape} | {mode} | {name} | {calls:,.0f} | {rows:,.0f} | "
                             f"{planning:.2f} | {elapsed / 1000:.3f} | {wal / 2**20:.2f} |")
    lines.extend(["", "## Lean/Rust replacement statements", "",
                  "Each column is a median over four replacements. The retirement statement deletes one",
                  "generation. Its execution time and WAL include cascades. Indexed routing issued no",
                  "dependency writes. The table omits setup, acquisition, checkpoint and verification work.", "",
                  "| Data | Session | Statement | Calls | Rows | Plan (ms) | Execution (s) | WAL (MiB) |",
                  "|---|---|---|---:|---:|---:|---:|---:|", *costs])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate Results.md")
    if parser.parse_args().write:
        (HERE / "Results.md").write_text(render())
    else:
        print(render(), end="")
