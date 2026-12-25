"""Compare serial and batched acquisition using the twelve-input runtime reports."""
import argparse
from pathlib import Path
from statistics import median
import sys

from cohesive_evals.evidence import read_json

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE))
from summary import ARMS, measurements


def reports(mode):
    """Return the prior same-strategy control and the new run."""
    return [read_json(root / f"{mode}.json") for root in (BASE / "strategies", HERE)]


def related(data, sample):
    """Select PostgreSQL child and lookup reads, excluding the root scan and reverse seeks."""
    for index, calls, rows, _, elapsed, _ in sample["sql"]:
        sql = data["statements"][index]
        if "jsonb_build_object" in sql and '"public"."loads"' not in sql:
            yield sql, calls, rows, elapsed


def counters(data, shape):
    """Summarize related reads per Lean/Rust replacement, including server execution time."""
    builds = [list(related(data, event["samples"][0])) for event in data["runs"]
              if event["shape"] == shape and event["arm"] == "leanrust" and 0 < event["step"] < 5]
    return [median(sum(row[i] for row in build) for build in builds) for i in (1, 2, 3)]


def render():
    """Generate matched timing and server tables from the recorded verifier outputs."""
    lines = ["# Twelve-input Load Search with 100,000 loads", "",
             "Each run includes both C# controls. First publication is one observation. Other values",
             "are medians. See the [protocol](README.md) for the comparison and timing boundaries.", "",
             "| Strategy | Shape | Run | Implementation | First (s) | Replace (s) | Replace WAL (MiB) | Move (ms) | Busy (ms) | Cycle (ms) |",
             "|---|---|---|---|---:|---:|---:|---:|---:|---:|"]
    server = []
    for mode in ("indexed", "grouped"):
        pair = reports(mode)
        for shape in ("flat", "skew"):
            for session, report in zip(("Before", "After"), pair, strict=True):
                data = report["conditions"]
                for arm, label in ARMS.items():
                    m = measurements(data["runs"], shape, arm)
                    lines.append(f"| {mode} | {shape} | {session} | {label} | {m['initial']:.2f} | "
                                 f"{m['replacement']:.2f} | {m['build_wal_mib']:.2f} | {m['move']:.2f} | "
                                 f"{m['busy']:.2f} | {m['cycle']:.2f} |")
                calls, rows, elapsed = counters(data, shape)
                server.append(f"| {mode} | {shape} | {session} | {calls:,.0f} | {rows:,.0f} | {elapsed / 1000:.3f} |")
    lines.extend(["", "## Lean/Rust PostgreSQL acquisition per replacement", "",
                  "Only the child and lookup SELECT statements are counted. The root scan,",
                  "MongoDB operations, reverse seeks, writes and transaction control are excluded.",
                  "Server execution time excludes client round trips and projection work.", "",
                  "| Strategy | Shape | Run | Calls | Rows | PostgreSQL execution (s) |",
                  "|---|---|---|---:|---:|---:|", *server])
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate Results.md")
    if parser.parse_args().write:
        (HERE / "Results.md").write_text(render())
    else:
        print(render(), end="")
