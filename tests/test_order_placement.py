"""Exercise archived order placement results and reject damaged samples offline."""

import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals import order_placement
from cohesive_evals.order_details.load import read_trials

PROBE = (
    Path(__file__).resolve().parents[1]
    / "cross-layer/order-fulfillment/probes/order-placement"
)
NATIVE = PROBE / "native"


class PlacementTests(unittest.TestCase):
    """Check the archived experiment and the assumptions used in paired summaries."""

    def test_native_placement(self):
        """Require full pairs and evidence that the hot SKU actually saw contention."""
        report = order_placement.replay(NATIVE, PROBE / "matrix")
        self.assertEqual(report["placements"], 27_648)
        cases = report["cases"]
        self.assertEqual(set(cases), {"single", "parallel", "contended"})
        for case in cases.values():
            for metric in ("p50Us", "p99Us", "bytes"):
                self.assertEqual(case[metric]["pairs"], 36)
                self.assertEqual(len(case[metric]["trials"]), 3)
        for arm in ("csharp", "sdk"):
            self.assertEqual(cases["single"]["retries"][arm], 0)
            self.assertEqual(cases["parallel"]["retries"][arm], 0)
            self.assertGreater(cases["contended"]["retries"][arm], 0)

    def test_order_and_checks(self):
        """Reject a reordered pair and a trial missing the rollback check."""
        data = read_trials(NATIVE, ("first",))["first"]
        rows = data["samples"]
        rows[0], rows[1] = rows[1], rows[0]
        with self.assertRaisesRegex(ValueError, "order or contention"):
            list(order_placement.batches(data, 0))
        rows[0], rows[1] = rows[1], rows[0]
        data["checks"].remove("rollback")
        with self.assertRaisesRegex(ValueError, "incomplete checks"):
            list(order_placement.batches(data, 0))

    def test_impossible_observations(self):
        """Fail on impossible durations, retries and allocation counters."""
        for field, value in (
            ("allocated", 0),
            ("elapsed", 1),
            ("retries", [1] * 128),
            ("ticks", [0] * 128),
            ("ticks", [1] * 127),
        ):
            with self.subTest(field=field):
                data = read_trials(NATIVE, ("first",))["first"]
                data["samples"][0][field] = value
                with self.assertRaisesRegex(ValueError, "Invalid placement"):
                    list(order_placement.batches(data, 0))

    def test_tail_attribution(self):
        """Use the retry count on the p99 order even if a faster order retried more."""
        data = read_trials(NATIVE, ("first",))["first"]
        row = data["samples"][4]
        row["ticks"] = list(range(128, 0, -1))
        row["retries"] = [1, 3, 7] + [0] * 125
        _, _, metrics = list(order_placement.batches(data, 0))[4]
        self.assertEqual(metrics["p99Us"], 0.127)
        self.assertEqual(metrics["p99Retries"], 3)

    def test_stale_archive(self):
        """Distinguish an edited summary from a changed raw trial."""
        with TemporaryDirectory() as root:
            folder = shutil.copytree(NATIVE, Path(root) / "results")
            (folder / "summary.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Stale placement"):
                order_placement.replay(folder, PROBE / "matrix")
            (folder / "first.json.gz").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "Changed native"):
                order_placement.replay(folder, PROBE / "matrix")

    def test_single_pass_allocation(self):
        """Check both baselines, the saved candidate and allocation-site provenance."""
        reports = order_placement.replay_study(PROBE)
        for report in reports.values():
            self.assertEqual(report["placements"], 27_648)
            self.assertEqual(
                report["cases"]["parallel"]["retries"], {"sdk": 0, "csharp": 0}
            )
        candidate = reports["resumed"]["cases"]["parallel"]["bytes"]
        for baseline in ("native", "repeat"):
            control = reports[baseline]["cases"]["parallel"]["bytes"]
            self.assertLess(max(candidate["trials"]), min(control["trials"]) / 2)

    def test_mismatched_profile(self):
        """Reject mixed SDK versions and a sample that cannot cover measured traffic."""
        source = NATIVE / "profile"
        with self.assertRaisesRegex(ValueError, "Changed placement profile"):
            order_placement.profile_summary(source, PROBE, "f" * 40)
        with TemporaryDirectory() as root:
            folder = shutil.copytree(source, Path(root) / "profile")
            record = read_trials(folder, ("sdk",))["sdk"]
            record["sites"] = record["sites"][:1]
            order_placement.save_profile(folder, "sdk", record)
            with self.assertRaisesRegex(ValueError, "do not cover"):
                order_placement.profile_summary(folder, PROBE, record["sdk"])
