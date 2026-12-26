"""Exercise the registered warehouse handoff, failure stops and survivor counts."""

import copy
from pathlib import Path
import tempfile
import unittest

from cohesive_evals.campaign.chain import (
    INVALID, PARTS, PATHS, advance, by_depth, checkpoint, fingerprint, summary,
)
from cohesive_evals.evolution import index_graph, read, score


ROOT = Path(__file__).resolve().parents[1] / "benchmarks/order-fulfillment"
GRAPH = ROOT / "sequences/graph-v1.json"


def exercise():
    """Expand the published synthetic regression and recovery through cutover."""
    run = read(ROOT / "scoring/example.json")
    run["track"] = "warehouse"
    checks = index_graph(read(GRAPH))
    for task in PATHS["warehouse"][len(run["steps"]):]:
        run["steps"].append(dict(task=task, status="observed", outcomes=dict.fromkeys(checks[task], "pass")))
    parent = None
    for step in run["steps"]:
        step["input"] = parent
        parent = step["output"] = fingerprint(step["task"])
    return run


def bundle(root, name):
    """Write every checkpoint part under a new synthetic root, including an empty queue."""
    target = root / name
    for part in PARTS:
        (target / part).mkdir(parents=True)
        (target / part / "export").write_text("[]" if part == "pending" else f"{name}/{part}")
    return target


def stop(status):
    """Replace the first evolution attempt with an unobservable stage and retain no child."""
    run = exercise()
    run["run"] = status
    base, step = run["steps"][:2]
    run["steps"] = [base, dict(task=step["task"], status=status, input=base["output"])]
    return run


class CampaignChainTests(unittest.TestCase):
    """Keep campaign progression stricter than retrospective scoring."""

    def test_qualified_prefix_and_live_handoff(self):
        """Allow a capped failing submission to continue with its code and pending work."""
        run = exercise()
        steps = run.pop("steps")
        with tempfile.TemporaryDirectory() as tmp:
            base = bundle(Path(tmp), "baseline")
            steps[0]["output"] = checkpoint(base)
            run["steps"] = [steps[0]]
            for depth, step in enumerate(steps[1:], 1):
                def execute(task, inherited):
                    """Fake only the executor, preserving the published obligation results."""
                    self.assertEqual(base, inherited)
                    self.assertEqual(step["task"], task)
                    return dict(task=task, status="observed", outcomes=step["outcomes"],
                                capped=(depth == 1)), bundle(Path(tmp), task)

                run = advance(GRAPH, run, base, execute)
                base = Path(tmp) / step["task"]
            report = summary(GRAPH, run)
            self.assertIsNone(report["next"])
            self.assertTrue(report["steps"][1]["capped"])
            self.assertEqual(report["steps"][2]["changes"]["release.grant"], "inherited")
            self.assertEqual(report["steps"][3]["changes"]["release.grant"], "healed")
            self.assertEqual([s["flat"]["total"] for s in report["steps"]], [4, 8, 11, 14, 17, 20])
            self.assertTrue(report["steps"][-1]["strict"])
            self.assertFalse(report["steps"][-1]["unbroken"])
            with self.assertRaisesRegex(ValueError, "No eligible"):
                advance(GRAPH, run, base, self.fail)

    def test_all_stops_terminate_before_execution(self):
        """Build and startup affect strict success. Invalid trials remain unscored."""
        for status in {"build", "startup"} | INVALID:
            with self.subTest(status=status):
                run = stop(status)
                record = summary(GRAPH, run)
                self.assertIsNone(record["next"])
                self.assertEqual(record["blocked"], list(PATHS["warehouse"][2:]))
                self.assertIs(record["steps"][1]["strict"], None if status in INVALID else False)
                self.assertNotIn("flat", record["steps"][1])
                with self.assertRaisesRegex(ValueError, "No eligible"):
                    advance(GRAPH, run, Path("missing"), self.fail)
                run["steps"].append(exercise()["steps"][2])
                with self.assertRaisesRegex(ValueError, "Stopped"):
                    summary(GRAPH, run)
                if status in {"build", "startup"}:
                    self.assertEqual(len(score(read(GRAPH), run)), 3)

    def test_separate_interruption_attrition_from_failure(self):
        """Blocks, pending starters, survival and healing keep their original denominators."""
        clean = exercise()
        clean["run"] = "all"
        for step in clean["steps"]:
            step["outcomes"] = dict.fromkeys(step["outcomes"], "pass")
        pending = dict(clean, run="pending", steps=clean["steps"][:1])
        results = by_depth(GRAPH, [clean, pending, exercise(), stop("build"), stop("protocol")])
        baseline, release, remainder, ranking, _, last = results
        self.assertEqual(baseline["unbroken"], 5)
        self.assertEqual(release["strict"], dict(passed=1, total=3, rate=1/3))
        self.assertEqual(release["unscored"], 1)
        self.assertEqual(release["changes"], {"originating": 1, "masked": 1})
        self.assertEqual(remainder["regressions"], 1)
        self.assertEqual(ranking["changes"]["healed"], 2)
        self.assertEqual(last["recovered"], 1)
        self.assertEqual((last["unbroken"], last["broken"], last["unknown"]), (1, 2, 2))
        self.assertEqual((last["starters"], last["reached"], last["blocked"], last["pending"]), (5, 2, 2, 1))

    def test_mismatched_restore_is_rejected_before_dispatch(self):
        """Verify every handoff part, including queue and migration state, before revealing work."""
        with tempfile.TemporaryDirectory() as tmp:
            root = bundle(Path(tmp), "seed")
            run = exercise()
            run["steps"] = run["steps"][:1]
            run["steps"][0]["output"] = checkpoint(root)
            for part in PARTS:
                target = root / part / "export"
                original = target.read_bytes()
                target.write_bytes(original + b"x")
                with self.assertRaisesRegex(ValueError, "Restore bytes"):
                    advance(GRAPH, run, root, self.fail)
                target.write_bytes(original)
            (root / "locks/export").unlink()
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                checkpoint(root)
            (root / "locks/export").symlink_to(root / "pending/export")
            with self.assertRaisesRegex(ValueError, "link"):
                checkpoint(root)

    def test_rejects_bad_lineage_and_mixed_cohorts(self):
        """Fail closed on swapped parents, hidden depth, bad baseline or pooled treatments."""
        run = exercise()
        for index, patch in (
            (0, {"outcomes": dict.fromkeys(run["steps"][0]["outcomes"], "fail")}),
            (1, {"output": "broken"}),
            (2, {"input": fingerprint("replacement")}),
            (3, {"task": "historical"}),
        ):
            invalid = copy.deepcopy(run)
            invalid["steps"][index].update(patch)
            with self.assertRaises(ValueError):
                summary(GRAPH, invalid)
        with self.assertRaisesRegex(ValueError, "outside"):
            summary(GRAPH, dict(run, steps=run["steps"] + [dict(task="reassignment")]))
        with self.assertRaisesRegex(ValueError, "Graph changed"):
            summary(GRAPH, dict(run, graphSha256="0" * 64))
        with self.assertRaisesRegex(ValueError, "unique"):
            by_depth(GRAPH, [run, run])
        with self.assertRaisesRegex(ValueError, "separate"):
            by_depth(GRAPH, [run, dict(run, run="other", condition="mixed")])
