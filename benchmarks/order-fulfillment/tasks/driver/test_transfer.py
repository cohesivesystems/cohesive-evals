"""Check the matched sequence, parent isolation and comparable effort metrics without model calls."""
import shutil
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from command_inputs import stage_compact
from transfer import (
    CALIBRATION,
    CANCELLATION,
    COMMANDS,
    MATCHED,
    PARENT,
    PLAN,
    RESTART,
    checkpoint,
    command_packet,
    digest,
    initial,
    read_json,
    record,
    request,
    schedule,
    sizes,
    verify_restart,
    workspace_base,
)


class TransferTests(unittest.TestCase):
    """Pin the experimental unit and protect its inherited application and data."""

    def test_design(self):
        """Each parent must precede all its descendants in one of 36 distinct trajectories."""
        plan = read_json(PLAN)
        rows = list(schedule(plan))
        self.assertEqual(len(rows), 144)
        self.assertEqual(rows, list(schedule(plan)))
        self.assertEqual(len({row["id"] for row in rows}), len(rows))
        counts = Counter((r["model"], r["arm"], r["task"]) for r in rows)
        self.assertEqual(set(counts.values()), {3})
        self.assertEqual(len(counts), 48)
        for start in range(0, len(rows), 4):
            cohort = rows[start:start+4]
            self.assertEqual(len({(r["model"], r["arm"], r["repeat"]) for r in cohort}), 1)
            self.assertEqual([r["task"] for r in cohort], list(PARENT))
        for task in plan["tasks"]:
            for node in (False, True):
                packet = CALIBRATION.prompt(request(task, node, plan))
                self.assertNotIn("100,000", packet)
                self.assertIn("60,000", packet)

    def test_commands(self):
        """Pin the crossed design, packet identity and within-task block balance."""
        plan = read_json(COMMANDS)
        rows = list(schedule(plan))
        self.assertEqual(len({r["id"] for r in rows}), 24)
        for task in ("partial-release", "remainder"):
            arms = [r["arm"] for r in rows if r["task"] == task]
            self.assertEqual(Counter(arms), dict.fromkeys(plan["arms"], 3))
            for index in range(4):
                self.assertEqual(len(set(arms[index::4])), 3)
            packets = {a: command_packet(task, a, plan) for a in plan["arms"]}
            self.assertEqual(packets["baseline"], request(task, False, read_json(MATCHED)))
            self.assertEqual(packets["baseline"], packets["fixture"])
            self.assertEqual(packets["both"], packets["map"])
            self.assertTrue(packets["map"].startswith(packets["baseline"] + "\nApplication map"))

    def test_cancellation(self):
        """Repeat exactly the prior cancellation blocks, packets and database on the new SDK."""
        prior = read_json(COMMANDS)
        current = read_json(CANCELLATION)
        expected = [row for row in schedule(prior) if row["task"] == "remainder"]
        self.assertEqual(len(expected), 12)
        self.assertEqual(list(schedule(current)), expected)
        self.assertNotEqual(current["sdk"], prior["sdk"])
        for key in ("images", "models", "execServer", "limit", "seconds", "accounting"):
            self.assertEqual(current[key], prior[key])
        self.assertEqual(current["independent"]["remainder"]["database"],
                         prior["independent"]["remainder"]["database"])
        for arm in current["arms"]:
            self.assertEqual(command_packet("remainder", arm, current),
                             command_packet("remainder", arm, prior))

    def test_default_fixture(self):
        """An ordinary starter includes the host and executable checks, without inherited answers."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            tests = Path("tests/Fulfillment.Tests")
            (source / tests).mkdir(parents=True)
            for name in ("Fulfillment.Tests.csproj", "packages.lock.json", "PriorAnswer.cs"):
                (source / tests / name).write_text(name)
            work = root / "starter"
            stage_compact(work, source, source, source)
            self.assertEqual({p.name for p in (work / tests).iterdir()},
                             {"Fulfillment.Tests.csproj", "packages.lock.json", "Program.cs",
                              "ApplicationProcess.cs", "SnapshotComparison.cs"})
            frozen = root / "historical"
            stage_compact(frozen, source, source, source, historical=True)
            self.assertFalse((frozen / tests / "SnapshotComparison.cs").exists())
            self.assertIn("TransitionAssurance.Prepare", (work / tests / "Program.cs").read_text())

    def test_matched(self):
        """Each stack occupies every block position once and receives the four original requests."""
        plan = read_json(MATCHED)
        self.assertEqual(plan["requests"], read_json(PLAN)["requests"])
        self.assertEqual(list(plan["models"]), ["codex"])
        rows = list(schedule(plan))
        self.assertEqual(len({r["id"] for r in rows}), 36)
        for index in range(3):
            self.assertEqual({r["arm"] for r in rows[index * 4::12]},
                             {"alchemy", "alchemy-native", "cohesive-compact"})
        for start in range(0, len(rows), 4):
            self.assertEqual([r["task"] for r in rows[start:start + 4]], list(PARENT))

    def test_shared_source(self):
        """The tools arm can never select another tree or start on an unpinned SDK."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / "dotnet/cohesive"
            shared.mkdir(parents=True)
            plan = {"sources": {"cohesive": digest(shared)}}
            for arm in ("cohesive", "cohesive-mcp"):
                self.assertEqual(initial(root, arm, plan), shared)
            (shared / "different.cs").touch()
            with self.assertRaises(ValueError):
                initial(root, "cohesive-mcp", plan)

    def test_qualified_starters(self):
        """Only the pinned initial source and warehouse may reach the first author."""
        from transfer import DOTNET, NODE, NODE_ARMS, sha

        for arm, runtime in (("alchemy-native", NODE), ("cohesive-compact", DOTNET)):
            with self.subTest(arm=arm), TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.assertEqual(arm in NODE_ARMS, runtime == NODE)
                inputs = root / ("initial-alchemy-native/inputs" if runtime == NODE else "dotnet") / arm
                inputs.mkdir(parents=True)
                (inputs / "source").write_text(arm)
                archive = root / "qualification" / arm / "starter.dump"
                archive.parent.mkdir(parents=True)
                archive.write_bytes(b"seed")
                plan = {"sources": {arm: digest(inputs)}, "starterDatabases": {arm: sha(archive)}}
                row = {"arm": arm, "task": "partial-release"}
                folder = root / "slot"
                folder.mkdir()
                checkpoint(root, row, plan, folder, root / "first", None, runtime)
                self.assertEqual((folder / "database.dump").read_bytes(), b"seed")
                self.assertEqual(digest(root / "first"), digest(inputs))
                archive.write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "Seed drift"):
                    checkpoint(root, row, plan, folder, root / "second", None, runtime)

    def test_alchemy_replay_inputs(self):
        """Reconstruct both locked trees and all four descendants without Docker or model access."""
        from participant import stage_native
        from qualify_transfer import CONDITIONS, apply_change, sha_request
        from transfer import NODE

        evidence = read_json(CONDITIONS.parent / "campaigns/alchemy-qualification-338/results.json")
        for arm in ("alchemy", "alchemy-native"):
            with self.subTest(arm=arm), TemporaryDirectory() as tmp:
                root = Path(tmp)
                starter = root / "starter"
                if arm == "alchemy-native":
                    stage_native(starter)
                else:
                    shutil.copytree(CONDITIONS / arm, starter, ignore=shutil.ignore_patterns("node_modules", "dist"))
                self.assertEqual(digest(starter), read_json(MATCHED)["sources"][arm])
                for task, parent in PARENT.items():
                    work = root / task
                    shutil.copytree(root / parent if parent else starter, work)
                    expected = evidence[arm][task]
                    self.assertEqual(expected["parent"], parent)
                    self.assertEqual(expected["request"], sha_request(task, NODE))
                    self.assertEqual(expected["reference"], apply_change(work, arm, task))
                    self.assertEqual(expected["source"], digest(work))
                    self.assertEqual(expected["lines"], sizes(work))
                if arm == "alchemy":
                    with self.assertRaisesRegex(ValueError, "Parent input mismatch"):
                        apply_change(root / "remainder", arm, "dispatch-view")

    def test_blocked_parent(self):
        """A failed release must never dispatch a descendant on repaired or unrelated data."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = list(schedule(read_json(PLAN)))[1]
            prior = root / "transfer" / row["id"].replace("remainder", "partial-release")
            prior.mkdir(parents=True)
            record(prior / "result.json", {"grade": "behavioral"})
            folder = root / "transfer" / row["id"] / "stage/evidence" / row["arm"]
            self.assertIsNone(checkpoint(root, row, {}, folder, None, None, None))

    def test_loc(self):
        """Separate test volume from application changes and exclude ordinary compiler output."""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("src/a.ts", "src/b.cs", "migration.sql", "tests/test.js", "dist/a.js",
                         "src/obj/a.cs", "node_modules/b.ts", "README.md"):
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("one\n  \ntwo\n")
            self.assertEqual(sizes(root), {"production": 6, "tests": 2})

    def test_report_incomplete(self):
        """A blocked child and a pending child never enter the effort denominator."""
        from transfer_report import summarize

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = read_json(PLAN)
            row = list(schedule(plan))[1]
            slot = root / "transfer" / row["id"]
            slot.mkdir(parents=True)
            record(slot / "result.json", dict(row, grade="blocked"))
            report = summarize(root, plan)
            self.assertEqual((report["planned"], report["resolved"]), (144, 1))
            self.assertEqual(report["grades"], {"blocked": 1})
            self.assertTrue(all(not group["attempts"] for group in report["groups"]))
            record(slot / "result.json", dict(row, model="other", grade="blocked"))
            with self.assertRaises(ValueError):
                summarize(root, plan)

    def test_restart_design(self):
        """Keep the original requests and budgets, admitting only three Codex trajectories per starter."""
        original = read_json(PLAN)
        plan = read_json(RESTART)
        for field in ("tasks", "requests", "limit", "seconds", "accounting", "execServer"):
            self.assertEqual(plan[field], original[field])
        self.assertEqual(plan["models"], {"codex": original["models"]["codex"]})
        self.assertEqual(plan["arms"], ["cohesive-machine", "cohesive", "cohesive-mcp"])
        self.assertEqual(len({r["id"] for r in schedule(plan)}), 36)
        self.assertNotEqual(plan["sources"]["cohesive"], plan["sources"]["cohesive-machine"])

    def test_workspace_pins(self):
        """Check tool and application identities and the snapshot-backed launch arguments."""
        from transfer import sha

        plan = read_json(RESTART)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in plan["workspace"]:
                (root / name).mkdir()
                plan["workspace"][name] = digest(root / name)
            for name in plan["sources"]:
                source = root / "dotnet" / name
                source.mkdir(parents=True)
                (source / "starter").write_text(name)
                plan["sources"][name] = digest(source)
            (root / "cohesive").write_text("cli")
            plan["launcher"] = sha(root / "cohesive")
            verify_restart(root, plan)
            manifest = read_json(workspace_base(root, root, plan))
            self.assertEqual(manifest["mcpServers"]["cohesive"]["args"][-1], "artifacts/development.json")
            (root / "server/changed").touch()
            with self.assertRaisesRegex(ValueError, "server"):
                verify_restart(root, plan)
