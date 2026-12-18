"""Exercise the offline explanation grader with archived output and deliberate reporting errors."""
import json
import subprocess
import unittest
from unittest.mock import patch

from adoption.explain import qualify
from cohesive_evals.evidence import read_json, sha


class ExplanationTests(unittest.TestCase):
    """Check evidence provenance and negative controls without a provider or database."""

    def test_sources_and_first_pages(self):
        """Match all six source hashes and check the linked approval evidence."""
        report = read_json(qualify.HERE / "evidence.json")
        self.assertEqual(qualify.TOOLS, report["tools"])
        rows = report["loadSearch"]
        self.assertEqual([(n, arm) for n in (1, 2, 3) for arm in ("parent", "candidate")],
                         [(row["trial"], row["arm"]) for row in rows])
        for row in rows:
            folder = qualify.LOAD / "authors/blind/inputs" / str(row["trial"])
            self.assertEqual(sha(folder / (row["arm"] + ".cs")), row["source"])
            self.assertEqual(row["trial"] != 3, "Sequence ascending" in row["order"])
        answers = {row["id"]: row for row in report["approval"]["answers"]}
        self.assertEqual(set(answers), set(qualify.APPROVAL))
        qualify.require_refusal(answers["partner/approve-recovery"]["firstPage"])
        for row in rows + list(answers.values()):
            self.assertLessEqual(max(row["pageBytes"]), 2048)

    def test_unrelated_refusal(self):
        """Reject a plausible answer where a different branch refuses the request."""
        with self.assertRaisesRegex(AssertionError, "Self-approval"):
            qualify.require_refusal(["#1 if (result(#2).Entity.ProposedBy Eq process.input.Actor) to #3",
                                     '#3 return "Accepted"', '#4 return "Forbidden"'])

    def test_bad_pages(self):
        """Reject hidden first answers, skipped pages, silent staleness and oversized replies."""
        valid = dict(id="service", freshness="declared inputs match", changedInputs=0, snapshotId="abc",
                     facts=["answer"], total=1, nextOffset=None)
        for edit in (dict(facts=["other"]), dict(total=2), dict(changedInputs=1),
                     dict(facts=["answer" + "é" * 1024])):
            payload = json.dumps(valid | edit, ensure_ascii=False).encode()
            with self.subTest(fields=list(edit)), patch.object(subprocess, "run") as run:
                run.return_value.stdout = payload
                with self.assertRaises(AssertionError):
                    qualify.inspect("tool", "root", "service", ["answer"])
