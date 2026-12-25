"""Check source independence, historical answers, control classification and sealed reference evidence."""

import unittest

from qualify_history import HERE, SDK, controls, oracle, parent, read_json, sha
from prepare_history import PREVIOUS, comparable_cases


class HistoryTests(unittest.TestCase):
    """Pin the counterexamples and admission criteria without using any application code."""

    def test_equal_values_are_distinct(self):
        """The field changes authority while its display value stays unchanged."""
        tie, withdrawn = [row["date"] for row in oracle.LEDGER[1:3]]
        self.assertEqual(tie["winner"]["value"], withdrawn["winner"]["value"])
        self.assertEqual(tie["winner"]["source"], "planning")
        self.assertEqual(tie["alternatives"], [withdrawn["winner"]])
        self.assertEqual(withdrawn["winner"]["source"], "partner")
        self.assertEqual(withdrawn["alternatives"], [])

    def test_field_versions(self):
        """A reconfirmation gains provenance while an omitted date keeps its own revision."""
        self.assertIsNone(oracle.OTHER["note"]["winner"]["revision"])
        self.assertIsNone(oracle.LEDGER[0]["note"]["winner"]["revision"])
        self.assertEqual(oracle.LEDGER[3]["note"]["winner"]["revision"], 10)
        self.assertEqual(oracle.LEDGER[5]["date"]["winner"]["revision"], 903)
        self.assertEqual(oracle.LEDGER[5]["note"]["alternatives"][0]["revision"], 904)
        self.assertEqual(oracle.LEDGER[8]["date"]["winner"]["actor"], "operator-b")
        self.assertEqual(oracle.LEDGER[8]["date"]["alternatives"][-1]["revision"], 11)

    def test_controls_are_behavioral(self):
        """Infrastructure or a different behavior cannot count as a detection."""
        for kind in ("setup", "build", "unsupported", "passed", "behavioral"):
            with self.assertRaises(RuntimeError):
                parent.validate("latest", dict(kind=kind, assertion="missing"), "history/opening")

    def test_replay_identity(self):
        """Fresh parent runs have fresh promises. A mismatched identity or changed value still fails."""
        cases = read_json(PREVIOUS / "conventional-results.json")["cases"]
        expected = comparable_cases(cases)
        for name in ("manual", "note"):
            for side in ("expected", "observed"):
                cases[name][side][2] = "new-run"
        self.assertEqual(comparable_cases(cases), expected)
        cases["manual"]["observed"][1]["requestedShipDate"] = "wrong"
        self.assertNotEqual(comparable_cases(cases), expected)
        cases["note"]["observed"][2] = "different"
        with self.assertRaises(ValueError):
            comparable_cases(cases)

    def test_evidence(self):
        """The exact same schedules and control obligations must pass on both inherited branches."""
        labels = {"unrestricted": "access/ACTIVITY_Bot", "disclose": "opening", "invent": "other/unknown",
                  "latest": "history/opening", "same-value": "confirm", "stamp-both": "independent-revisions"}
        for arm, store in (("conventional", "conventional"), ("cohesive", "postgres")):
            with self.subTest(arm=arm):
                pin = read_json(PREVIOUS / f"{arm}-results.json")
                result = read_json(HERE / f"{arm}-results.json")
                self.assertEqual((result["kind"], result["arm"]), ("passed", arm))
                self.assertEqual(result["sdk"], SDK if arm == "cohesive" else None)
                self.assertEqual(result["application"]["Explanation.cs"], sha(HERE / arm / "Explanation.cs"))
                for path, digest in result["inputs"].items():
                    self.assertEqual(sha(HERE / path), digest, path)
                self.assertEqual(result["cases"]["reference"], dict(kind="passed", revisions=10, otherRevisions=2,
                                                                     rollback=True, lostReply=True, renamed=True, pages=[0, 1, 2]))
                self.assertEqual({k: v[-1] for k, v in controls(store).items()}, labels)
                for key, label in labels.items():
                    parent.validate(key, result["cases"][key], label)
                self.assertEqual(result["retained"]["earlier"], pin["retained"])
                for case in ("planning-first", "partner-first", "offline"):
                    self.assertEqual(result["retained"]["precedence"][case], pin["cases"][case])
