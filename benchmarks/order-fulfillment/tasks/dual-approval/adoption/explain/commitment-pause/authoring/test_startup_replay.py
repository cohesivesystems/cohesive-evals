"""Protect the startup assertions and #388 replay provenance without starting containers."""
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from cohesive_evals.evidence import read_json, sha
import startup_replay as replay


class StartupReplayTests(TestCase):
    """Keep unavailable reads, unsafe admissions and fixture failures distinguishable."""

    def test_independent_reads_and_blocked_admission(self):
        """Reject both a plausible empty page and a write that incorrectly went through."""
        client = Mock()
        active = (200, {"state": "Active"})
        page = [{"orderId": "abc", "priority": 2}]
        client.request.side_effect = [active, (200, []), (503, None)]
        with self.assertRaisesRegex(replay.WrongObservation, "page.A"):
            replay.independent_reads(client, {"A": page})
        client.request.side_effect = [active, (200, page), (204, None)]
        with self.assertRaisesRegex(replay.WrongObservation, "unready.pause"):
            replay.independent_reads(client, {"A": page})

    def test_probe_classification(self):
        """Never convert a fixture outage into a named application failure."""
        with patch.object(replay, "probe", side_effect=RuntimeError("fixture missing")):
            self.assertEqual("setup", replay.check_restart(None, None)["kind"])
        fault = replay.WrongObservation("recovered.resume", 204, 503)
        with patch.object(replay, "probe", side_effect=fault):
            self.assertEqual(fault.result, replay.check_restart(None, None))

    @skipUnless((replay.DATA / "results.json").exists(), "replay pending")
    def test_replay_provenance(self):
        """Check which source, patch and fixture outcomes belong to each unscored copy."""
        results = read_json(replay.DATA / "results.json")
        own = read_json(replay.DATA / "participant-tests.json")
        self.assertEqual(set(replay.SLOTS), set(results))
        for slot, row in results.items():
            self.assertEqual(replay.frozen(slot), row["original"])
            self.assertEqual(sha(replay.DATA / f"{slot}.patch"), row["patch"])
            self.assertEqual(row["tree"], own[slot]["tree"])
            self.assertNotEqual(row["tree"], row["original"])
            self.assertFalse(row["notRun"])
            self.assertEqual(set(replay.panel(None)), set(row["checks"]))
            self.assertIn("kind", row["secondWarehouse"])
            self.assertIn("kind", row["startup"])
