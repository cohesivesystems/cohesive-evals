"""Offline integrity checks for the hidden stage 12 assessment."""
import json
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from design import diagnosis, observations
from seeds import original, mutate, schedule, TARGETS

HERE = Path(__file__).resolve().parent


class DefectChecks(unittest.TestCase):
    """Keep diagnosis, false edits, malformed answers and checkpoint integrity distinct."""

    def test_diagnosis(self):
        """Separate incorrect localization and behavioral predictions from an exact label."""
        answer = dict(faults=["move"], lines={"move":42}, observed=observations("move"))
        result = diagnosis(json.dumps(answer), "move", 42)
        self.assertTrue(result["exact"] and result["localized"] and all(result["predictions"].values()))
        answer["observed"]["move"] = ["L", "M"]
        result = diagnosis(json.dumps(answer), "move", 43)
        self.assertTrue(result["exact"])
        self.assertFalse(result["localized"])
        self.assertFalse(result["predictions"]["move"])
        self.assertEqual(diagnosis(json.dumps(answer), "clean", None)["spurious"], ["move"])

    def test_clean(self):
        """Require a real, complete response even for a clean input."""
        answer = dict(faults=[], lines={}, observed=observations("clean"))
        result = diagnosis(json.dumps(answer), "clean", None)
        self.assertTrue(result["exact"])
        self.assertIsNone(result["localized"])
        self.assertEqual(diagnosis(json.dumps(answer), "identity", 5)["missed"], ["identity"])
        for text in ("", "{}", "null", '{"faults":[],' + json.dumps(answer)[1:]):
            self.assertEqual(diagnosis(text, "clean", None)["status"], "malformed")

    def test_results(self):
        """Replay diagnoses and verify that all twenty graded sources are present."""
        from summarize_defects import verified
        rows = verified()
        self.assertEqual(len(rows), 20)
        for row in rows:
            self.assertEqual(row["review"]["successfulBuildCommands"], 0)
            self.assertGreaterEqual(row["repair"]["successfulBuildCommands"], 1)

    def test_archive(self):
        """Regenerate all mutations from the qualified parent and verify the exact first failed check."""
        manifest = read_json(HERE / "manifest.json")
        slots = list(schedule())
        self.assertEqual(manifest["schedule"], slots)
        self.assertEqual(len(manifest["controls"]), 30)
        for filename, digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/filename), digest)
        for i in range(0, 20, 2):
            a, b = slots[i:i+2]
            self.assertNotEqual(a["arm"], b["arm"])
            self.assertEqual((a["trial"], a["kind"]), (b["trial"], b["kind"]))
        from hashlib import sha256
        for record in manifest["controls"]:
            clean = original(HERE.parent, record)
            self.assertEqual(sha(clean), record["clean"])
            edited, line = mutate(clean.read_text(), record)
            self.assertEqual(sha256(edited.encode()).hexdigest(), record["supplied"])
            self.assertEqual(line, record["line"])
            if record["kind"] in TARGETS:
                self.assertEqual(record["grade"]["failed"], TARGETS[record["kind"]])
            if record["kind"] == "clean":
                self.assertTrue(record["grade"]["reopened"])
                self.assertEqual(record["grade"]["passed"], 31)


if __name__ == "__main__":
    unittest.main()
