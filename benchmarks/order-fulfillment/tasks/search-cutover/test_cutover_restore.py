"""Check that an exact cold restore and the subsequent product behavior have distinct verdicts."""

from contextlib import contextmanager
from copy import deepcopy
import unittest
from unittest.mock import patch

import cutover_restore as probe


class CutoverRestoreTests(unittest.TestCase):
    """Drive two sets of reads across one launch without touching a real database."""

    def setUp(self):
        """Use complete independent pages at the post-move checkpoint and a distinct live copy."""
        self.captured = {
            site: dict(version=version, source=dict(location=site, items=probe.expected(site, moved=True)))
            for site, version in [("A", 3), ("B", 4), ("H", 2)]
        }
        self.restored = deepcopy(self.captured)
        self.current = deepcopy(self.captured)
        self.running = False
        self.launches = 0
        self.reads = []
        self.status = (200, {"state": "Active"})
        self.patch("serve", self.serve)
        self.patch("request", self.document)
        self.patch("app", self.read)
        # Keep the real check_page assertion, which resolves app in the oracle's module.
        import verify
        original = patch.object(verify, "app", self.read)
        original.start()
        self.addCleanup(original.stop)

    def patch(self, name, value):
        """Replace a single transport and restore it after the test."""
        replacement = patch.object(probe, name, value)
        replacement.start()
        self.addCleanup(replacement.stop)

    @contextmanager
    def serve(self, host, *, runtime):
        """Make the point at which the application can write the index explicit."""
        self.assertEqual((host, runtime), ("host", "node"))
        self.launches += 1
        self.running = True
        try:
            yield
        finally:
            self.running = False

    def document(self, host, path):
        """Select the actual Elasticsearch reply by launch state and location."""
        site = path.split("/")[-1]
        doc = (self.current if self.running else self.restored).get(site)
        if doc is None:
            return 404, None
        return 200, {"_version": doc["version"], "_source": doc["source"]}

    def read(self, host, path):
        """Return a correct app response independently of the raw index document."""
        self.assertTrue(self.running)
        if path == "/warehouse-publications":
            return self.status
        site = path.split("/")[2]
        self.reads.append(site)
        return 200, self.captured.get(site, {"source": {"items": []}})["source"]["items"]

    def verify(self):
        """Observe both sides of the launch boundary."""
        return probe.verify_restart("host", self.captured, runtime="node")

    def test_startup_republication(self):
        """A fresh version and private metadata may accompany identical public fields."""
        for doc in self.current.values():
            doc["version"] += 1
            doc["source"]["generation"] = 2
        result = self.verify()
        self.assertEqual(result["restoredVersions"], {"A": 3, "B": 4, "H": 2})
        self.assertEqual(result["restartVersions"], {"A": 4, "B": 5, "H": 3})
        self.assertEqual(self.reads, ["A", "B", "H", "unknown"])

    def test_exact_archive_required_before_start(self):
        """An unchanged post-start index cannot mask a faulty restore."""
        for change in ("missing", "version", "metadata", "items"):
            with self.subTest(change=change):
                self.restored = deepcopy(self.captured)
                if change == "missing":
                    del self.restored["A"]
                elif change == "version":
                    self.restored["A"]["version"] += 1
                elif change == "metadata":
                    self.restored["A"]["source"]["unexpected"] = True
                else:
                    self.restored["A"]["source"]["items"].pop()
                with self.assertRaises(RuntimeError):
                    self.verify()
                self.assertEqual(self.launches, 0)

    def test_rejects_changed_public_page(self):
        """A correct HTTP cache cannot conceal a missing, misplaced, partial or reordered document."""
        for change in ("missing", "location", "partial", "order"):
            with self.subTest(change=change):
                self.current = deepcopy(self.captured)
                page = self.current["H"]["source"]
                if change == "missing":
                    del self.current["H"]
                elif change == "location":
                    page["location"] = "B"
                elif change == "partial":
                    page["items"].pop()
                else:
                    page["items"].reverse()
                with self.assertRaisesRegex(probe.WrongObservation, "stored-H"):
                    self.verify()

    def test_requires_active(self):
        """Returning to the initial build after restart still fails the published task."""
        self.status = (200, {"state": "Building"})
        with self.assertRaisesRegex(probe.WrongObservation, "restore-active"):
            self.verify()
