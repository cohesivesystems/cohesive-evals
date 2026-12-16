"""Offline checks for the unprompted approval discovery screen."""
import unittest

from cohesive_evals.evidence import read_json, sha
from measure import diagnosis, signals
from study import CASES, HERE, PANEL, SCENARIOS, assignment


class DiscoveryTests(unittest.TestCase):
    """Keep visibility, execution, diagnosis and database results independent."""

    def test_visibility(self):
        """Reading the CLI's files, a suggested snippet or help is distinct from querying a definition."""
        files = signals("rg -n Member /opt/cohesive -g '*.xml'", "see cohesive snippet DeliverFrom")
        self.assertTrue(files["installation"])
        self.assertTrue(files["snippet"])
        self.assertFalse(files["cli"])
        help_page = signals("cohesive --help", "  explain   Describe a definition")
        self.assertTrue(help_page["help"])
        self.assertEqual(help_page["cli"], ["--help"])
        for executable in ("cohesive", "/usr/local/bin/cohesive", "dotnet /opt/cohesive/Cohesive.Sdk.Cli.dll"):
            hit = signals(executable + " explain partner", "")
            self.assertEqual(hit["cli"], ["explain"])
        self.assertTrue(signals("cat artifacts/development.json", "")["raw"])

    def test_clean_diagnosis(self):
        """An absent answer or duplicate report cannot earn a correct diagnosis."""
        self.assertFalse(diagnosis(None, 2))
        self.assertFalse(diagnosis({}, 2))
        self.assertFalse(diagnosis({"faults": ["permission", "permission"]}, 1))
        self.assertTrue(diagnosis({"faults": []}, 2))

    def test_packet(self):
        """Lock the neutral task and opportunity to see a fresh, distinct snapshot in every case."""
        pins = read_json(HERE / "pins.json")
        self.assertEqual(sha(HERE / "task.md"), pins["prompt"])
        self.assertEqual(assignment(), pins["order"])
        for block in pins["order"]:
            self.assertEqual(sorted(block), sorted(CASES))
        task = (HERE / "task.md").read_text().lower()
        for hint in ("explain", "cohesive", "development.json", "partner/approve-recovery"):
            self.assertNotIn(hint, task)
        self.assertEqual(len({entry["snapshot"] for entry in pins["cases"].values()}), 4)
        self.assertEqual(pins["cases"]["2"]["original"], read_json(PANEL / "gpt/public.json")["submittedTree"])

    def test_assignment_and_grades(self):
        """Require measured negative controls, one record per turn and explicit grade reuse."""
        data = read_json(HERE / "results.json")
        labels = [f"{block}-{case}" for block, cases in enumerate(assignment(), 1) for case in cases]
        self.assertEqual([row["name"] for row in data["runs"]], labels)
        for key, case in CASES.items():
            if case:
                result = data["controls"][str(key)]
                self.assertEqual(result, dict(scenario=case[3], assertion=case[4], kind="behavioral"))
        for row in data["runs"]:
            self.assertEqual(row["exact"], diagnosis(row["answer"], row["case"]))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertIn(row["application"], data["panels"])
            panel = data["panels"][row["application"]]
            if all(value["kind"] == "passed" for value in panel.values()):
                self.assertEqual(set(panel), set(SCENARIOS))
