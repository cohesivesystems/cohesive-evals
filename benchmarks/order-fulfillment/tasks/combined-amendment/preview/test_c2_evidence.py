"""Validate the C1 continuity, forecast, independent commit and planted fault evidence for C2."""

import unittest

from preview_checks import CASES, HERE, expected, i8
from qualify_c2 import read_json, sha


class EvidenceTests(unittest.TestCase):
    """Require the exact inputs, live observations and separate commit results for each arm."""

    @classmethod
    def setUpClass(cls):
        """Load the locally recorded evidence and the earlier application seals."""
        cls.record = read_json(HERE / "results.json")
        cls.parents = read_json(HERE.parent / "results.json")["references"]

    def test_seals(self):
        """Reject changed contracts, graders or reference patches."""
        files = {"task.md", "preview_checks.py", "qualify_c2.py", "next_carton.py", "test_preview.py",
                 "../results.json", "conventional.patch", "alchemy.patch", "cohesive.patch"}
        files.update("controls/" + name + ".patch" for name in ("actor", "write", "retained", "transition"))
        self.assertEqual(self.record["inputs"], {name: sha(HERE / name) for name in files})

    def test_continuity(self):
        """Tie each preview to its own C1 order and check the inherited five-page upgrade again."""
        references = self.record["references"]
        self.assertEqual(set(references), {"conventional", "cohesive", "alchemy"})
        for arm, grade in references.items():
            with self.subTest(arm=arm):
                parent = self.parents[arm]["repeat"]
                self.assertEqual((grade["arm"], grade["kind"]), (arm, "passed"))
                self.assertEqual(grade["priorSource"], parent["grade"]["source"])
                self.assertNotEqual(grade["source"], grade["priorSource"])
                self.assertEqual(grade["runs"]["9"]["input"], parent["grade"]["database"])
                self.assertNotEqual(grade["runs"]["10"]["input"], grade["runs"]["9"]["input"])
                for key, value in grade["inherited"].items():
                    self.assertEqual(value, parent["grade"][key])
                self.assertEqual(grade["inherited"]["checkedPages"], 5)
                self.assertTrue(grade["inherited"]["restart"])
                self.assertEqual(grade["inherited"]["kind"], "passed")

    def test_forecasts(self):
        """Compare complete previews with scheduled facts and independently executed assignments."""
        for arm, grade in self.record["references"].items():
            key = self.parents[arm]["repeat"]["handoff"]["keys"][i8.POST]
            self.assertEqual(set(grade["runs"]), {"9", "10"})
            for current, run in grade["runs"].items():
                with self.subTest(arm=arm, current=current):
                    wanted = {case.label: expected(key, case) for case in CASES if str(case.current) == current}
                    self.assertEqual(run["forecasts"], wanted)
                    self.assertEqual(run["committed"], {label: body["after"] for label, body in wanted.items()})
                    self.assertEqual(run["starts"], 2)
                    self.assertEqual(run["addedCalls"], [0, 0])
                    self.assertIn("public." + {"cohesive": "cohesive_intake", "alchemy": "alchemy_domain_objects",
                                               "conventional": "partner_orders"}[arm], run["checked"])

    def test_controls(self):
        """Count only specific behavioral failures and distinguish the extra declaration probe."""
        prefix = "r9-review7-operator-a/"
        controls = self.record["controls"]
        self.assertEqual(set(controls), {"actor", "retained", "write", "transition"})
        for name, label, observed in [
            ("actor", prefix + "decision", expected("unused", CASES[0])["decision"] | {"protectedBy": "operator-a"}),
            ("retained", prefix + "before", {"warehouse": "central", "protectedBy": "operator-b"}),
            ("write", "preview/writes", ["public.partner_orders"]),
            ("transition", prefix + "after", {"warehouse": "east", "protectedBy": "east"}),
        ]:
            result = controls[name]["grade"]
            self.assertEqual((result["kind"], result["assertion"]), ("behavioral", label))
            self.assertEqual(result["observed"], observed)
            self.assertNotEqual(result["expected"], observed)


if __name__ == "__main__":
    unittest.main()
