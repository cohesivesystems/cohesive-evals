"""Check offline publication handoff and reject false positives without database containers."""
from contextlib import contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pending_restore as probe


class PendingRestoreTests(unittest.TestCase):
    """Model a stopped writer and two distinct physical restores of the same logical source."""

    def setUp(self):
        """Prepare disposable inputs and isolate only the external transports."""
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pending = Path(temp.name) / "pending.dump"
        self.restores = []
        self.patch("carried_database", self.database)
        self.search = self.patch("warehouse_search", return_value=nullcontext())
        self.serve = self.patch("serve", return_value=nullcontext())
        self.patch("sql")
        self.patch("app", return_value=(200, {"state": "Active"}))
        self.patch("check_page")
        self.converge = self.patch("converge", return_value=0.1)
        self.states = self.patch("source_state", side_effect=[
            dict(units="2", dirtyB="0"), dict(units="1", dirtyB="1"),
            dict(units="1", dirtyB="1"), dict(units="1", dirtyB="0"),
        ])
        self.original = {"location": "B", "items": probe.expected("B", moved=True)}
        self.replacement = {"location": "B", "items": []}
        self.index = self.patch("request", side_effect=[
            (200, {"_version": 3, "_source": self.original}),
            (200, {"_version": 4, "_source": self.replacement}),
        ])

    def patch(self, name, *args, **kwargs):
        """Replace a probe dependency for one test, including failures during setup."""
        return self.enterContext(patch.object(probe, name, *args, **kwargs))

    @contextmanager
    def database(self, host, path, digest, output=None):
        """Write a new archive only when the source has been taken offline."""
        self.restores.append((path, digest))
        yield "db"
        if output:
            output.write_bytes(b"updated stock and queued publication")

    def exercise(self):
        """Call the probe with fixed independent source and target identities."""
        return probe.exercise("host", "runtime", "pg", "pg-hash", "es", "es-hash", self.pending)

    def test_restores_pending_source_and_stale_target(self):
        """Make a stale-target witness mandatory before accepting the new page."""
        report = self.exercise()
        self.assertEqual(self.restores, [("pg", "pg-hash"), (self.pending, probe.sha(self.pending))])
        self.search.assert_called_once_with("host", archive="es", digest="es-hash")
        self.converge.assert_called_once_with("host", "B", [], self.original["items"])
        self.assertEqual((report["oldVersion"], report["recoveredVersion"]), (3, 4))

    def test_rejects_lost_work(self):
        """A surviving stock change cannot conceal a missing captured location."""
        self.states.side_effect = [
            dict(units="2", dirtyB="0"), dict(units="1", dirtyB="1"), dict(units="1", dirtyB="0")
        ]
        with self.assertRaisesRegex(probe.WrongObservation, "pending-source-restore"):
            self.exercise()
        self.serve.assert_not_called()

    def test_rejects_already_updated_index(self):
        """Restoring an index that already has the answer cannot demonstrate recovery."""
        self.index.side_effect = [(200, {"_version": 4, "_source": self.replacement})]
        with self.assertRaisesRegex(probe.WrongObservation, "stored-B"):
            self.exercise()
        self.serve.assert_not_called()

    def test_setup_failure_is_not_behavioral(self):
        """Preserve previous evidence and propagate setup errors as such."""
        self.pending.write_bytes(b"prior run")
        with self.assertRaises(FileExistsError):
            self.exercise()
        self.assertEqual(self.pending.read_bytes(), b"prior run")
        self.assertFalse(self.restores)

    def test_recovers_without_a_dirty_table(self):
        """Support references that reconcile the index by scanning the source."""
        self.states.side_effect = [dict(units=units) for units in ("2", "1", "1", "1")]
        self.assertEqual(self.exercise()["after"], {"units": "1"})

    def test_rejects_unacknowledged_work(self):
        """An indexed replacement cannot conceal a retained pending marker."""
        self.states.side_effect = [dict(units="2", dirtyB="0")] + [dict(units="1", dirtyB="1")] * 3
        with self.assertRaisesRegex(probe.WrongObservation, "drained-marker"):
            self.exercise()
