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
                self.check_grades(arm, checks)
                for key, session in (("previous", before), ("fresh", result)):
                    evidence = checks["discovery"][key]
                    # A shell-only author emits no structured fileChange event.
                    first = evidence.get("beforeFirstSourceWrite") or evidence["beforeFirstFileChange"]
                    self.assertLessEqual(first["charged"], session["budget"]["charged"])
                    self.assertLessEqual(first["updates"], session["budget"]["updates"])

    def check_grades(self, arm, checks):
        """Compare successful cohorts with their predecessors, accounting for observed transport retries."""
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
                if event is None:
                    self.assertEqual("commandExecution", write["source"])
                else:
                    self.assertLessEqual(write["line"], event["line"])
                    self.assertLessEqual(write["charged"], event["charged"])
                for name in fresh["learnResponses"]:
                    self.assertEqual("completed", fresh["learn"][name])


class CompactTrials(DiscoveryTrials):
    """Check the compact discovery trial against the frozen discovery baseline."""

    parent_pins = DiscoveryTrials.evidence / "pins"
    previous = DiscoveryTrials.evidence
    evidence = RUN / "compact"
    post_attempts = {"cohesive": 1, "cohesive-mcp": 1}

    def test_starter_changes_only_add_comments(self):
        """Bind the reviewed patch to its SDK pin and reject executable source changes."""
        patch = self.evidence / "starter.patch"
        self.assertEqual(read_json(self.evidence / "sdk.json")["starterComments"], sha(patch))
        lines = patch.read_text().splitlines()
        edits = [line for line in lines if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))]
        self.assertEqual(4, len(edits))
        for line in edits:
            self.assertTrue(line.startswith("+        // "), line)

    def test_discovery_counts_include_cli_and_mcp(self):
        """Count every recorded invocation, including failed examples and paged symbol requests."""
        for arm in NATIVE:
            with self.subTest(arm=arm):
                folder = self.evidence / arm
                fresh = read_json(folder / "checks.json")["discovery"]["fresh"]
                calls = read_json(folder / "public.json")["calls"]
                self.assertEqual(calls.get("lookup.completed", 0), len(fresh["lookups"]))
                self.assertEqual(calls.get("learn.completed", 0), len(fresh["learnResponses"]))
                for snippet in fresh["cliSnippets"]:
                    if "error" in snippet:
                        self.assertEqual("No matching example", snippet["error"])
                    else:
                        self.assertGreater(snippet["characters"], 0)
                        self.assertEqual(len(snippet["sha256"]), 64)


class DeliveryReplay(unittest.TestCase):
    """Check the post-session delivery replay separately from the author trials."""

    evidence = RUN / "compact"
    replay = evidence / "replay"

    def test_delivery_replay(self):
        """Pin the original grades and allow recovery POST counts to vary without changing commitments."""
        pins = read_json(self.replay / "sdk.json")
        results = read_json(self.replay / "checks.json")
        self.assertEqual(read_json(self.evidence / "sdk.json")["revision"][:8], pins["previous"])
        self.assertEqual(NATIVE, set(results))
        for arm, record in results.items():
            with self.subTest(arm=arm):
                original = self.evidence / arm / "checks.json"
                self.assertEqual(sha(original), record["checksSha256"])
                self.assertEqual(pins["trees"][arm], record["tree"])
                self.assertEqual(len(SCENARIOS), record["passed"])
                self.assertEqual(["offline", "membership", "supervised"], record["authorSuites"])
                expected = read_json(original)["scenarios"]["approval_recovery"]
                self.assertGreaterEqual(record["approval"]["postAttempts"], 1)
                expected["postAttempts"] = record["approval"]["postAttempts"]
                self.assertEqual(expected, record["approval"])

    def test_registration_controls(self):
        """A failed build or generic timeout cannot count as the intended setup rejection."""
        controls = read_json(self.replay / "controls.json")
        for name, reason in (("original-guard", "direct flag or empty text comparison"),
                             ("clear-recovery-key", "overwrites retained provider key 'RecoveryKey'")):
            with self.subTest(control=name):
                result = controls[name]
                self.assertEqual("passed", result["build"])
                self.assertEqual("rejected", result["registration"])
                self.assertIn("partner-reservation/complete-recovery", result["cause"])
                self.assertIn(reason, result["cause"])


class GuardTrials(DiscoveryTrials):
    """Keep the timeout diagnostic copies distinct from the original timed sessions."""

    previous = RUN / "compact"
    parent_pins = previous / "pins"
    evidence = previous / "guard-trial"

    def check_grades(self, arm, checks):
        """Require a setup failure at registration and exclude it from behavioral scores."""
        self.assertEqual(set(SCENARIOS), set(checks["scenarios"]))
        for grade in checks["scenarios"].values():
            self.assertEqual({"kind": "setup", "detail": "CalledProcessError"}, grade)
        self.assertIn("250 ms beyond RequestTimeout", checks["migration"]["message"])
        self.assertEqual({"offline": "passed", "membership": "setup", "supervised": "setup"},
                         checks["authorTests"])

    def test_only_sdk_and_tools_changed(self):
        """Match starter hints to #307 and the upgraded release to its already qualified replay."""
        pin = read_json(self.previous / "guard-trial.json")
        baseline = read_json(self.previous / "sdk.json")
        replay = read_json(self.previous / "replay/sdk.json")
        self.assertEqual(pin, dict(baseline, **{k: replay[k] for k in ("manifest", "tools", "revision")}))
        self.assertEqual(sha(self.previous / "starter.patch"), pin["starterComments"])

    def test_timeout_control(self):
        """Verify one removed setting per arm and preserve each independent observation."""
        for arm in NATIVE:
            with self.subTest(arm=arm):
                folder = self.evidence / arm
                patch = folder / "timeout.patch"
                edits = [line for line in patch.read_text().splitlines()
                         if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))]
                self.assertEqual(1, len(edits))
                self.assertEqual("-RequestTimeout=TimeSpan.FromSeconds(2)", edits[0].replace(" ", "").rstrip(","))
                control = read_json(folder / "timeout.json")
                self.assertEqual(sha(patch), control["patchSha256"])
                self.assertEqual(read_json(folder / "public.json")["submittedTree"], control["parent"])
                self.assertNotEqual(control["parent"], control["tree"])
                self.assertEqual({"offline": "passed", "membership": "passed", "supervised": "passed"},
                                 control["authorTests"])
                self.assertEqual(set(SCENARIOS), set(control["scenarios"]))
                expected = read_json(self.previous / arm / "checks.json")["scenarios"]
                self.assertEqual(expected["reservation"], control["isolatedReservation"])
                observed = control["scenarios"]
                if arm == "cohesive":
                    # Do not let a successful isolated repeat overwrite the initial deadline miss.
                    miss = observed.pop("reservation")
                    self.assertEqual("behavioral", miss["kind"])
                    self.assertEqual("recovered-reservation", miss["assertion"])
                    expected.pop("reservation")
                self.assertEqual(expected, observed)


class TimingReplay(unittest.TestCase):
    """Pin the diagnostic run that kept each submitted provider timeout."""

    def test_timeout_only_replay(self):
        """Exclude unrelated app edits and keep the first reservation miss separate from its repeat."""
        folder = RUN / "compact/guard-trial"
        timing = folder / "timing"
        pins = read_json(timing / "sdk.json")
        controls = read_json(timing / "controls.json")
        results = read_json(timing / "checks.json")
        self.assertEqual(read_json(RUN / "compact/guard-trial.json")["revision"][:8], pins["previous"])
        self.assertEqual(NATIVE, set(results))
        for arm, result in results.items():
            with self.subTest(arm=arm):
                self.assertEqual(read_json(folder / arm / "public.json")["submittedTree"], result["parent"])
                self.assertEqual(pins["trees"][arm], result["tree"])
                self.assertIn("00:00:02.250", controls[arm]["cause"])
                self.assertIn("00:00:01.250", controls[arm]["cause"])
                patch = timing / f"{arm}.patch"
                self.assertEqual(controls[arm]["patchSha256"], sha(patch))
                edits = [line.replace(" ", "").rstrip(",") for line in patch.read_text().splitlines()
                         if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))]
                self.assertEqual(["-RetryAfter=TimeSpan.FromMilliseconds(1250)",
                                  "-MaximumRetryDelay=TimeSpan.FromMilliseconds(1250)"], edits)
                baseline = folder / arm / "timeout.json"
                self.assertEqual(sha(baseline), result["baselineSha256"])
                prior = read_json(baseline)
                self.assertEqual(prior["isolatedReservation"], result["reservation"])
                self.assertEqual(prior["scenarios"]["approval_recovery"], result["approval"])
                self.assertEqual(prior["authorTests"], result["authorTests"])
                self.assertEqual({}, result["differences"])
                self.assertEqual(len(SCENARIOS), result["passed"])


class TimingTrials(DiscoveryTrials):
    """Check fresh timing SDK sessions separately from modified copies of earlier submissions."""

    previous = RUN / "compact/guard-trial"
    parent_pins = previous / "pins"
    evidence = RUN / "compact/timing-trial"

    def test_timing_release(self):
        """Apply the qualified timing release to the exact previous starter."""
        base = read_json(RUN / "compact/guard-trial.json")
        release = read_json(self.previous / "timing/sdk.json")
        pins = read_json(RUN / "compact/timing-trial.json")
        self.assertEqual(pins, dict(base, **{k: release[k] for k in ("manifest", "tools", "revision")}))
        self.assertEqual(sha(RUN / "compact/starter.patch"), pins["starterComments"])

    def check_grades(self, arm, checks):
        """Use the last passing original cohort for behavior since #315 stopped at setup."""
        expected = read_json(RUN / "compact" / arm / "checks.json")["scenarios"]
        self.assertEqual(set(SCENARIOS), set(checks["scenarios"]))
        self.assertEqual(expected, checks["scenarios"])
        supervised = "failed" if arm == "cohesive-mcp" else "passed"
        self.assertEqual({"offline": "passed", "membership": "passed", "supervised": supervised},
                         checks["authorTests"])

    def test_discovery_before_edit(self):
        """Pin when advice reached each author without inferring why they chose an API."""
        for arm in NATIVE:
            with self.subTest(arm=arm):
                folder = self.evidence / arm
                fresh = read_json(folder / "checks.json")["discovery"]["fresh"]
                calls = read_json(folder / "public.json")["calls"]
                self.assertEqual(calls.get("lookup.completed", 0), len(fresh["lookups"]))
                self.assertEqual(calls.get("learn.completed", 0), len(fresh["learnResponses"]))
                for key in ("leaseMargin", "eligibility"):
                    self.assertLess(fresh["firstDeliveryGuidance"][key], fresh["beforeFirstSourceWrite"]["line"])

    def test_lock_diagnostic(self):
        """Keep the original timeout and bind the separate wait probe to the MCP test alone."""
        folder = self.evidence / "cohesive-mcp"
        checks = read_json(folder / "checks.json")
        self.assertEqual("failed", checks["authorTests"]["supervised"])
        self.assertEqual(142, checks["authorFailure"]["line"])
        result = read_json(folder / "wait.json")
        patch = folder / "wait.patch"
        self.assertEqual(sha(patch), result["patchSha256"])
        self.assertEqual(read_json(folder / "public.json")["submittedTree"], result["parent"])
        paths = [line[4:] for line in patch.read_text().splitlines() if line.startswith(("--- ", "+++ "))]
        self.assertEqual([f"{side}/{checks['authorFailure']['test']}" for side in ("a", "b")], paths)
        self.assertEqual((1, 2, "passed"), (result["direct"], result["total"], result["supervised"]))
