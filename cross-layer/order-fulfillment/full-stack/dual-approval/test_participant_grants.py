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

    parent_pins = BASE / "pins"
    previous = BASE / "results"
    evidence = RUN
    post_attempts = {"cohesive": 1, "cohesive-mcp": 1}

    def test_fixed_inputs(self):
        """The SDK may change the source tree and tools, but not the task, fixtures or controller."""
        previous = read_json(self.parent_pins / "sources.json")
        current = read_json(self.evidence / "pins/sources.json")
        self.assertEqual(NATIVE, set(current))
        for arm, metadata in current.items():
            with self.subTest(arm=arm):
                self.assertEqual(dict(previous[arm], tree=metadata["tree"]), metadata)
                self.assertNotEqual(previous[arm]["tree"], metadata["tree"])
                original = read_json(self.parent_pins / f"{arm}.json")
                updated = read_json(self.evidence / "pins" / f"{arm}.json")
                for key in ("execServer", "containerOptions", "tools"):
                    self.assertEqual(original.get(key), updated.get(key))
                self.assertNotEqual(original["discoveryCliSha256"], updated["discoveryCliSha256"])

    def test_observations(self):
        """Bind the results to new sessions and recompute the charge including final overruns."""
        for arm in NATIVE:
            with self.subTest(arm=arm):
                pins = read_json(self.evidence / "pins" / f"{arm}.json")
                before = read_json(self.previous / arm / "public.json")
                folder = self.evidence / arm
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
                original = read_json(self.previous / arm / "checks.json")
                # Freeze transport counts per run. The oracle requires one commitment
                # with a stable key and permits repeated POSTs after a lost reply.
                expected = original["scenarios"]
                expected["approval_recovery"]["postAttempts"] = self.post_attempts[arm]
                self.assertEqual(expected, grades)
                self.assertEqual({"offline": "passed", "membership": "passed", "supervised": "passed"},
                                 checks["authorTests"])
                for key, session in (("previous", before), ("fresh", result)):
                    first = checks["discovery"][key]["beforeFirstFileChange"]
                    self.assertLessEqual(first["charged"], session["budget"]["charged"])
                    self.assertLessEqual(first["updates"], session["budget"]["updates"])


class DiscoveryTrials(ParticipantTrials):
    """Apply the same provenance checks to the discovery refresh against the participant SDK."""

    parent_pins = RUN / "pins"
    previous = RUN
    evidence = RUN / "discovery"
    post_attempts = {"cohesive": 4, "cohesive-mcp": 1}

    def test_comparison_uses_previous_observations(self):
        """Reject a comparison that silently reclassifies the earlier discovery evidence."""
        for arm in NATIVE:
            with self.subTest(arm=arm):
                before = read_json(self.previous / arm / "checks.json")
                after = read_json(self.evidence / arm / "checks.json")
                self.assertEqual(before["discovery"]["fresh"], after["discovery"]["previous"])
                fresh = after["discovery"]["fresh"]
                write = fresh["beforeFirstSourceWrite"]
                event = fresh["beforeFirstFileChange"]
                self.assertLessEqual(write["line"], event["line"])
                self.assertLessEqual(write["charged"], event["charged"])
                for name in fresh["learnResponses"]:
                    self.assertEqual("completed", fresh["learn"][name])
