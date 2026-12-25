"""Generate matched client timings, PostgreSQL costs and separate worker profiles."""
import argparse
from math import ceil
from pathlib import Path
from statistics import median
import sys

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
PRIOR = BASE / "acquisition"
sys.path.insert(0, str(BASE))
from summary import ARMS, measurements

PHASES = {"mongo": "MongoDB preparation and catalog", "postgres": "PostgreSQL connection or checkout",
          "admission": "Transaction start, generation and schema checks", "root": "Root read",
          "hydration": "Related inputs", "projection": "Projection", "write": "Document and dependency write",
          "drain": "Per-delivery MongoDB shutdown", "total": "Whole Rust call"}


def samples(data, shape):
    """Collect the two verified single-root moves in each Lean/Rust cycle."""
    return [s for run in data["runs"] if run["arm"] == "leanrust" and run["shape"] == shape
            for s in run["samples"] if s["mode"] == "move"]


def busiest(data, shape):
    """Measure server work locating owners of the highest-fanout Facility key."""
    events = [s for run in data["runs"] if run["arm"] == "leanrust" and run["shape"] == shape
              for s in run["samples"] if s["mode"] == "busy"]
    seeks = [[c for c in s["sql"] if data["statements"][c[0]].startswith(
        ('SELECT r."id" COLLATE "C" FROM "public"."loads"', "SELECT root FROM public.cohesive_paged_groups"))]
        for s in events]
    if len(seeks) != 12 or any(len(query) != 1 for query in seeks):
        raise ValueError("Expected one owner query shape per busiest rename")
    return tuple(median(query[0][i] for query in seeks) for i in (1, 2, 4))


def render():
    """Derive every table from the four uninstrumented reports and the two separate profiles."""
    lines = ["# Incremental Load Search at 100,000 loads", "",
             "Client medians in milliseconds except replacement in seconds. Each row uses 24 moves,",
             "48 other renames, 12 busiest renames, 12 cycles and four replacements. Each session",
             "includes both C# controls. See the [protocol and limitations](README.md).", "",
             "| Policy | Shape | Session | Implementation | Move | Other rename | Busiest | Cycle | Replace (s) |",
             "|---|---|---|---|---:|---:|---:|---:|---:|"]
    server = []
    owners = []
    for mode in ("indexed", "grouped"):
        for shape in ("flat", "skew"):
            for root, label in ((PRIOR, "Before"), (HERE, "After")):
                data = read_json(root / f"{mode}.json")["conditions"]
                for arm, name in ARMS.items():
                    m = measurements(data["runs"], shape, arm)
                    lines.append(f"| {mode} | {shape} | {label} | {name} | {m['move']:.2f} | "
                                 f"{m['smaller']:.2f} | {m['busy']:.2f} | {m['cycle']:.2f} | {m['replacement']:.2f} |")
                if root == HERE:
                    calls, rows, elapsed = busiest(data, shape)
                    owners.append(f"| {mode} | {shape} | {rows:,.0f} | {calls:g} | {elapsed:.2f} |")
                moves = samples(data, shape)
                totals = [median(sum(row[i] for row in s["sql"]) for s in moves) for i in (1, 3, 4, 5)]
                tail = sorted(s["ms"] for s in moves)[ceil(.95 * len(moves)) - 1]
                server.append(f"| {mode} | {shape} | {label} | {tail:.2f} | {totals[0]:g} | "
                              f"{totals[1]:.3f} | {totals[2]:.3f} | {totals[3]:,.0f} |")
    lines.extend(["", "## Lean/Rust single-root moves", "",
                  "Nearest-rank client p95 over 24 moves. The remaining columns show per-move medians",
                  "from pg_stat_statements. PostgreSQL time excludes round trips and MongoDB.", "",
                  "| Policy | Shape | Session | Client p95 (ms) | SQL calls | Plan (ms) | Execute (ms) | WAL bytes |",
                  "|---|---|---|---:|---:|---:|---:|---:|", *server,
                  "", "## Locating affected roots", "",
                  "PostgreSQL medians for just the owner query on each busiest Facility rename",
                  "in the resident runs. Calls include the final empty page.", "",
                  "| Policy | Shape | Owners | Calls | Execute (ms) |",
                  "|---|---|---:|---:|---:|", *owners,
                  "", "## Instrumented worker", "",
                  "Separate flat indexed runs. Median milliseconds per move inside Rust. Phases omit",
                  "some work including commit and do not add to the median total.", "",
                  "| Phase | Before | After |", "|---|---:|---:|"])
    profiles = [read_json(HERE / name)["movesNs"] for name in ("before.json", "after.json")]
    for key, description in PHASES.items():
        row = [f"{median(sample[key] for sample in profile) / 1e6:.3f}" if profile[0][key] is not None
               else "Once at exit" for profile in profiles]
        lines.append(f"| {description} | {row[0]} | {row[1]} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    if parser.parse_args().write:
        (HERE / "Results.md").write_text(render())
    else:
        print(render(), end="")
