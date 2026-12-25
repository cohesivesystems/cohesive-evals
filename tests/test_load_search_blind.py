"""Validate blind scoring, balanced assignment, database controls and paired evidence offline."""
from collections import Counter
from importlib import import_module
from itertools import combinations
import json
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha

MODULE = "relations.sequence.materialized-view.twelve"
DESIGN = import_module(MODULE + ".authors.blind.design")
AUTHORS = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view/twelve/authors"
BLIND = AUTHORS / "blind"
ARMS = ("csharp", "parent", "candidate", "conventional", "effect", "alchemy")
LABELS = ("order", "arrival", "move", "rollback")
CHECKS = [*import_module(MODULE + ".qualify").CHECKS, "siblings", "move-delete", "fanout-retry",
          "owner-rollback", "owner-return"]


def snapshot(record):
    """Read the measured trace from a completed run or an early symptom mismatch."""
    verdict = record.get("verdicts") or {}
    if "observed" in verdict:
        return verdict["observed"]
    if verdict.get("failed") == "collections":
        try:
            return json.loads(verdict["reason"])
        except ValueError:
            return None
    return None


class BlindScoringTests(unittest.TestCase):
    """Exercise the distinctions that a single pass percentage would obscure."""

    def test_balanced_design(self):
        """Require all four families and a clean input in every arm, without a fixed clean slot."""
        cases = DESIGN.design(ARMS)
        self.assertEqual(set(cases), set(ARMS))
        for cells in cases.values():
            self.assertEqual(sorted(map(len, cells)), [0, 2, 2])
            self.assertCountEqual([key for pair in cells for key in pair], LABELS)
        pairs = [pair for cells in cases.values() for pair in cells if pair]
        self.assertCountEqual(pairs, list(combinations(LABELS, 2)) * 2)
        for trial in range(3):
            self.assertEqual(sum(not cells[trial] for cells in cases.values()), 2)

    def test_diagnosis(self):
        """Keep label accuracy distinct from false edits, localization and a missing null."""
        clean = dict(faults=[], lines={}, observed=DESIGN.GOOD)
        decision = DESIGN.diagnose(clean, {}, DESIGN.GOOD, True)
        self.assertTrue(decision["exact"])
        self.assertTrue(decision["unnecessaryEdit"])
        self.assertFalse(DESIGN.diagnose({}, {}, DESIGN.GOOD, False)["exact"])
        partial = dict(faults=["arrival", "move"], lines={"arrival": 3}, observed={})
        labels = dict(arrival=[3], rollback=[9, 10])
        measured = DESIGN.expected(labels)
        decision = DESIGN.diagnose(partial, labels, measured, True)
        self.assertEqual(decision["missed"], ["rollback"])
        self.assertEqual(decision["spurious"], ["move"])
        self.assertFalse(decision["predictions"]["arrival"])
        self.assertFalse(decision["localized"])
        for line, ok in ((9, True), (10, True), (8, False), ("9", False)):
            full = dict(faults=list(labels), lines=dict(arrival=3, rollback=line), observed=measured)
            self.assertEqual(DESIGN.diagnose(full, labels, measured, True)["localized"], ok)

    def test_regression_coverage(self):
        """A correct partial suite can miss a second defect or fail on an unrepaired submission."""
        good = DESIGN.GOOD
        supplied = DESIGN.expected(("arrival", "order"))
        singles = {k: DESIGN.expected([k]) for k in LABELS}
        for invalid in (None, {}, {"arrival": None}, {"other": []}):
            self.assertFalse(DESIGN.assertions(invalid, good, supplied, good, singles)["passed"])
        partial = DESIGN.assertions({"arrival": "Pier"}, good, supplied, good, singles)
        self.assertEqual(partial["detected"], ["arrival"])
        self.assertFalse(partial["passed"])
        self.assertFalse(DESIGN.assertions(good, good, supplied, None, singles)["passed"])
        self.assertFalse(DESIGN.assertions(good, good, supplied, supplied, singles)["passed"])
        self.assertTrue(DESIGN.assertions(good, good, supplied, good, singles)["passed"])


class BlindEvidenceTests(unittest.TestCase):
    """Check every trial against the frozen source and database-derived verdicts."""

    @classmethod
    def setUpClass(cls):
        """Load checked-in results without access to the providers or private logs."""
        cls.data = read_json(BLIND / "results.json")
        cls.prior = read_json(AUTHORS / "readers/results.json")

    def test_inputs(self):
        """Tie controller, runtime, qualified SDK pair, assignment and scoring to exact inputs."""
        self.assertEqual(self.data["seed"], 240)
        self.assertEqual(self.data["orderSeed"], self.prior["seed"])
        for key in ("controller", "cloc", "limit", "replay", "revisions", "node", "modules"):
            self.assertEqual(self.data[key], self.prior[key])
        for path, digest in self.data["inputs"].items():
            if path == "../../pilot/grade.py":
                archived = read_json(AUTHORS.parent / "history.json")["beforeEvolutionReadback"]
                self.assertEqual(archived["inputs"]["../pilot/grade.py"], digest)
            elif path == "blind/design.py":
                self.assertEqual(sha(BLIND / "inputs/design.py.txt"), digest)
            else:
                self.assertEqual(sha(AUTHORS / path), digest)
        self.assertEqual(len(self.data["cases"]), 18)
        self.assertEqual(len(self.data["runs"]), 36)

    def test_controls(self):
        """Independently check every observation, including the committed write on a split move."""
        for case in self.data["cases"].values():
            self.assertEqual(set(case["singles"]), set(LABELS))
            variants = [(case["clean"], ()), (case["input"], case["labels"])]
            variants.extend((case["singles"][key], [key]) for key in LABELS)
            for record, labels in variants:
                self.assertEqual(record["kind"], "behavior" if labels else "passed")
                self.assertEqual(record["verdicts"]["passed"], ["page"] if labels else CHECKS)
                self.assertEqual(snapshot(record), dict(
                    order=["A", "a", "b"] if "order" in labels else ["a", "b", "A"],
                    arrival=None if "arrival" in labels else "Pier",
                    move=[["1", "2"] if "move" in labels else ["1"], ["2"]],
                    rollback=[["2"], [], ["A"]] if "rollback" in labels else [["1", "2"], [], []]))
            self.assertEqual(case["clean"]["source"] == case["input"]["source"], not case["labels"])

    def test_array_reverse_limits(self):
        """Keep the original false failure, repaired classification and limit sensitivity visible."""
        controls = self.data["reverse"]
        bounded = controls["bounded"]
        oversized = controls["oversized"]
        row, = [r for r in self.data["runs"] if r["filename"] == "1/gpt-csharp.cs"]
        self.assertEqual(row["source"], bounded["source"])
        self.assertEqual(row["firstGrade"]["verdicts"]["reason"], "refresh bounds")
        self.assertEqual(row["firstGrade"]["verdicts"]["failed"], "chain")
        self.assertEqual(row["kind"], "passed")
        self.assertEqual(bounded["kind"], "passed")
        self.assertNotEqual(oversized["source"], bounded["source"])
        self.assertEqual(oversized["kind"], "behavior")
        self.assertEqual(oversized["verdicts"]["reason"], "refresh bounds")

    def test_paired_runs(self):
        """Recompute outcomes, LOC, diff sizes and costs for both readers of each incident."""
        pairs = {}
        design = DESIGN.design(ARMS)
        for row, previous in zip(self.data["runs"], self.prior["runs"], strict=True):
            for key in ("trial", "provider", "model", "writer", "arm", "original", "block", "slot", "gradeImages"):
                self.assertEqual(row[key], previous[key])
            case = self.data["cases"][row["clean"]]
            self.assertEqual(tuple(case["labels"]), design[row["arm"]][row["trial"] - 1])
            self.assertEqual(sha(AUTHORS / row["original"]), row["clean"])
            self.assertEqual(row["firstGrade"]["source"], row["source"])
            self.assertEqual(row["firstGrade"]["images"], row["gradeImages"])
            self.assertEqual(case["clean"]["source"], row["clean"])
            self.assertEqual(case["input"]["source"], row["initial"])
            identity = tuple(row[k] for k in ("prompt", "initial", "inputs", "image"))
            self.assertEqual(pairs.setdefault(row["clean"], identity), identity)
            before, after = BLIND / case["filename"], BLIND / row["filename"]
            for path, side, digest in ((before, "before", "initial"), (after, "after", "source")):
                self.assertEqual(sha(path), row[digest])
                lines = path.read_text().splitlines()
                self.assertEqual(len(lines), row[side]["physical"])
                self.assertEqual(sum(bool(line.strip()) for line in lines), row[side]["code"] + row[side]["comment"])
            self.assertEqual(row["added"] - row["removed"], row["after"]["physical"] - row["before"]["physical"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["stop"] == "token-budget", row["charged"] >= self.data["limit"])
            answer = row["answer"] if isinstance(row["answer"], dict) else {}
            sites = DESIGN.locations(before.read_text(), case["labels"])
            self.assertEqual(case["sites"], sites)
            trace = snapshot(case["input"])
            changed = before.read_bytes() != after.read_bytes()
            self.assertEqual(row["diagnosis"], DESIGN.diagnose(answer, sites, trace, changed))
            singles = {k: snapshot(v) for k, v in case["singles"].items()}
            self.assertEqual(row["regression"], DESIGN.assertions(
                answer.get("tests"), snapshot(case["clean"]), trace, snapshot(row), singles))
            if row["kind"] == "passed":
                self.assertEqual(row["verdicts"]["passed"], CHECKS)
                self.assertEqual(snapshot(row), snapshot(case["clean"]))
            elif row["kind"] == "behavior":
                self.assertEqual(row["verdicts"]["passed"], CHECKS[:CHECKS.index(row["verdicts"]["failed"])])
            else:
                self.assertIn(row["kind"], ("typescript", "build", "runtime", "unsupported", "restore"))
                self.assertIsNone(row["verdicts"])
        self.assertEqual(len(pairs), 18)


class NeonEvidenceTests(unittest.TestCase):
    """Verify the added reader against the original paired cases without API access."""

    def test_frozen_comparison(self):
        """Require the original order, unchanged files, valid measurements and reproducible scoring."""
        folder = AUTHORS / "neon"
        prior = read_json(BLIND / "results.json")
        report = read_json(folder / "results.json")
        self.assertEqual(report["prior"], sha(BLIND / "results.json"))
        self.assertEqual(report["model"], "gemini-4-neon")
        self.assertEqual(report["cloc"], prior["cloc"])
        for name, digest in report["controller"].items():
            source = BLIND / "inputs/gemini_author.py.txt" if name == "gemini_author.py" else AUTHORS / name
            self.assertEqual(sha(source), digest)
        rows = [r for r in prior["runs"] if r["provider"] == "gpt"]
        self.assertEqual(report["order"], [r["clean"] for r in rows])
        self.assertEqual(len({r["version"] for r in report["runs"]}), 1)
        for row, baseline in zip(report["runs"], rows, strict=True):
            self.assertEqual(row["provider"], "gemini")
            self.assertEqual(row["model"], report["model"])
            for key in ("arm", "trial", "writer", "prompt", "initial", "clean", "inputs", "image",
                        "gradeImages", "before"):
                self.assertEqual(row[key], baseline[key])
            case = prior["cases"][row["clean"]]
            source = folder / row["filename"]
            self.assertEqual(row["source"], sha(source))
            lines = source.read_text().splitlines()
            self.assertEqual(len(lines), row["after"]["physical"])
            self.assertEqual(sum(bool(line.strip()) for line in lines), row["after"]["nonblank"])
            self.assertEqual(row["added"] - row["removed"], len(lines) - row["before"]["physical"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertTrue(0 <= row["thinking"] <= row["output"])
            self.assertEqual(row["stop"] == "token-budget", row["charged"] >= prior["limit"])
            answer = row["answer"] if isinstance(row["answer"], dict) else {}
            supplied = snapshot(case["input"])
            changed = row["initial"] != row["source"]
            self.assertEqual(row["diagnosis"], DESIGN.diagnose(answer, case["sites"], supplied, changed))
            singles = {key: snapshot(value) for key, value in case["singles"].items()}
            self.assertEqual(row["regression"], DESIGN.assertions(
                answer.get("tests"), snapshot(case["clean"]), supplied, snapshot(row), singles))
            if row["kind"] == "passed":
                self.assertEqual(row["verdicts"]["passed"], CHECKS)
                self.assertEqual(snapshot(row), snapshot(case["clean"]))
            elif row["kind"] == "behavior":
                self.assertEqual(row["verdicts"]["passed"], CHECKS[:CHECKS.index(row["verdicts"]["failed"])])


class MatchedNeonTests(unittest.TestCase):
    """Validate the paired 200K evidence independently of live SDK and database access."""

    @classmethod
    def setUpClass(cls):
        """Load the matched archive and its original 60K source selection."""
        cls.root = AUTHORS / "matched"
        cls.data = read_json(cls.root / "results.json")
        cls.prior = read_json(AUTHORS / "neon/results.json")

    def test_pairs(self):
        """Require exactly the six original cases, one shared setup and balanced first slots."""
        data = self.data
        self.assertEqual(data["model"], "gemini-4-neon")
        self.assertEqual(data["limit"], 200000)
        self.assertEqual(data["prior"], sha(AUTHORS / "neon/results.json"))
        self.assertEqual(data["reporter"], sha(AUTHORS / "matched_report.py"))
        for name, digest in data["scripts"].items():
            self.assertEqual(sha(AUTHORS / name), digest)
        prior = [row["initial"] for row in self.prior["runs"] if row["arm"] in ("parent", "candidate")]
        self.assertCountEqual([case["initial"] for case in data["cases"]], prior)
        self.assertCountEqual([n for lane in data["lanes"] for n in lane], range(1, 7))
        self.assertEqual(len(data["runs"]), 12)
        self.assertEqual(len({(r["prompt"], r["common"], r["image"]) for r in data["runs"]}), 1)
        for defective in (True, False):
            first = [c["order"][0] for c in data["cases"] if bool(c["labels"]) == defective]
            self.assertCountEqual(first, ["v3", "v4"] * (2 if defective else 1))
        for case in data["cases"]:
            n = case["pair"]
            runs = [r for r in data["runs"] if r["pair"] == n]
            self.assertEqual([r["layout"] for r in runs], case["order"])
            self.assertCountEqual(case["order"], ["v3", "v4"])
            inputs = {r["layout"]: (self.root / r["supplied"]).read_text() for r in runs}
            marker = ".GroupDependenciesByRoot()"
            self.assertEqual(inputs["v4"].count(marker), 1)
            self.assertEqual(inputs["v4"].replace(marker, ""), inputs["v3"])
            self.assertEqual(runs[0]["before"], runs[1]["before"])

    def test_grades_and_counts(self):
        """Recompute structured answer scores against measured pair and single-fault snapshots."""
        data = self.data
        for run, dispatch in zip(data["runs"], data["dispatch"], strict=True):
            self.assertEqual(dispatch, {k: run[k] for k in dispatch})
            self.assertEqual(run["version"], data["model"])
            self.assertIn(run["stop"], ("completed", "token-budget", "wall-budget"))
            self.assertEqual(run["charged"], run["uncached"] + run["output"])
            last = run["lastRequest"]
            self.assertTrue(0 <= run["beforeLast"] < data["limit"])
            self.assertEqual(last["totalTokens"], last["inputTokens"] + last["outputTokens"])
            self.assertEqual(run["beforeLast"] + last["totalTokens"] - last["cachedInputTokens"], run["charged"])
            self.assertEqual(run["budget"]["charged"], run["charged"])
            self.assertEqual(run["budget"]["overrun"], max(0, run["charged"] - data["limit"]))
            self.assertEqual(run["stop"] == "token-budget", run["charged"] >= data["limit"])
            self.assertTrue(0 <= run["thinking"] <= run["output"])
            case = data["cases"][run["pair"] - 1]
            pair = data["controls"][f'{run["pair"]}/{run["layout"]}']
            self.assertEqual(pair["input"]["source"], run["initial"])
            self.assertEqual(pair["clean"]["kind"], "passed")
            self.assertEqual(snapshot(pair["clean"]), DESIGN.GOOD)
            self.assertEqual(snapshot(pair["input"]), DESIGN.expected(case["labels"]))
            for key in LABELS:
                self.assertEqual(snapshot(pair["singles"][key]), DESIGN.expected([key]))
            for file, digest, counts in (("supplied", "initial", "before"), ("filename", "source", "after")):
                path = self.root / run[file]
                self.assertEqual(sha(path), run[digest])
                lines = path.read_text().splitlines()
                self.assertEqual(len(lines), run[counts]["physical"])
                self.assertEqual(sum(bool(line.strip()) for line in lines), run[counts]["nonblank"])
            self.assertEqual(run["added"] - run["removed"], run["after"]["physical"] - run["before"]["physical"])
            answer = run["answer"] if isinstance(run["answer"], dict) else {}
            supplied = snapshot(pair["input"])
            changed = run["source"] != run["initial"]
            sites = DESIGN.locations((self.root / run["supplied"]).read_text(), case["labels"])
            self.assertEqual(sites, pair["sites"])
            self.assertEqual(run["diagnosis"], DESIGN.diagnose(answer, sites, supplied, changed))
            singles = {k: snapshot(v) for k, v in pair["singles"].items()}
            self.assertEqual(run["regression"], DESIGN.assertions(
                answer.get("tests"), snapshot(pair["clean"]), supplied, snapshot(run), singles))
            if run["kind"] == "passed":
                self.assertEqual(run["verdicts"]["passed"], CHECKS)
                self.assertEqual(snapshot(run), DESIGN.GOOD)
            elif run["kind"] == "behavior":
                self.assertEqual(run["verdicts"]["passed"], CHECKS[:CHECKS.index(run["verdicts"]["failed"])])
