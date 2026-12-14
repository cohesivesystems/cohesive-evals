"""Check archived budget calibration and reject corrupt session traces."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cohesive_evals.harness.budget import CALIBRATION, GROWTH
from calibration import (HERE, followup, grade_summary, history, replay, report,
                         submitted_result, verify_dependencies)


class ReplayTests(unittest.TestCase):
    """Protect the boundary between observed controller events and unobserved follow-up work."""

    def test_sdk_lookup_inventory_is_explicit(self):
        """Reject both missing and unrequested SDK tools on otherwise identical dispatches."""
        from calibration import checked_session
        from growth import BASE, REPEAT

        plan = json.loads((REPEAT.root / "inputs.json").read_bytes())["stages"]["remainder"]
        args = ("remainder", "cohesive-mcp", plan, HERE.parent / "remainder/task.md", GROWTH, BASE)
        for trial, lookup in [("growth-03", False), ("growth-04", True)]:
            root = HERE / "evidence" / trial
            checked_session(root, *args, sdk_lookup=lookup)
            with self.assertRaisesRegex(ValueError, "Dispatch drift"):
                checked_session(root, *args, sdk_lookup=not lookup)

    def test_pinned_lookup_inventory(self):
        """Require the precommitted lookup tool without allowing tool drift in earlier sessions."""
        from cohesive_evals.harness.codex import expected_inventory
        from calibration import checked_session
        from growth import BASE, REPEAT

        original = expected_inventory(True)["cohesive"]
        tools = sorted([*original, "lookup"])
        self.assertNotIn("lookup", original)
        self.assertEqual(expected_inventory(True, pinned_tools=tools), {"cohesive": tools})
        for invalid in ([], tools[::-1], sorted([*tools, "lookup"])):
            with self.assertRaisesRegex(ValueError, "sorted, unique"):
                expected_inventory(True, pinned_tools=invalid)
        plan = json.loads((REPEAT.root / "inputs.json").read_bytes())["stages"]["remainder"]
        with self.assertRaisesRegex(ValueError, "Dispatch drift"):
            checked_session(HERE / "evidence/growth-03", "remainder", "cohesive-mcp", plan,
                            HERE.parent / "remainder/task.md", GROWTH, BASE, pinned_tools=tools)

    def test_lookup_pages_and_related_versions(self):
        """Do not credit suggestions as exact hits or trust a sibling from another SDK version."""
        from growth import lookup_measurement

        item = dict(arguments=dict(symbol="ReadTable", limit=1), status="completed")
        page = dict(items=[dict(version="v")], related=[dict(version="v", signature="Bindings.ReadTables()")])
        observed = lookup_measurement(item, dict(result=page, changedInputs=["App.cs"]), "v")
        self.assertEqual(observed["changedInputs"], ["App.cs"])
        self.assertNotIn("changedInputs", lookup_measurement(item, dict(result=page, changedInputs=[]), "v"))
        self.assertEqual(observed["resultCount"], 1)
        self.assertEqual(observed["related"], ["Bindings.ReadTables()"])
        self.assertEqual(lookup_measurement(item, dict(result=dict(items=[])), "v")["resultCount"], 0)
        self.assertIsNone(lookup_measurement(item | dict(status="failed"), {}, "v")["resultCount"])
        page["related"][0]["version"] = "stale"
        with self.assertRaisesRegex(ValueError, "pinned SDK"):
            lookup_measurement(item, dict(result=page), "v")

    def test_catalog_change_is_server_only(self):
        """Reject a budget, SDK or control change between the mismatched and aligned MCP runs."""
        from growth import check_catalog_update, read_json, sha

        first = HERE / "evidence/growth-15"
        second = HERE / "evidence/growth-16"
        inputs = read_json(second / "inputs.json")
        pins = read_json(second / "pins.json")
        digest = sha(first / "cast-check.json")
        check_catalog_update(first, second, inputs, pins, digest)
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            check_catalog_update(first, second, inputs | dict(limit=1), pins, digest)
        with self.assertRaisesRegex(ValueError, "server"):
            check_catalog_update(first, second, inputs, pins | dict(sdk={}), digest)
        with self.assertRaisesRegex(ValueError, "semantic controls"):
            check_catalog_update(first, second, inputs, pins, "wrong digest")

    def test_projection_control_binds_both_packages(self):
        """A control validated by another server or release cannot qualify the joint upgrade."""
        from growth import checked_ranked_upgrade, check_projection_control

        root = HERE / "evidence/growth-17"
        prior = HERE / "evidence/growth-16"
        pins, _, _ = checked_ranked_upgrade(root, prior, joint_release=True)
        check_projection_control(root, prior, pins)
        with self.assertRaisesRegex(ValueError, "bundled server"):
            check_projection_control(root, prior, pins | dict(serverDll="other"))
        with self.assertRaisesRegex(ValueError, "shared assembly"):
            check_projection_control(root, prior, pins | dict(serverRevision="other"))

    def test_archived_prefixes(self):
        """The same 66 development sessions ended before the candidate threshold."""
        self.assertEqual(history(), dict(sessions=66, minCharged=9777, medianCharged=22530,
                                         maxCharged=57034, minUpdates=4, maxUpdates=6,
                                         reachedCandidate=0))

    def test_replayed_crossing(self):
        """Changing the stop, totals, or number of updates after interruption invalidates evidence."""
        usage = dict(inputTokens=90000, cachedInputTokens=40000, outputTokens=10000, totalTokens=100000)
        event = dict(method="thread/tokenUsage/updated", params=dict(tokenUsage=dict(total=usage)))
        line = json.dumps(event).encode() + b"\n"
        session = dict(stop="token-budget", usage=usage, elapsedSeconds=10)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl.gz"
            path.write_bytes(gzip.compress(line))
            result = replay(path, session, CALIBRATION)
            self.assertEqual(result["firstCrossing"], 1)
            self.assertEqual(result["otherPolicyFirstCrossing"], 1)
            for change in (dict(stop="wall-budget"), dict(stop="completed"), dict(usage={})):
                with self.assertRaises(ValueError):
                    replay(path, session | change, CALIBRATION)
            path.write_bytes(gzip.compress(line * 2))
            with self.assertRaisesRegex(ValueError, "first crossing"):
                replay(path, session, CALIBRATION)

    def test_growth_replay_distinguishes_uncached_crossing(self):
        """A large uncached opening request can cross the old cap while growth finishes normally."""
        usage = dict(inputTokens=70000, cachedInputTokens=0, outputTokens=900, totalTokens=70900)
        event = dict(method="thread/tokenUsage/updated", params=dict(tokenUsage=dict(total=usage, last=usage)))
        end = dict(method="turn/completed", params=dict(turn=dict(status="completed")))
        session = dict(stop="completed", usage=usage, elapsedSeconds=1)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl.gz"
            path.write_bytes(gzip.compress((json.dumps(event) + "\n" + json.dumps(end) + "\n").encode()))
            result = replay(path, session, GROWTH)
            self.assertEqual(result["charged"], 900)
            self.assertIsNone(result["firstCrossing"])
            self.assertEqual(result["otherPolicyFirstCrossing"], 1)
            with self.assertRaisesRegex(ValueError, "first crossing"):
                replay(path, session, CALIBRATION)

    def test_matched_rehearsal(self):
        """All new dispatches must match their original fixtures and reproduce the report."""
        root = HERE / "evidence/budget-01"
        self.assertEqual(report(root), json.loads((root / "report.json").read_bytes()))

    def test_dependency_drift(self):
        """Reject a changed package or project even when matching a new dispatch would be possible."""
        pins = json.loads((HERE / "evidence/budget-02/inputs.json").read_bytes())
        verify_dependencies(pins)
        for arm in ("conventional", "cohesive", "cohesive-mcp"):
            source = pins["stages"]["ranked"]["arms"][arm]["source"]
            source["packages/unplanned.nupkg"] = "extra"
            with self.assertRaisesRegex(ValueError, "Dependency drift"):
                verify_dependencies(pins)
            del source["packages/unplanned.nupkg"]

    def test_startup_needs_separate_evidence(self):
        """Keep raw setup failures unassigned unless a fresh run confirms a participant defect."""
        with TemporaryDirectory() as tmp:
            grade = Path(tmp) / "grade.json"
            grade.write_text('{"kind":"setup"}')
            self.assertEqual(grade_summary(grade), {"kind": "setup"})
            review = grade.with_name("startup.json")
            for code in (0, 124, 134):
                review.write_text(json.dumps(dict(kind="startup", reason="fresh restore",
                                                  diagnostic="missing column", exitCode=code)))
                if code == 134:
                    self.assertEqual(grade_summary(grade), dict(kind="startup", originalKind="setup"))
                else:
                    with self.assertRaises(ValueError):
                        grade_summary(grade)

    def test_fixed_sdk_followup(self):
        """Rebuild the six saved results, including their first stops and evidence digests."""
        root = HERE / "evidence/budget-02"
        self.assertEqual(followup(root), json.loads((root / "report.json").read_bytes()))

    def test_incomplete_test_commands(self):
        """A successful restore alone or a run without a build cannot count as passing."""
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for action in ("restore", "run"):
                command = dict(command=["dotnet", action], exitCode=0)
                (folder / "submitted-tests.json").write_text(json.dumps([command]))
                with self.assertRaises(ValueError):
                    submitted_result(folder)

    def test_script_result_is_not_a_build_diagnosis(self):
        """A single verification script reports one outcome even when it includes several steps."""
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            evidence = folder / "submitted-tests.json"
            for status, expected in [(0, "passed"), (1, "script-failed")]:
                evidence.write_text(json.dumps([dict(command=["sh", "tests/run.sh"], exitCode=status)]))
                self.assertEqual(submitted_result(folder), expected)
            for invalid in ([], ["sh"], ["echo", "run"]):
                evidence.write_text(json.dumps([dict(command=invalid, exitCode=0)]))
                with self.assertRaises(ValueError):
                    submitted_result(folder)
