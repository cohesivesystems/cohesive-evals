"""Offline checks for the unprompted approval discovery screen."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cohesive_evals.evidence import read_json, sha
from measure import diagnosis, examples_visible, signals
from study import CASES, EXAMPLES, HERE, PANEL, SCENARIOS, annotate, assignment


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

    def test_inline_exposure(self):
        """Seeing the documented command in source does not imply invoking it or viewing help."""
        for name, (_, comment) in EXAMPLES.items():
            output = f"{name}:17:{comment}"
            self.assertEqual(examples_visible(output), [name])
            indicators = signals(f"cat {name}", output)
            self.assertFalse(indicators["cli"])
            self.assertFalse(indicators["help"])
        self.assertFalse(examples_visible("cohesive explain partner"))

    def test_reverse_comments(self):
        """Require one exact anchor and retain the original bytes for each declaration."""
        with TemporaryDirectory() as folder:
            project = Path(folder)
            sources = {name: f"// header\n{anchor} ...\n".encode()
                       for name, (anchor, _) in EXAMPLES.items()}
            for name, content in sources.items():
                (project / name).write_bytes(content)
            annotate(project)
            with self.assertRaises(ValueError):
                annotate(project)
            annotate(project, remove=True)
            for name, content in sources.items():
                self.assertEqual((project / name).read_bytes(), content)
            first = next(iter(sources))
            (project / first).write_bytes(sources[first] * 2)
            with self.assertRaises(ValueError):
                annotate(project)

    def test_inline_pins(self):
        """Keep the reader, task, model, slots and limits fixed across regenerated snapshots."""
        original = read_json(HERE / "pins.json")
        inline = read_json(HERE / "inline/pins.json")
        cases = inline.pop("cases")
        baseline = original.pop("cases")
        self.assertEqual(original, inline)
        self.assertEqual(set(cases), set(baseline))
        for key, case in cases.items():
            for field in ("original", "tree", "snapshot"):
                self.assertNotEqual(case[field], baseline[key][field])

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
        for directory in (HERE, HERE / "inline"):
            with self.subTest(directory=directory):
                self.check_grades(read_json(directory / "results.json"))

    def check_grades(self, data):
        """Validate recorded grades without requiring a specific author outcome."""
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

    def test_independent_traces(self):
        """The comparison uses new sessions and replays every original slot for the sensitivity check."""
        original = read_json(HERE / "results.json")
        inline = read_json(HERE / "inline/results.json")
        runs = original["runs"] + inline["runs"]
        self.assertEqual(len({row["trace"] for row in runs}), len(runs))
        self.assertEqual(inline["controls"], original["controls"])
        if "baselineGrowthWithOpening" in inline:
            self.assertEqual(set(inline["baselineGrowthWithOpening"]), {r["name"] for r in original["runs"]})
        for row in inline["runs"]:
            self.assertGreaterEqual(row["growthWithOpening"], row["output"])
            for indicator in row["indicators"]:
                self.assertLessEqual(indicator["command"], row["commands"])
                self.assertLessEqual(set(indicator.get("examples", [])), set(EXAMPLES))
