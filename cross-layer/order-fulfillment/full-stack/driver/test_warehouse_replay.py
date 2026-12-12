"""Regression checks for the warehouse handoff, including separation of author and grader inputs."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cohesive_evals.evidence import dump, sha
from warehouse_replay import check_stores


class StoreTests(unittest.TestCase):
    """Ensure a plausible application grade cannot conceal swapped physical inputs."""

    def test_restored_pair_requires_both_hashes(self):
        """Changing either database invalidates a two-store checkpoint before it reaches a new author."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pg = root / "database.dump"
            es = root / "search.tar.gz"
            pg.write_bytes(b"committed postgres")
            es.write_bytes(b"active search")
            seed = dict(databaseSha256=sha(pg), searchSha256=sha(es))
            dump(root / "checkpoint.json", seed)
            self.assertEqual(check_stores(root, True), seed)
            for store in (pg, es):
                with self.subTest(store=store.name):
                    contents = store.read_bytes()
                    store.write_bytes(b"author scratch data")
                    with self.assertRaises(ValueError):
                        check_stores(root, True)
                    store.write_bytes(contents)

    def test_before_cutover_needs_only_postgres(self):
        """An empty cluster is created for the publication request and never borrowed from a later task."""
        with TemporaryDirectory() as directory:
            root = Path(directory)
            pg = root / "database.dump"
            pg.write_bytes(b"import complete")
            seed = dict(databaseSha256=sha(pg))
            dump(root / "checkpoint.json", seed)
            self.assertEqual(check_stores(root, False), seed)
            with self.assertRaises(KeyError):
                check_stores(root, True)
