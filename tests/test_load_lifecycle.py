"""Check the proposed Load Lifecycle obligation graph with synthetic scorer inputs."""

from pathlib import Path
import re
import unittest

from cohesive_evals.evolution import index_graph, read, score


ROOT = Path(__file__).resolve().parents[1] / "benchmarks/load-lifecycle"
GRAPH = read(ROOT / "graph-v1.json")
PATHS = index_graph(GRAPH)


def example(**changes):
    """Apply selected final outcomes to a passing baseline and score both checkpoints."""
    steps = []
    for name, checks in PATHS.items():
        outcomes = dict.fromkeys(checks, "pass")
        if name == "partial-delivery":
            outcomes.update(changes)
        steps.append({"task": name, "status": "observed", "outcomes": outcomes})
    return score(GRAPH, {"steps": steps})[-1]


class LoadLifecycleTests(unittest.TestCase):
    """Keep direct failures, inherited regressions and unobservable checks distinct."""

    def test_obligations(self):
        """Every active ID has one description and a known reporting category."""
        guide = (ROOT / "obligations.md").read_text()
        ids = re.findall(r"^\| `([a-z.]+)` \|", guide, re.MULTILINE)
        self.assertCountEqual(ids, list(PATHS["partial-delivery"]))
        self.assertEqual(10, len(PATHS["baseline"]))
        added = PATHS["partial-delivery"].keys() - PATHS["baseline"].keys()
        self.assertEqual(3, sum(key.startswith("receipt.") for key in added))
        self.assertEqual(6, sum(key.startswith("interaction.") for key in added))
        self.assertTrue(example()["strict"])

    def test_early_release(self):
        """The new interaction can fail even if every original check still passes."""
        row = example(**{"interaction.capacity": "fail"})
        self.assertFalse(row["strict"])
        self.assertEqual(10, row["preserved"]["passed"])
        self.assertEqual(8, row["new"]["passed"])
        self.assertEqual([], row["regressions"])

    def test_missing_partial(self):
        """Unreachable interactions cannot earn credit or inflate observed failures."""
        changes = {key: "masked" for key in PATHS["partial-delivery"]
                   if key.startswith("interaction.")}
        changes["receipt.partial"] = "fail"
        row = example(**changes)
        self.assertEqual(6, len(row["blockedBy"]))
        self.assertEqual(2, row["newCredited"]["passed"])
        self.assertFalse(row["strict"])
        with self.assertRaises(ValueError):
            example(**{"interaction.capacity": "masked"})

    def test_old_booking_regression(self):
        """A new failure on an inherited window boundary counts as a regression."""
        row = example(**{"booking.exclusive": "fail"})
        self.assertEqual(["booking.exclusive"], row["regressions"])
        self.assertEqual(9, row["preserved"]["passed"])
        self.assertEqual(9, row["new"]["passed"])
