"""Reuse stage 23 publication and qualify a downstream incremental fleet consumer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import mutations
import pools
from pools import editions, labels, qualify17, repair_study

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
IDS = (*pools.IDS, *(f"EV-24-{i}" for i in range(1, 6)))
FAULTS = [
    ("sum-units", "Conventional", "EV-24-1", "x.Value.Units.Count", "x.Value.Assignments"),
    ("fold-loads", "Cohesive", "EV-24-2", "loads = new(StringComparer.Ordinal);",
     "loads = new(StringComparer.OrdinalIgnoreCase);"),
    ("remove-early", "Conventional", "EV-24-3", "if (next == 0)", "if (delta < 0)"),
    ("rebuild-keys", "Cohesive", "EV-24-5", "Snapshot() => groups",
     "Snapshot() => groups.Take(loads.Values.ToArray().Length + groups.Count)"),
]


def starter(matched, slot):
    """Require the original stage 23 repeat final with all checks passed and a clean reopen."""
    name = f"{slot['arm']}-{slot['trial']}-1"
    path = BASE / "results" / (name + "-final.cs")
    row, = [r for r in read_json(BASE / "results/results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if (sha(path) != grade["source"] or grade["kind"] != "passed"
            or grade["passed"] != len(pools.IDS) or not grade["reopened"]):
        raise ValueError(name)
    return path


def reference(source, arm):
    """Both stacks consume the same committed document contract."""
    return source + (HERE / "Fleet.cs.txt").read_text()


@contextmanager
def checks():
    """Append fleet assertions to the same temporary driver after the inherited checks."""
    with pools.checks():
        path = labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Checks.cs.txt").read_text())
        previous = qualify17.visibility.fixture

        def fixture(work):
            """Keep timing and allocation in the successful driver's sole JSON result."""
            previous(work)
            program = work / "Program.cs"
            program.write_text(pools.replace(program.read_text(), "new { passed, failed = (string?)null }",
                "new { passed, failed = (string?)null, bytes24, ticks24 = elapsed24.Ticks }"))

        with (patch.object(qualify17.visibility, "fixture", fixture), patch.object(qualify17, "IDS", IDS), patch.object(repair_study, "IDS", IDS),
              patch.object(editions, "starter", starter), patch.object(editions, "adapt", reference)):
            yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls", "faults"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "faults":
            (args.output / "faults").mkdir()
            with patch.object(mutations, "evaluate", qualify17.evaluate), ThreadPoolExecutor(max_workers=2) as pool:
                rows = list(pool.map(lambda fault: mutations.check(args, fault), FAULTS))
            dump(args.output / "faults.json", rows)
        else:
            editions.qualify(args, args.action == "references")
