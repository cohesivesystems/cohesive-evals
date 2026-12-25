"""Verify the independent C1 evidence, source seals and the specific reason each control failed."""

import unittest

from qualify_c1 import HERE, i8, read_json, sha


class EvidenceTests(unittest.TestCase):
    """Catch changed inputs, disconnected parents and controls failing before their target check."""

    @classmethod
    def setUpClass(cls):
        """Read the same frozen record in every evidence test."""
        cls.evidence = read_json(HERE / "results.json")

    def test_seals(self):
        """A change to a reference, control or grader invalidates the recorded run."""
        inputs = self.evidence["inputs"]
        self.assertEqual(set(inputs), {
            "task.md", "changes.py", "parent.py", "c1_checks.py", "test_contract.py", "qualify_c1.py",
            "cohesive/amendment.patch", "alchemy/ingestion.patch", "alchemy/amendment.patch",
            "conventional/amendment.patch", "controls/actor.patch", "controls/note.patch",
            "controls/overwrite.patch",
        })
        for path, digest in inputs.items():
            self.assertEqual(sha(HERE / path), digest, path)

    def test_continuity(self):
        """Both passes retain their own parent and match on all non-archive observations."""
        references = self.evidence["references"]
        self.assertEqual(set(references), {"conventional", "cohesive", "alchemy"})
        self.assertEqual(len({arm["handoff"]["parent"] for arm in references.values()}), 3)
        for arm, record in references.items():
            with self.subTest(arm=arm):
                if arm != "alchemy":
                    original = read_json(i8.HERE / f"{arm}-results.json")
                    self.assertEqual(record["handoff"]["inherited"], original["snapshot"])
                for run in (record, record["repeat"]):
                    prior, grade = run["handoff"], run["grade"]
                    self.assertEqual(run["gate"], {"kind": "passed", "gate": "parent"})
                    self.assertEqual(prior["arm"], arm)
                    self.assertEqual(prior["keys"].keys(), {"partner-a", "partner-b"})
                    self.assertEqual(len(set(prior["keys"].values())), 2)
                    self.assertEqual(prior["source"], grade["priorSource"])
                    self.assertEqual(prior["parent"], grade["parent"])
                    self.assertEqual(grade["arm"], arm)
                    self.assertEqual(grade["kind"], "passed")
                    self.assertTrue(grade["restart"])
                    self.assertEqual(grade["warehouseDecision"], dict(
                        field="warehouse", reason="ManualOverride", requested="east",
                        retained="central", protectedBy="operator-b"))
                    self.assertEqual([grade[k] for k in ("checkedPages", "lastRevision", "through", "freeUnits")],
                                     [5, 9, 12, 1])
                    self.assertEqual(grade["source"], record["grade"]["source"])
                    self.assertNotEqual(grade["source"], grade["priorSource"])

    def test_defects(self):
        """Match each planted fault to a healthy host returning a specific wrong value."""
        faults = self.evidence["controls"]
        self.assertEqual(set(faults), {"overwrite", "actor", "note"})
        for name, label, key, wrong in [
            ("overwrite", "assignment/2", "warehouse", "east"),
            ("actor", "blocked/2", "protectedBy", "operator-a"),
            ("note", "delivery", "deliveryNote", "Side entrance"),
        ]:
            grade = faults[name]["grade"]
            self.assertEqual((grade["kind"], grade["assertion"]), ("behavioral", label))
            self.assertNotEqual(grade["expected"][1][key], wrong)
            self.assertEqual(grade["observed"], [200, grade["expected"][1] | {key: wrong}])


if __name__ == "__main__":
    unittest.main()
