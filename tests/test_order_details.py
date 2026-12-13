"""Exercise the Order Details recipes and statistics without a live database."""

import runpy
import shutil
import tempfile
import unittest
from pathlib import Path

from cohesive_evals.evidence import dump
from cohesive_evals.order_details.experiments import (
    COLLATIONS,
    REGISTRY,
    ROUNDS,
    inherited,
    service_patches,
)
from cohesive_evals.order_details.fixture import expanded_counts, guard_limits
from cohesive_evals.order_details.prepared import comparison
from cohesive_evals.order_details.sampling import schedule
from cohesive_evals.paired import batch_medians, compare
from cohesive_evals.runtime import run

PROBE = (
    Path(__file__).resolve().parents[1]
    / "cross-layer/order-fulfillment/probes/order-details-http"
)


class OrderDetailsTests(unittest.TestCase):
    """Verify the independent fixture, patch composition and evidence contract."""

    def test_paired_statistics(self):
        """Distinguish a median of within-round ratios from a ratio of medians."""
        self.assertEqual(
            compare([2, 6, 3], [1, 3, 9]), {"pairedRatio": 2, "faster": 1, "pairs": 3}
        )
        with self.assertRaises(ValueError):
            compare([1], [1, 2])
        samples = [{"label": "reader", "key": "wide", "ns": [1000, 3000]}]
        self.assertEqual(
            batch_medians(samples, "reader", "wide", batches=1, count=2), [2]
        )
        with self.assertRaises(ValueError):
            batch_medians(samples, "reader", "wide", batches=2, count=2)

    def test_fixture_sizes(self):
        """Scale both owner counts and guard budgets with a different small fixture."""
        counts = {"small": 2, "empty": 0, "other": 4}
        self.assertEqual(
            expanded_counts(counts, background=3), {"parents": 5, "reservations": 12}
        )
        self.assertEqual(
            guard_limits(counts),
            {
                "transaction": {"rows": 2, "bytes": 86},
                "rejectedLimits": {"rows": 1, "bytes": 85},
            },
        )

    def test_published_pair(self):
        """Require the preceding SDK commit and semantic labels for a new comparison."""
        spec = REGISTRY["partition"]
        self.assertEqual(spec.baseline, REGISTRY["order"].revision)
        self.assertEqual(REGISTRY["order"].baseline, REGISTRY["hot"].baseline)
        self.assertTrue(spec.plans)
        self.assertFalse(REGISTRY["order"].plans)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            sdk = {
                "experiment": "partition",
                "labels": COLLATIONS,
                "revision": spec.revision,
                "baseline": spec.baseline,
                "changes": {},
            }
            dump(out / "sdk.json", sdk)
            self.assertEqual(comparison(out).labels, COLLATIONS)
            for field, value in (
                ("revision", spec.baseline),
                ("changes", {"extra": "edit"}),
            ):
                dump(out / "sdk.json", {**sdk, field: value})
                with self.assertRaises(ValueError):
                    comparison(out)

    def test_recipe_settings(self):
        """The same label set can have different schedules and schema diagnostics."""
        keyed = REGISTRY["keyed"]
        self.assertEqual(
            len(list(schedule(keyed.labels, ("small",)))), ROUNDS * len(keyed.labels)
        )
        self.assertEqual(
            len(list(schedule(keyed.labels, ("small",), keyed.rounds))), 50
        )
        self.assertTrue(REGISTRY["flatten"].flatten)
        self.assertFalse(REGISTRY["provider"].flatten)
        self.assertEqual(inherited("order", "lookup"), "hot/LookupProbe.cs.in")
        self.assertTrue(REGISTRY["archive-partition"].plans)
        self.assertFalse(REGISTRY["archive-order"].plans)
        self.assertFalse(REGISTRY["archive-order"].selectable)

    def test_service_recipes(self):
        """Apply every registered service and rendered guard to fresh frozen sources."""
        render_guard = runpy.run_path(str(PROBE / "prepare.py"))["render_guard"]
        for name, spec in REGISTRY.items():
            if spec.reader_identity:
                continue
            for path in spec.files:
                self.assertTrue((PROBE / path).exists(), path)
            candidate = spec.labels[-1]
            for label in ("conventional", candidate, *dict(spec.builds)):
                with (
                    self.subTest(experiment=name, service=label),
                    tempfile.TemporaryDirectory() as temp,
                ):
                    work = Path(temp)
                    kind = "conventional" if label == "conventional" else "cohesive"
                    shutil.copytree(
                        PROBE.parents[1] / "conditions" / kind / "src", work / "src"
                    )
                    for patch in service_patches(name, label):
                        run("git", "apply", PROBE / patch, cwd=work)
                    if label == candidate and inherited(name, "query"):
                        shutil.copy2(PROBE / "generated/guard.patch", work)
                        render_guard(work, name)
                        guard = (work / "ReadGuard.cs").read_text()
                        self.assertNotIn("$", guard)
                        self.assertIn(
                            "persistence." + inherited(name, "query") + "(", guard
                        )
                        self.assertEqual(
                            "#define CHECK_CHUNKS" in guard,
                            bool(inherited(name, "chunks")),
                        )
                        self.assertEqual(
                            "#define JSON_READER" in guard,
                            bool(inherited(name, "guard")),
                        )
                        run("git", "apply", "guard.patch", cwd=work)
