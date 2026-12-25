"""Check reader task scoring and the frozen six-arm campaign without running providers."""
from collections import Counter
from importlib import import_module
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha


CASE = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view/twelve"
AUTHORS = CASE / "authors"
READERS = AUTHORS / "readers"
MODULE = "relations.sequence.materialized-view.twelve"
SCORING = import_module(MODULE + ".authors.readers.scoring")
CHECKS = [*import_module(MODULE + ".qualify").CHECKS, "siblings", "move-delete", "fanout-retry"]


class ReaderScoringTests(unittest.TestCase):
    """Prove that fresh-reader answers can fail independently of line numbers and code edits."""

    def test_predictions(self):
        """Catch a tie reversal, a stale owner and an absent facility represented by its key."""
        correct = dict(visits=[["a", "Dock"], ["b", None], ["c", "Dock"]], arrival=["A"],
                       rename=["A", "B"], typeChange=["A", "C"], move=["B", "C"])
        self.assertTrue(all(SCORING.score("parent", "", correct)["predictions"].values()))
        for key, bad in (("visits", [["b", None], ["a", "Dock"], ["c", "Dock"]]),
                         ("visits", [["a", "Dock"], ["b", "q"], ["c", "Dock"]]),
                         ("rename", ["A", "A", "B"]), ("arrival", []),
                         ("typeChange", ["A", "B", "C"]), ("move", ["B"])):
            scores = SCORING.score("parent", "", {**correct, key: bad})
            self.assertEqual([item for item, ok in scores["predictions"].items() if not ok], [key])

    def test_dependency_citations(self):
        """Reject references to declarations, adjacent lines, wrong keys and invalid offsets."""
        source = "type Stop = { facility_id: string };\nselect e.type_id\nwhere s.facility_id=$1"
        answer = dict(typePath=["Load.EquipmentId", "Equipment.TypeId"], facilityPath=["Stop.FacilityId"],
                      reverse="sql", typeLine=2, facilityLine=3)
        scores = SCORING.score("effect", source, answer)
        self.assertTrue(all(scores["dependencies"].values()))
        self.assertTrue(all(scores["citations"].values()))
        for offset in (True, None, "3", 0, -1, 1, 2, 4):
            result = SCORING.score("effect", source, dict(answer, facilityLine=offset))
            self.assertFalse(result["citations"]["facilityLine"])
        sdk = SCORING.score("candidate", "e => e.TypeId", dict(answer, typeLine=1, typePath=["Load.TypeId"]))
        self.assertFalse(sdk["dependencies"]["reverse"])
        self.assertFalse(sdk["dependencies"]["typePath"])
        self.assertTrue(sdk["citations"]["typeLine"])


class ReaderCampaignTests(unittest.TestCase):
    """Bind each independent grade, answer and usage record to its original source."""

    @classmethod
    def setUpClass(cls):
        """Load only the published reports needed to verify the paired design."""
        cls.report = read_json(READERS / "results.json")
        cls.prior = read_json(AUTHORS / "repeated/results.json")

    def test_controls(self):
        """Require all references and deliberate failures with the expected ordered check prefix."""
        for path, digest in self.report["inputs"].items():
            history = read_json(CASE / "history.json")
            archived = history["readerLaunch"]
            expected = archived["sha256"] if path == "authors/reader.py" else sha(CASE / path)
            self.assertEqual(history["beforeEvolutionReadback"]["inputs"].get(path, expected), digest)
        for key in ("node", "modules", "replay", "revisions", "controller", "limit"):
            self.assertEqual(self.report[key], self.prior[key])
        for arm in ("parent", "candidate"):
            self.assertEqual(self.report["libraries"][arm]["Cohesive.Relations.dll"],
                             self.prior["replay"]["relations"][arm]["after"])
        records = self.report["calibration"]
        self.assertEqual(len(records), 13)
        for key, row in records.items():
            if key.endswith("-correct"):
                self.assertEqual(row["kind"], "passed")
                self.assertEqual(row["verdicts"], dict(passed=CHECKS, failed=None))
            else:
                self.assertEqual(row["kind"], "behavior")
                self.assertEqual(row["verdicts"]["passed"], ["page"])
                self.assertEqual(row["verdicts"]["failed"], "collections")

    def test_pairing(self):
        """Verify all 36 cells and balanced source authors with no cross-model starting differences."""
        rows = self.report["runs"]
        inputs = {r["source"]: r for r in self.prior["runs"]}
        models = {"gpt": "gpt-6.2-sol", "claude": "claude-sonnet-5-5"}
        arms = ("csharp", "parent", "candidate", "conventional", "effect", "alchemy")
        self.assertCountEqual([(r["arm"], r["provider"], r["trial"]) for r in rows],
                              [(a, p, t) for a in arms for p in models for t in (1, 2, 3)])
        self.assertEqual(Counter(r["writer"] for r in rows), {"gpt": 18, "claude": 18})
        self.assertEqual([(r["block"], r["slot"]) for r in rows],
                         [(b, s) for b in range(1, 7) for s in range(1, 7)])
        paired = {}
        for row in rows:
            old = inputs[row["initial"]]
            self.assertEqual(row["model"], models[row["provider"]])
            self.assertEqual(row["original"], "repeated/" + old["filename"])
            self.assertEqual((row["trial"], row["writer"], row["arm"]),
                             (old["trial"], old["provider"], old["arm"]))
            self.assertEqual(old["holdout"]["kind"], "passed")
            witness = self.report["originals"][row["initial"]]
            self.assertEqual(witness["source"], row["initial"])
            self.assertEqual(witness["images"], row["gradeImages"])
            self.assertEqual(witness["verdicts"], dict(passed=CHECKS[:11] + ["prediction"], failed=None))
            key = row["trial"], row["arm"]
            identity = tuple(row[k] for k in ("initial", "inputs", "prompt", "image", "block"))
            self.assertEqual(paired.setdefault(key, identity), identity)
        self.assertEqual(len({r["initial"] for r in rows}), 18)

    def test_frozen_records(self):
        """Recompute per-answer scores and check physical edit sizes, charge and grade provenance."""
        for row in self.report["runs"]:
            original = AUTHORS / row["original"]
            submission = READERS / row["filename"]
            self.assertEqual(sha(original), row["initial"])
            self.assertEqual(sha(submission), row["source"])
            for path, counts in ((original, row["before"]), (submission, row["after"])):
                lines = path.read_text().splitlines()
                self.assertEqual(len(lines), counts["physical"])
                self.assertEqual(counts["nonblank"], sum(bool(line.strip()) for line in lines))
                self.assertEqual(counts["code"] + counts["comment"], counts["nonblank"])
            self.assertEqual(row["added"] - row["removed"], row["after"]["physical"] - row["before"]["physical"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertGreater(row["charged"], 0)
            self.assertEqual(row["stop"] == "token-budget", row["charged"] >= self.report["limit"])
            reading = row["reading"]
            if reading["status"] == "submitted":
                self.assertEqual(reading["scores"], SCORING.score(row["arm"], original.read_text(), reading["answer"]))
            else:
                self.assertIn(reading["status"], ("missing", "malformed"))
            if row["kind"] in ("passed", "behavior"):
                failed = row["verdicts"]["failed"]
                self.assertEqual(row["kind"], "behavior" if failed else "passed")
                self.assertEqual(row["verdicts"]["passed"], CHECKS[:CHECKS.index(failed)] if failed else CHECKS)
            else:
                self.assertIn(row["kind"], ("typescript", "build", "restore", "unsupported", "runtime"))
                self.assertIsNone(row["verdicts"])
