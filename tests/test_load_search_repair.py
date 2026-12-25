"""Verify paired incident diagnosis, repair grades and independently executed regression cases."""
from importlib import import_module
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha


AUTHORS = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view/twelve/authors"
REPAIR = AUTHORS / "repair"
MODULE = "relations.sequence.materialized-view.twelve"
SCORING = import_module(MODULE + ".authors.repair.scoring")
HOLDOUT = [*import_module(MODULE + ".qualify").CHECKS, "siblings", "move-delete", "fanout-retry"]
CHECKS = [*HOLDOUT, "owner-rollback", "owner-return"]


class RepairScoringTests(unittest.TestCase):
    """Separate factual accuracy, formatting and test discrimination."""

    def test_persistence(self):
        """Keep the original stale owner after the second move and score line location exactly."""
        data = dict(published=[["12", "2", ""], ["12", "2", "2"]], stale=[["A"], ["A", "B"]],
                    missing="before", line=7, refresh=["A", "B"], cause="Lost old owner", test=[])
        self.assertTrue(all(SCORING.diagnosis(data, 7).values()))
        wrong = SCORING.diagnosis(dict(data, stale=[["A"], ["B"]], missing="after"), 8)
        self.assertFalse(wrong["stale"])
        self.assertFalse(wrong["line"])
        self.assertFalse(wrong["missing"])
        extra = SCORING.diagnosis(dict(data, published=[["12", "", ""], *data["published"]]), 7)
        self.assertTrue(extra["published"])
        self.assertFalse(extra["exactPublished"])

    def test_case_vocabulary(self):
        """Accept typed moves only and distinguish copied examples and no-op steps."""
        valid = [["1", "B", "2", "1", ""]]
        SCORING.validate_steps(valid)
        self.assertTrue(SCORING.distinct_moves(valid))
        self.assertFalse(SCORING.distinct_moves(valid * 2))
        self.assertFalse(SCORING.distinct_moves([["2", "B", "1", "2", ""], ["2", "C", "1", "", "2"]]))
        for invalid in (None, [], valid * 5, ["1B21 "], [["2", "C", "2", "1"]],
                        [["1", "D", "2", "1", ""]], [["1", "B", "21", "1", ""]],
                        [["1", "B", None, "1", ""]], [["1", "B", "2", "1", '"']]):
            with self.assertRaises(ValueError):
                SCORING.validate_steps(invalid)

    def test_detection(self):
        """Do not credit a mutation detected by other checks, compilation or a runtime failure."""
        steps = [["1", "C", "2", "", "1"]]
        good = dict(kind="passed")
        detected = dict(kind="behavior", verdicts=dict(failed="collections", reason="regression step 1: 12||1"))
        grades = dict(clean=good, repair=good, broken=detected)
        self.assertTrue(SCORING.regression(steps, grades)["passed"])
        for changed in (dict(clean=detected), dict(repair=detected), dict(broken=good),
                        dict(broken=dict(kind="runtime")), dict(broken=dict(kind="build")),
                        dict(broken=dict(kind="behavior", verdicts=dict(failed="move", reason="affected roots")))):
            self.assertFalse(SCORING.regression(steps, {**grades, **changed})["passed"])


class RepairEvidenceTests(unittest.TestCase):
    """Check the published evidence against the actual paired files and hand-written expectations."""

    @classmethod
    def setUpClass(cls):
        """Load the two matched experiment reports without needing service credentials."""
        cls.report = read_json(REPAIR / "results.json")
        cls.prior = read_json(AUTHORS / "readers/results.json")

    def test_calibration(self):
        """Require 18 clean controls, the exact same stale states and full recovery baselines."""
        for child, check in (("TrackingEvent", "owner-rollback"), ("DispatchNote", "owner-return")):
            record = self.report["partial"][child]
            self.assertEqual(record["kind"], "behavior")
            self.assertEqual(record["verdicts"]["failed"], check)
            self.assertEqual(record["verdicts"]["passed"], CHECKS[:CHECKS.index(check)])
        self.assertEqual(len(self.report["cases"]), 18)
        for digest, case in self.report["cases"].items():
            for name, checks in (("clean", HOLDOUT), ("recovery", CHECKS)):
                self.assertEqual(case[name]["source"], digest)
                self.assertEqual(case[name]["kind"], "passed")
                self.assertEqual(case[name]["verdicts"], dict(passed=checks, failed=None))
            fault = case["broken"]
            self.assertEqual(fault["kind"], "behavior")
            self.assertEqual(fault["verdicts"], dict(passed=["page"], failed="collections",
                                                     reason="regression step 1: 12|2|/12|2|2"))
            self.assertEqual(fault["images"], case["clean"]["images"])

    def test_assignment(self):
        """Match every reader slot and independently reconstruct the one-line mutation."""
        from hashlib import sha256

        for key in ("seed", "controller", "limit", "revisions", "replay", "modules", "node", "cloc"):
            self.assertEqual(self.report[key], self.prior[key])
        for name, digest in self.report["inputs"].items():
            if name == "../../pilot/grade.py":
                archived = read_json(AUTHORS.parent / "history.json")["beforeEvolutionReadback"]
                self.assertEqual(archived["inputs"]["../pilot/grade.py"], digest)
            else:
                self.assertEqual(sha(AUTHORS / name), digest)
        self.assertEqual(len(self.report["runs"]), 36)
        pairs = {}
        for row, previous in zip(self.report["runs"], self.prior["runs"], strict=True):
            for key in ("arm", "trial", "provider", "model", "writer", "block", "slot", "original", "gradeImages"):
                self.assertEqual(row[key], previous[key])
            self.assertEqual(row["clean"], previous["initial"])
            source = AUTHORS / row["original"]
            self.assertEqual(sha(source), row["clean"])
            case = self.report["cases"][row["clean"]]
            edit = case["mutation"]
            lines = source.read_text().splitlines(keepends=True)
            self.assertEqual(lines[edit["line"] - 1], edit["old"] + "\n")
            lines[edit["line"] - 1] = edit["new"] + "\n"
            self.assertEqual(sha256("".join(lines).encode()).hexdigest(), row["initial"])
            self.assertEqual(row["initial"], case["broken"]["source"])
            identity = row["initial"], row["prompt"], row["inputs"], row["image"]
            self.assertEqual(pairs.setdefault(row["clean"], identity), identity)
            path = REPAIR / row["filename"]
            self.assertEqual(sha(path), row["source"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["stop"] == "token-budget", row["charged"] >= self.report["limit"])
            self.assertEqual(row["added"] - row["removed"], len(path.read_text().splitlines()) - len(lines))
            for text, counts in ((lines, row["before"]), (path.read_text().splitlines(), row["after"])):
                self.assertEqual(len(text), counts["physical"])
                self.assertEqual(sum(bool(line.strip()) for line in text), counts["code"] + counts["comment"])
        self.assertEqual(len(pairs), 18)

    def test_three_way_replay(self):
        """Tie all three regression executions to their sources and recompute each score."""
        for row in self.report["runs"]:
            case = self.report["cases"][row["clean"]]
            answer = row["answer"] or {}
            self.assertEqual(row["diagnosis"], SCORING.diagnosis(answer, case["mutation"]["line"]))
            record = row["regression"]
            steps = answer.get("test") if record["grades"] else None
            if steps:
                SCORING.validate_steps(steps)
                for name, key in (("clean", "clean"), ("broken", "initial"), ("repair", "source")):
                    self.assertEqual(record["grades"][name]["source"], row[key])
            self.assertEqual(record["scores"], SCORING.regression(steps, record["grades"]))
            for result in [row, *record["grades"].values()]:
                if result["kind"] in ("passed", "behavior"):
                    checks = CHECKS if result is row else HOLDOUT
                    failed = result["verdicts"]["failed"]
                    self.assertEqual(result["kind"], "behavior" if failed else "passed")
                    self.assertEqual(result["verdicts"]["passed"], checks[:checks.index(failed)] if failed else checks)
                else:
                    self.assertIn(result["kind"], ("typescript", "build", "runtime", "unsupported", "restore"))
                    self.assertIsNone(result.get("verdicts"))
