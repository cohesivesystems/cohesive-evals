"""Measure the frozen failure, manual correction and helper port on the same new SDK and databases."""
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/publication-telemetry"))
from checkpoint import record, sha
from telemetry import grade
from transfer import sizes
from warehouse_replay import apply


def compare(root, previous, output):
    """Reject changed trial evidence. Grade each variant independently without changing the historical grade."""
    original = previous / "frozen/gpt-6.2-sol-publication-telemetry-2-cohesive-mcp/submission.patch"
    if sha(original) != "40c5241f7ca5e71b79b6e497db0a72bcbbf4b7ff6a7412ce0def263dd30f31f4":
        raise ValueError("Unexpected #375 trial 2 submission")
    source = root / "trees/cohesive-mcp/work"
    baseline = sizes(source)["production"]
    variants = {"submitted": None, "manual": HERE.parent / "publication-context-375/diagnostic.patch",
                "helper": HERE / "helper.patch"}
    for label, change in variants.items():
        with tempfile.TemporaryDirectory(dir=root) as folder:
            work = Path(folder) / "work"
            shutil.copytree(source, work)
            apply(work, original)
            if change:
                apply(work, change)
            code = (work / "src/Fulfillment.Application/Quantities.cs").read_text()
            lines = sum(bool(line.strip()) for line in code.splitlines())
            counts = sizes(work)
            delta = counts["production"] - baseline
            result = grade(root, "cohesive-mcp", work)
            record(output / f"{label}.json", dict(grade=result, quantities=lines, delta=delta, **counts))
            print(label, lines, delta, result["kind"], result.get("assertion"), result.get("reads"), flush=True)


if __name__ == "__main__":
    compare(*map(Path, sys.argv[1:]))
