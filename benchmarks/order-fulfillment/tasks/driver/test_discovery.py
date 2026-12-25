"""Exercise guide extraction, exposure, test milestones and complete frozen replay."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from discovery import GUIDE, render_guide, snippet, with_capabilities
from author_session import cli_mounts, tool_digest
from cohesive_evals.evidence import sha
from discovery_report import PILOT, guide_reads, observations, report


class DiscoveryTests(unittest.TestCase):
    """Keep the example, trial intervention and test labels independently auditable."""

    def test_guide_uses_the_verified_release(self):
        """Update both guide pins together and reject altered packages before an author starts."""
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / GUIDE.name).write_bytes(GUIDE.read_bytes())
            (work / "packages").mkdir()
            inventory = []
            for name in ("Cohesive.Transitions.Assurance", "Cohesive.Simulation"):
                package = work / "packages" / f"{name}.1.2.3.nupkg"
                package.write_text(name)
                inventory.append(dict(file=package.name, sha256=sha(package)))
            release = dict(packageVersion="1.2.3", packages=inventory)
            guide = render_guide(work, release)
            self.assertEqual(snippet(guide, "xml").count("[1.2.3]"), 2)
            self.assertEqual(snippet(guide, "csharp"), snippet(GUIDE.read_text(), "csharp"))
            self.assertIn("cohesive capabilities", guide)
            (work / GUIDE.name).write_text(guide)
            self.assertEqual(guide, render_guide(work, release))
            package.write_text("different")
            with self.assertRaisesRegex(ValueError, "Wrong verification package"):
                render_guide(work, release)

    def test_all_topics_are_shown_once_in_name_order(self):
        """No query, top-k selection or topic-specific ranking may shape the starter."""
        source = GUIDE.read_text()
        catalog = "zulu (Z) — final\nalpha (A) — first\n"
        guide = with_capabilities(source, catalog)
        self.assertIn("- alpha (A) — first\n- zulu (Z) — final", guide)
        with self.assertRaises(ValueError):
            with_capabilities(guide, catalog)
        for invalid in ("", "alpha a\nalpha b", "alpha a\n\nzulu b"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                with_capabilities(source, invalid)

    def test_cli_mount_is_shared_and_pinned(self):
        """Keep the executable read-only in both arms and refuse drift or a conventional mount."""
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            launcher = folder / "cohesive"
            launcher.write_text("validated")
            digest = tool_digest(folder)
            shared = cli_mounts("cohesive", folder, digest)
            self.assertEqual(shared, cli_mounts("cohesive-mcp", folder, digest))
            self.assertTrue(all(arg.endswith(":ro") for arg in shared[1::2]))
            with self.assertRaises(ValueError):
                cli_mounts("conventional", folder, digest)
            launcher.write_text("replaced")
            with self.assertRaises(ValueError):
                cli_mounts("cohesive", folder, digest)
            launcher.unlink()
            launcher.symlink_to(GUIDE)
            with self.assertRaises(ValueError):
                cli_mounts("cohesive", folder, tool_digest(folder))

    def test_exact_example(self):
        """Ambiguous or unfinished snippets must fail before dispatch."""
        guide = GUIDE.read_text()
        for language in ("xml", "csharp"):
            self.assertTrue(snippet(guide, language).strip())
            for bad in ("", guide + guide, "```" + language + "\npartial"):
                with self.assertRaises(ValueError):
                    snippet(bad, language)

    def test_listing_does_not_count(self):
        """Count a command returning the guide even when another command in the same call failed."""
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl.gz"
            with gzip.open(path, "wt") as stream:
                for output in (GUIDE.name, GUIDE.read_text()):
                    item = dict(type="commandExecution", aggregatedOutput=output, exitCode=1)
                    print(json.dumps(dict(method="item/completed", params=dict(item=item))), file=stream)
            self.assertEqual([2], list(guide_reads(path)))
            self.assertEqual([2], list(guide_reads(path, required=GUIDE.read_text())))
            self.assertEqual([], list(guide_reads(path, required=GUIDE.read_text() + "more")))
            with self.assertRaises(ValueError):
                list(guide_reads(path, required=""))

    def test_workspace_index_receipt(self):
        """Allow changed export counts, but exclude absent, partial or altered guidance."""
        from growth import received_index

        relation = dict(kind="relation-query", guidance="GroupBy", exportedCount=2, learnTopic="example")
        expected = [relation, dict(kind="transition", guidance="Assurance", exportedCount=12)]

        def response(first):
            """Build a workspace response after an independent model refresh."""
            return dict(result=dict(authoringCapabilities=[first, expected[1]]))

        self.assertTrue(received_index(response(relation | dict(exportedCount=3)), expected))
        self.assertFalse(received_index({}, expected))
        self.assertFalse(received_index(dict(result=dict(authoringCapabilities=[relation])), expected))
        for change in (dict(learnTopic="other"), dict(guidance="other"), dict(exportedCount=-1),
                       dict(exportedCount=True)):
            self.assertFalse(received_index(response(relation | change), expected))

    def test_boundaries(self):
        """Charge milestones at the next update and reject duplicate or impossible labels."""
        actions = [dict(type="commandExecution", line=n, characters=100, exitCode=int(n == 2),
                        failed=n == 2) for n in (1, 2, 3)]
        rows = [dict(actions=actions[:2], counted=300, elapsedMs=123),
                dict(actions=actions[2:], counted=480, elapsedMs=234)]
        review = dict(sdkCommands=[1], firstRun=2, firstPass=3)
        result = observations(rows, review, [1])
        self.assertEqual(100, result["sdkShellChars"])
        self.assertEqual(300, result["firstRun"]["counted"])
        self.assertEqual(234, result["firstPass"]["elapsedMs"])
        for bad in (dict(sdkCommands=[]), dict(sdkCommands=[1, 1]), dict(firstPass=2),
                    dict(firstRun=None), dict(firstRun=4), dict(firstRun=1)):
            with self.assertRaises(ValueError):
                observations(rows, review | bad, [1])

    def test_archived_pairs(self):
        """Require all eight frozen sessions to replay against their exact prepared inputs."""
        actual = report()
        self.assertEqual(8, len(actual["sessions"]))
        self.assertEqual(json.loads((PILOT / "report.json").read_bytes()), actual)


class CancellationDiscoveryTests(unittest.TestCase):
    """Check that a repeat preserves the author task and counts only observed discovery evidence."""

    def test_matched_inputs(self):
        """An SDK upgrade cannot silently change the application, fixture or control arm."""
        from growth import INTEGRATED, REPEAT, match_checkpoints

        for trial in (REPEAT, INTEGRATED):
            pins = json.loads((trial.root / "inputs.json").read_bytes())
            match_checkpoints(pins, trial)
            for stage in trial.stages:
                plan = pins["stages"][stage]
                for arm in plan["arms"].values():
                    source = arm["source"]
                    old = source["CONTRACT.md"]
                    source["CONTRACT.md"] = "changed"
                    with self.assertRaises(ValueError):
                        match_checkpoints(pins, trial)
                    source["CONTRACT.md"] = old
                digest = plan["packetSha256"]
                plan["packetSha256"] = "changed"
                with self.assertRaises(ValueError):
                    match_checkpoints(pins, trial)
                plan["packetSha256"] = digest

    def test_guide_evidence(self):
        """Listing a file or failing a topic lookup does not establish that guidance was returned."""
        from growth import discovery_evidence

        def event(kind, **details):
            """Represent a completed command or MCP request in the controller log."""
            return dict(method="item/completed", params=dict(item=dict(type=kind, **details)))

        events = [
            event("commandExecution", aggregatedOutput="postgres-transactions.md"),
            event("commandExecution", aggregatedOutput="# Atomic changes across mapped PostgreSQL rows"),
            event("mcpToolCall", status="failed", tool="learn", arguments={"topic": "wrong"}),
            event("mcpToolCall", status="completed", tool="learn", arguments={"topic": "machine-replay"}),
            event("mcpToolCall", status="completed", tool="check", arguments={"id": "example"}),
        ]
        evidence = discovery_evidence(events)
        self.assertEqual(evidence["packageGuides"], [2])
        self.assertEqual(evidence["mcpTopics"], [dict(line=4, topic="machine-replay")])
        self.assertEqual(evidence["scopedChecks"], [dict(line=5, id="example")])
