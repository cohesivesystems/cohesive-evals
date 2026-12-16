"""Qualify credit, preservation and evidence handling without executing candidate code."""

from copy import deepcopy
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from cohesive_evals.evidence import dump
from cohesive_evals.evolution import index_graph, read, report, score
from cohesive_evals.fulfillment_history import inventory


ROOT = Path(__file__).resolve().parents[1] / "benchmarks/order-fulfillment"
GRAPH = ROOT / "sequences/graph-v1.json"
EXAMPLE = ROOT / "scoring/example.json"


class EvolutionTests(unittest.TestCase):
    """Exercise an independently seeded trajectory and reject incomplete or impossible inputs."""

    def setUp(self):
        """Reload the original documents for each mutation."""
        self.graph = read(GRAPH)
        self.run = read(EXAMPLE)

    def test_documented_task_paths(self):
        """Compare every arrow in the published Mermaid tree with the manifest's parent links."""
        guide = (ROOT / "sequences/TASK-GRAPH.md").read_text()
        diagram = guide.split("```mermaid", 1)[1].split("```", 1)[0]
        edges = []
        for line in diagram.splitlines():
            if "-->" in line:
                nodes = [node.split("[", 1)[0].strip() for node in line.split("-->")]
                edges.extend(zip(nodes, nodes[1:]))
        expected = [(t["parent"], t["id"]) for t in self.graph["tasks"] if t["parent"]]
        self.assertCountEqual(edges, expected)

    def test_documented_obligations(self):
        """Keep each task's public index of IDs and direct prerequisites in sync with the scorer."""
        guide = (ROOT / "sequences/OBLIGATION-GRAPH.md").read_text()
        documented = {}
        for line in guide.splitlines():
            if not line.startswith("| ["):
                continue
            task_links, independent, dependencies = line.strip("|").split("|")
            checks = {key: [] for key in re.findall(r"`([^`]+)`", independent)}
            for entry in dependencies.split("<br>"):
                if "→" in entry:
                    needs, key = entry.split("→")
                    checks[key.strip(" `")] = re.findall(r"`([^`]+)`", needs)
            for task in re.findall(r"\[([^]]+)\]", task_links):
                documented[task] = checks
        self.assertEqual(documented, {t["id"]: t["checks"] for t in self.graph["tasks"]})

    def test_independent_cancellation_and_recovery(self):
        """Grant failure blocks consuming fresh permission, not cancellation on a restored order."""
        result = report(GRAPH, EXAMPLE)
        self.assertEqual(result, report(GRAPH, EXAMPLE))
        _, release, cancel, ranked = result["steps"]
        self.assertFalse(release["strict"])
        self.assertEqual(release["raw"]["release.consume"], "pass")
        self.assertEqual(release["changes"]["release.grant"], "originating")
        self.assertEqual(release["changes"]["release.revocation"], "masked")
        self.assertEqual(release["flat"]["passed"], 6)
        self.assertEqual(release["prerequisiteAware"]["passed"], 5)
        self.assertEqual(cancel["changes"]["release.grant"], "inherited")
        self.assertEqual(cancel["regressions"], ["inventory.conservation"])
        self.assertEqual(cancel["preserved"]["passed"], 5)
        self.assertEqual(cancel["flat"]["passed"], 9)
        self.assertEqual(cancel["prerequisiteAware"]["passed"], 7)
        self.assertEqual(cancel["new"]["passed"], 3)
        self.assertEqual(cancel["newCredited"]["passed"], 3)
        self.assertEqual(set(cancel["blockedBy"]), {"release.consume", "release.revocation"})
        self.assertEqual(cancel["progressPrecision"]["rate"], 3 / 4)
        self.assertTrue(ranked["strict"])
        self.assertEqual(ranked["changes"], {"release.grant": "healed", "inventory.conservation": "healed"})

    def test_transitive_page_credit(self):
        """Refreshing an ineligible top 50 cannot demonstrate correct live ranking."""
        self.run["steps"][-1]["outcomes"]["pick.eligibility"] = "fail"
        row = score(self.graph, self.run)[-1]
        self.assertEqual(row["new"]["passed"], 2)
        self.assertEqual(row["newCredited"]["passed"], 0)
        self.assertEqual(row["blockedBy"], {"pick.ordered-top50": ["pick.eligibility"],
                                            "pick.refresh": ["pick.ordered-top50"]})

    def test_independent_fixtures(self):
        """Unrelated faults must not suppress behavior observable on an inherited fixture."""
        paths = index_graph(self.graph)
        for task, check in (("payment", "payment.admission"), ("expiry", "expiry.review"),
                            ("dispatch-view", "view.quantity"), ("action-discovery", "actions.bounds"),
                            ("warehouse-broker", "broker.duplicate-effect"), ("optimization", "plan.feasible"),
                            ("search-cutover", "search.disconnected-read"), ("split", "split.local-stock")):
            with self.subTest(task=task):
                self.assertEqual(paths[task][check], [])

    def test_forks_are_not_siblings_in_sequence(self):
        """The two review alternatives share behavior, but their children inherit different stores."""
        paths = index_graph(self.graph)
        self.assertEqual(paths["reassignment"], paths["inherited-outbox"])
        self.assertNotIn("partner.admission", paths["analytics"])
        self.assertNotIn("cancel.balance", paths["dispatch-view"])
        self.assertIn("broker.envelope", paths["cosmos-source"])
        self.run["steps"][2]["task"] = "payment"
        with self.assertRaisesRegex(ValueError, "Unexpected task"):
            score(self.graph, self.run)

    def test_failures_cannot_supply_observations(self):
        """A failed build consumes an attempt; a broken environment supplies no score."""
        for status in ("build", "startup", "infrastructure", "setup", "protocol", "unsupported"):
            step = {"task": "partial-release", "status": status}
            run = {"steps": [self.run["steps"][0], step]}
            row = score(self.graph, run)[-1]
            self.assertIs(row["strict"], False if status in ("build", "startup") else None)
            self.assertNotIn("flat", row)
            step["outcomes"] = {}
            with self.assertRaises(ValueError):
                score(self.graph, run)

    def test_invalid_session_cannot_continue(self):
        """Retry an invalid attempt separately and never credit a failing baseline."""
        self.run["steps"][1] = {"task": "partial-release", "status": "setup"}
        with self.assertRaisesRegex(ValueError, "Invalid attempts"):
            score(self.graph, self.run)
        self.run["steps"][0]["outcomes"]["inventory.identity"] = "fail"
        with self.assertRaisesRegex(ValueError, "baseline"):
            score(self.graph, self.run)

    def test_no_phantom_healing_across_build_failure(self):
        """Unobserved failures cannot generate retention or improvement credit."""
        self.run["steps"][2] = {"task": "remainder", "status": "build"}
        ranked = score(self.graph, self.run)[-1]
        self.assertIsNone(ranked["preserved"]["rate"])
        self.assertEqual(ranked["changes"], {})
        self.assertEqual(ranked["progressPrecision"]["passed"], 3)

    def test_missing_extra_unjustified_and_unknown(self):
        """One omitted or invented outcome must never reduce the denominator."""
        for change in ({"unexpected": "pass"}, {"release.grant": "masked"},
                       {"release.consume": True}, {"release.grant": "pass"}):
            run = deepcopy(self.run)
            run["steps"][1]["outcomes"].update(change)
            with self.assertRaises(ValueError):
                score(self.graph, run)
        del self.run["steps"][1]["outcomes"]["release.consume"]
        with self.assertRaises(ValueError):
            score(self.graph, self.run)

    def test_graph_integrity(self):
        """Reject cycles, forward parents, duplicate names, inherited redefinitions and foreign prerequisites."""
        for change in ({"parent": "payment"}, {"id": "baseline"},
                       {"checks": {"new": ["new"]}}, {"checks": {"inventory.identity": []}},
                       {"checks": {"new": ["risk.features"]}}):
            graph = deepcopy(self.graph)
            graph["tasks"][1].update(change)
            with self.assertRaises(ValueError):
                index_graph(graph)

    def test_reject_mapping_drift_and_duplicate_keys(self):
        """A changed graph requires explicit rebinding even when the IDs still match."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "changed.json"
            dump(path, self.graph)
            path.write_bytes(path.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "digest"):
                report(path, EXAMPLE)
            path.write_text('{"version":1,"x":"fail","x":"pass"}')
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                read(path)

    def test_development_evidence_is_separate(self):
        """Reconcile 66 real event logs and the two corrected verdicts without importing repairs."""
        history = inventory(GRAPH)
        self.assertEqual(history["scope"], "development-only")
        rows = history["sessions"]
        self.assertEqual(len({(r["task"], r["arm"]) for r in rows}), 66)
        self.assertEqual(sum(r["emptyPatch"] for r in rows), 50)
        self.assertTrue(all(r["stop"] == "token-budget" for r in rows))
        self.assertEqual({(r["task"], r["arm"]) for r in rows if r["originalKind"] != r["kind"]},
                         {("partner-reservation", "conventional"), ("predictive", "cohesive")})
        for row in rows:
            self.assertNotIn("strict", row)
            self.assertNotIn("repaired", row["grade"])
            self.assertNotIn("reference", row["grade"])
