"""Check approval trial provenance without rerunning authors or assuming an implementation choice."""
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from verify_approval import SCENARIOS

BASE = Path(__file__).resolve().parent
RUN = BASE / "participant-grants"
NATIVE = {"cohesive", "cohesive-mcp"}


class ParticipantTrials(unittest.TestCase):
    """Keep fixed inputs, fresh author evidence and the independent observations distinct."""

    def test_fixed_inputs(self):
        """The SDK may change the source tree and tools, but not the task, fixtures or controller."""
        previous = read_json(BASE / "pins/sources.json")
        current = read_json(RUN / "pins/sources.json")
        self.assertEqual(NATIVE, set(current))
        for arm, metadata in current.items():
            with self.subTest(arm=arm):
                self.assertEqual(dict(previous[arm], tree=metadata["tree"]), metadata)
                self.assertNotEqual(previous[arm]["tree"], metadata["tree"])
                original = read_json(BASE / "pins" / f"{arm}.json")
                updated = read_json(RUN / "pins" / f"{arm}.json")
                for key in ("execServer", "containerOptions", "tools"):
                    self.assertEqual(original.get(key), updated.get(key))
                self.assertNotEqual(original["discoveryCliSha256"], updated["discoveryCliSha256"])

    def test_observations(self):
        """Bind the results to new sessions and recompute the charge including final overruns."""
        for arm in NATIVE:
            with self.subTest(arm=arm):
                pins = read_json(RUN / "pins" / f"{arm}.json")
                before = read_json(BASE / "results" / arm / "public.json")
                folder = RUN / arm
                result = read_json(folder / "public.json")
                self.assertEqual(pins["dispatchSha256"][arm], result["hashes"]["dispatch.json"])
                self.assertNotEqual(before["hashes"]["events.jsonl.gz"], result["hashes"]["events.jsonl.gz"])
                self.assertEqual(sha(folder / "submission.patch"), result["replaySha256"])
                self.assertEqual(pins.get("exporterSha256"), result.get("exporterSha256"))
                if arm == "cohesive":
                    self.assertFalse(result["calls"])
                charged = result["growth"] + result["usage"]["outputTokens"]
                self.assertEqual(charged, result["budget"]["charged"])
                self.assertEqual(max(0, charged - 60_000), result["budget"]["overrun"])
                checks = read_json(folder / "checks.json")
                grades = checks["scenarios"]
                self.assertEqual(set(SCENARIOS), set(grades))
                original = read_json(BASE / "results" / arm / "checks.json")
                self.assertEqual(original["scenarios"], grades)
                self.assertEqual({"offline": "passed", "membership": "passed", "supervised": "passed"},
                                 checks["authorTests"])
                for key, session in (("previous", before), ("fresh", result)):
                    first = checks["discovery"][key]["beforeFirstFileChange"]
                    self.assertLessEqual(first["charged"], session["budget"]["charged"])
                    self.assertLessEqual(first["updates"], session["budget"]["updates"])
