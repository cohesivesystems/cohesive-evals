"""Collect the repeat with the original stage 23 graders, keeping old archives immutable."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json
import guide_evidence
import pool_results
import read_pools

HERE = Path(__file__).resolve().parent


def predictions(root):
    """Use the byte-identical original read-only manifest and write only the repeat answers."""
    with TemporaryDirectory() as folder, patch.object(read_pools, "HERE", Path(folder)):
        shutil.copyfile(HERE.parent / "reading.json", Path(folder) / "reading.json")
        read_pools.collect(root)
        shutil.copyfile(Path(folder) / "reviews.json", HERE / "reviews.json")


def summary():
    """Reconcile all pairs and record source markers for manual inspection of getter usage."""
    with patch.object(pool_results, "HERE", HERE):
        result = pool_results.summarize()
    markers = []
    for row in read_json(HERE / "results/results.json")["runs"]:
        entry = dict(name=row["name"])
        for phase in ("draft", "final"):
            source = (HERE / "results" / (row["name"] + "-" + phase + ".cs")).read_text()
            entry[phase] = dict(shapeIgnore="ShapeIgnore" in source, getter="EquipmentPools" in source)
        markers.append(entry)
    return dict(result, markers=markers)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    predictions(root)
    if (HERE / "results/results.json").exists():
        with patch.object(guide_evidence, "HERE", HERE):
            guide_evidence.extract(root / "run")
        dump(HERE / "summary.json", summary())
