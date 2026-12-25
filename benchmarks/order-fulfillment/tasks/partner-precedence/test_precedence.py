"""Check I7.2 failure classification and agreement with the sealed comparison."""

from subprocess import CalledProcessError, CompletedProcess
import unittest
from unittest.mock import patch

from qualify_precedence import HERE, controls, oracle, read_json, sha, validate
from prepare import PREVIOUS


class PrecedenceTests(unittest.TestCase):
    """Keep both conditions accountable to the same observations."""

    def test_disconnect(self):
        """Timeout, normal 204 and unrequested disconnect cannot witness a lost acknowledgement."""
        with patch.object(oracle, "command") as command:
            command.return_value = CompletedProcess([], 52, "000")
            self.assertIsNone(oracle.post("host", "key", "/order", {}, disconnect=True))
            with self.assertRaises(CalledProcessError):
                oracle.post("host", "key", "/order", {})
            for code, output in ((28, "000"), (56, "204")):
                command.return_value = CompletedProcess([], code, output)
                with self.assertRaises(CalledProcessError):
                    oracle.post("host", "key", "/order", {}, disconnect=True)
            command.return_value = CompletedProcess([], 0, "204")
            self.assertEqual(oracle.post("host", "key", "/order", {}, disconnect=True), 204)

    def test_failure_classification(self):
        """Only the matching named behavior qualifies a control."""
        for kind in ("build", "setup", "passed", "unsupported"):
            with self.assertRaises(RuntimeError):
                validate("control", dict(kind=kind, assertion="manual-wins"), "manual-wins")
        wrong = dict(kind="behavioral", assertion="access/no-write")
        with self.assertRaises(RuntimeError):
            validate("control", wrong, "manual-wins")
        with self.assertRaises(RuntimeError):
            validate("reference", wrong)

    def test_same_grades(self):
        """Bind both reports to their inputs, including the earlier positive schedules."""
        expected = dict(ambiguous="link/other", manual="manual-wins", note="partner-note",
                        omit="omitted-date", hidden="reprotect/partner")
        for arm, store in (("conventional", "conventional"), ("cohesive", "postgres")):
            with self.subTest(arm=arm):
                report = read_json(HERE / f"{arm}-results.json")
                parent = read_json(PREVIOUS / f"{arm}-results.json")
                self.assertEqual(report["arm"], arm)
                self.assertEqual(report["kind"], "passed")
                self.assertEqual(report["sdk"], parent["sdk"])
                for path, digest in report["inputs"].items():
                    self.assertEqual(sha(HERE / path), digest, path)
                for name, path in (("Planning.cs", HERE), ("PlanOrder.cs", HERE / arm)):
                    self.assertEqual(report["application"][name], sha(path / name))
                self.assertEqual(report["retained"]["previous"], parent["retained"])
                for name in ("known", "omitted", "matching"):
                    self.assertEqual(report["retained"][name], parent["cases"][name])
                cases = report["cases"]
                self.assertEqual(cases["planning-first"], dict(kind="passed", pages=list(range(5)), races=2,
                                                               rollback=True, lostReply=True))
                self.assertEqual(cases["partner-first"], dict(kind="passed", pages=list(range(3)), races=0,
                                                              rollback=False, lostReply=False))
                self.assertEqual(cases["offline"], dict(kind="passed", releasedToPlanning=True,
                                                        withdrewToPartner=True, bothAbsent=True))
                self.assertEqual({k: v[-1] for k, v in controls(store).items()}, expected)
                for name, label in expected.items():
                    validate(name, cases[name], label)
