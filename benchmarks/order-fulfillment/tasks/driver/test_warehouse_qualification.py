"""Reconstruct warehouse sources and check failure attribution without Docker or model calls."""
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from participant import files, stage_native
from qualify_transfer import CONDITIONS, apply_change
from qualify_warehouse import HISTORY, SEARCH, TASKS, detected, stage
from transfer import MATCHED, read_json, record, sha


class WarehouseQualification(unittest.TestCase):
    """Keep both replay chains reproducible from checked-in inputs."""

    def test_sources(self):
        """Recreate both branches and require unchanged locks, packet pins and inherited sources."""
        pins = read_json(TASKS.parent / "campaigns/alchemy-warehouse-340/results.json")
        for arm in ("alchemy", "alchemy-native"):
            with self.subTest(arm=arm), TemporaryDirectory() as folder:
                root = Path(folder)
                parent = root / "ranked"
                work = parent / "work"
                if arm == "alchemy-native":
                    stage_native(work)
                else:
                    shutil.copytree(CONDITIONS / arm, work, ignore=shutil.ignore_patterns("node_modules", "dist"))
                for task in ("partial-release", "remainder", "ranked"):
                    apply_change(work, arm, task)
                lock = sha(work / "package-lock.json")
                image = read_json(MATCHED)["images"][arm]
                for task in (HISTORY, SEARCH):
                    dump = parent / "database.dump"
                    dump.write_bytes(b"fixture")
                    source = files(work)
                    record(parent / "checkpoint.json", dict(
                        task=parent.name, arm=arm, mode="reference", coldRestore=True, kind="passed",
                        image=image, source=source, databaseSha256=sha(dump)))
                    output = root / task
                    work, _, _ = stage(parent, output, arm, task, False)
                    pin = pins[arm][task]
                    self.assertEqual(files(work), pin["source"])
                    self.assertEqual(sha(work / "package-lock.json"), lock)
                    self.assertEqual(sha(output / "request.md"), pin["request"])
                    self.assertNotIn(".NET", (output / "request.md").read_text())
                    self.assertEqual(files(parent / "work"), source)
                    dump.write_bytes(b"changed")
                    with self.assertRaisesRegex(ValueError, "database drift"):
                        stage(parent, root / "invalid", arm, task, False)
                    parent = output

    def test_controls(self):
        """An unrelated mismatch or setup error cannot satisfy a planted behavioral failure."""
        self.assertFalse(detected(HISTORY, dict(kind="setup")))
        failure = dict(kind="behavioral", assertion="atomic-progress", expected=[5]*3, observed=[5, 0, 0])
        self.assertTrue(detected(HISTORY, failure))
        self.assertFalse(detected(HISTORY, dict(failure, observed=[4, 0, 0])))
        page = list(range(50))
        failure = dict(kind="behavioral", assertion="picker-A", expected=[page], observed=[200, page[:10]])
        self.assertTrue(detected(SEARCH, failure))
        self.assertFalse(detected(SEARCH, dict(failure, observed=[503, page[:10]])))
        self.assertFalse(detected(SEARCH, dict(failure, observed=[200, page[1:11]])))
