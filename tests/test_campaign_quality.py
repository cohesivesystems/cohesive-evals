"""Pin denominators and missingness using the existing Load Lifecycle obligation graph."""

from pathlib import Path
import tempfile
import unittest

from cohesive_evals.campaign.chain import fingerprint, summary
from cohesive_evals.campaign.quality import adherence, changes, escapes, outcomes, review, spending
from cohesive_evals.evidence import sha
from cohesive_evals.evolution import index_graph, read

GRAPH = Path(__file__).resolve().parents[1] / "benchmarks/load-lifecycle/graph-v1.json"
TASK = "partial-delivery"
CHECKS = index_graph(read(GRAPH))
INTERACTIONS = {key for key in CHECKS[TASK] if key.startswith("interaction.")}


def fixture(name, status="observed", **verdicts):
    """Start from a fully passing baseline and keep causal failures explicit."""
    parent = fingerprint("parent")
    baseline = dict(task="baseline", status="observed", output=parent,
                    outcomes=dict.fromkeys(CHECKS["baseline"], "pass"))
    step = dict(task=TASK, status=status, input=parent)
    if status == "observed":
        step["outcomes"] = dict.fromkeys(CHECKS[TASK], "pass") | verdicts
        step["output"] = fingerprint(name)
    run = dict(version=1, run=name, track="loads", condition="control",
               graphSha256=sha(GRAPH), steps=[baseline, step])
    return summary(GRAPH, run)


class ScorecardTests(unittest.TestCase):
    """Prevent ambiguity from becoming a good result or an app failure."""

    def test_observable_and_censored_denominators(self):
        """One overlapping defect counts once. Failed builds and masks bound uncertainty."""
        runs = [fixture("clean"), fixture("regressed", **{"booking.exclusive": "fail",
                                                        "interaction.release": "fail"}),
                fixture("masked", **{"receipt.partial": "fail", "interaction.retry": "masked"}),
                fixture("compiler", "build"), fixture("environment", "setup")]
        r = outcomes(read(GRAPH), runs, TASK, INTERACTIONS)
        self.assertEqual((r["attempted"], r["valid"], r["observed"]), (5, 4, 3))
        self.assertEqual(r["strict"]["rate"], 0.25)
        self.assertEqual(r["confirmedAmongObserved"]["rate"], 1/3)
        self.assertEqual((r["lower"]["rate"], r["upper"]["rate"]), (0.25, 0.75))
        self.assertEqual((r["regressionFinals"], r["interactionFinals"], r["featureFinals"]), (1, 1, 1))
        self.assertEqual(r["missingInteractionChecks"], 2)
        self.assertIsNone(r["details"]["masked"]["primary"])

    def test_draft_repair_introduced_and_persisted(self):
        """Never infer prevention from missing or masked observations."""
        draft = fixture("draft", **{"receipt.partial": "fail", "interaction.retry": "masked",
                                    "receipt.bounds": "fail"})["steps"][1]
        final = fixture("final", **{"receipt.bounds": "fail", "search.current": "fail"})["steps"][1]
        result = escapes(draft, final)
        self.assertEqual(result, dict(introduced=["search.current"], persisted=["receipt.bounds"],
                                      repaired=["receipt.partial"], indeterminate=["interaction.retry"]))
        self.assertIsNone(escapes(fixture("stopped", "startup")["steps"][1], final))
        self.assertIsNone(escapes(None, final))

    def test_sealed_comprehension_and_detection(self):
        """Evaluate omissions, false alarms and predicted impacts independently of code size."""
        expected = dict(comprehension={"a": 1, "b": 2}, impact=["history", "booking"], diagnoses=[])
        result = review(expected, dict(comprehension={"a": 1}, impact=["history"], diagnoses=["retry"]))
        self.assertEqual(result["comprehension"]["rate"], 0.5)
        self.assertEqual(result["impact"]["missed"], ["booking"])
        self.assertEqual(result["diagnoses"]["falsePositives"], ["retry"])
        self.assertIsNone(result["diagnoses"]["recall"]["rate"])

    def test_adherence(self):
        """Omissions and rejections both cost credit. A broken checker has its own denominator."""
        evidence = {key: dict(status=key, evidence="example log")
                    for key in ("satisfied", "omitted", "rejected", "checker-error", "unobserved")}
        self.assertEqual(adherence(list(evidence), evidence)["adherence"]["rate"], 1/3)
        with self.assertRaisesRegex(ValueError, "verdict"):
            adherence(["additional", *evidence], evidence)

    def test_failed_attempts_and_missing_costs(self):
        """Keep failure costs. Do not impute missing observations or invent a zero-pass ratio."""
        receipt = dict(usage=dict(totalTokens=100, cachedInputTokens=30), policy="fixed-opening",
                       charged=45, toolCalls=3, elapsedMs=200)
        trials = [dict(trial="a", condition="cell", strict=True, effort=receipt),
                  dict(trial="b", condition="cell", strict=False, effort=dict(receipt, costMicrosUSD=20)),
                  dict(trial="c", condition="cell", strict=None, effort=receipt)]
        report = spending(trials)
        self.assertEqual(report["strict"]["total"], 2)
        self.assertEqual(report["unscored"], 1)
        self.assertEqual(report["costs"]["uncachedPlusOutput"]["perSuccess"], 210)
        self.assertEqual(report["costs"]["charged"]["perSuccess"], 135)
        self.assertIsNone(report["costs"]["costMicrosUSD"]["total"])
        self.assertIsNone(spending(trials[1:])["costs"]["charged"]["perSuccess"])
        with self.assertRaisesRegex(ValueError, "Separate"):
            spending([trials[0], dict(trials[1], condition="another")])

    def test_production_tests_generated_and_dependency_edits(self):
        """A regenerated artifact and a test deletion cannot dominate production scope."""
        with tempfile.TemporaryDirectory() as temporary:
            before, after = [Path(temporary) / p for p in ("old", "new")]
            before.mkdir()
            after.mkdir()
            (before / "app").write_text("one\n\ntwo\n")
            (before / "spec").write_text("check\n")
            (after / "app").write_text("new\n\ntwo\nthree\n")
            (after / "generated").write_text("generated\n" * 100)
            (after / "lock").write_text("2\n")
            classes = dict(app="production", generated="generated", spec="tests", lock="dependencies")
            result = changes(before, after, classes)
            self.assertEqual(result["production"], dict(files=["app"], added=2, removed=1, regions=2))
            self.assertEqual(result["tests"]["removed"], 1)
            self.assertEqual(result["generated"]["added"], 100)
            self.assertEqual(result["dependencies"]["added"], 1)
            with self.assertRaisesRegex(ValueError, "classifications"):
                changes(before, after, {})
