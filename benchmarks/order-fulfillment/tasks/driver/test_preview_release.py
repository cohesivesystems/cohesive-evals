"""Check that the same partial-release sequence drives both runtimes."""
from contextlib import nullcontext
import unittest
from unittest.mock import patch

import grade_release as grader
from preview_release import NODE


class PreviewRuntimeTests(unittest.TestCase):
    """Exercise runtime selection without running a container or a provider."""

    def test_migrations_and_restarts(self):
        """Both passes must migrate and start the selected binary, even with incorrect responses."""
        for runtime in (NODE, grader.DOTNET):
            with self.subTest(runtime=runtime), patch.object(grader, "command") as command, \
                    patch.object(grader, "serve", return_value=nullcontext()) as serve, \
                    patch.object(grader, "http", return_value=(404, None)) as http:
                grade = grader.exercise("host", ["--upgrade"], runtime=runtime, serve=serve, http=http)
                self.assertEqual(command.call_count, 2)
                command.assert_called_with("host", *runtime.program, "--upgrade")
                self.assertEqual(serve.call_count, 2)
                serve.assert_called_with("host", runtime=runtime)
                self.assertEqual(grade["kind"], "behavioral")
                self.assertEqual(grade["failures"][0]["assertion"], "open-0")
                self.assertEqual(len(grade["passed"]) + len(grade["failures"]), 33)


class CampaignTests(unittest.TestCase):
    """Check the planned branches and independence of the three starting applications."""

    def test_campaign(self):
        """Every planned edge must match the graph and every stack must have a private reference."""
        import json
        from preview_release import CAMPAIGN, ROOT

        plan = json.loads((ROOT / "campaigns/multi-model-preview-01/campaign.json").read_text())
        graph = json.loads((ROOT / "sequences/graph-v1.json").read_text())
        parents = {task["id"]: task["parent"] for task in graph["tasks"]}
        for path in plan["paths"]:
            parent = "baseline"
            for task in path:
                self.assertEqual(parents[task], parent)
                parent = task
        conditions = json.loads(CAMPAIGN.read_text())["conditions"]
        for stack in conditions:
            self.assertIn({"condition": stack}, plan["arms"])
            source = ROOT / "conditions" / stack
            self.assertTrue((source / "package-lock.json").is_file())
            for module in (source / "src").rglob("*.ts"):
                self.assertNotIn("release-quantity", module.read_text())
            patch_file = ROOT / "tasks/partial-release/references" / stack / "solution.patch"
            self.assertTrue(patch_file.is_file())

    def test_common_typescript_inputs(self):
        """Prevent unrelated transport, data and worker changes from drifting across conditions."""
        import json
        from preview_release import CAMPAIGN, ROOT

        conditions = json.loads(CAMPAIGN.read_text())["conditions"]
        for relative in ("CONTRACT.md", "schemas.json", "src/catalog.ts", "src/fulfillment.ts",
                         "src/input.ts", "src/seed.ts"):
            with self.subTest(relative=relative):
                copies = {(ROOT / "conditions" / name / relative).read_bytes() for name in conditions}
                self.assertEqual(len(copies), 1)

    def test_gpt_rehearsal(self):
        """Reconcile the saved GPT usage and ensure every arm used the same task and database."""
        from author_typescript import ARMS, CALIBRATION, Meter, ROOT, read_json, seed_for, sha, token_updates

        root = ROOT / "campaigns/multi-model-preview-01/gpt-typescript-01"
        packets = set()
        for arm in ARMS:
            folder = root / arm
            dispatch = read_json(folder / "dispatch.json")
            self.assertEqual(dispatch["arm"], arm)
            self.assertEqual(dispatch["databaseSha256"], seed_for("conventional")[1])
            self.assertEqual(dispatch["tokens"], CALIBRATION.limit)
            packets.add((dispatch["packet"], dispatch["controller"], dispatch["model"],
                         dispatch["execServerSha256"], dispatch["tokenPolicy"], dispatch["seconds"]))
            meter = Meter(CALIBRATION)
            for update in token_updates(folder / "events.jsonl.gz"):
                meter.update(*update)
            session = read_json(folder / "session.json")
            self.assertEqual(meter.summary(), session["budget"])
            self.assertEqual(meter.usage, session["usage"])
            self.assertEqual(sha(folder / "database.dump"), read_json(folder / "checkpoint.json")["databaseSha256"])
        self.assertEqual(len(packets), 1)

    def test_continuation_evidence(self):
        """Replay patch ancestry and verify the two branches, database digests and metering."""
        import shutil
        import tempfile
        from pathlib import Path
        from author_typescript import ARMS, CALIBRATION, Meter, ROOT, read_json, sha, token_updates
        from continue_typescript import RUN, restore_patch

        for task in ("remainder", "ranked", "dispatch-view"):
            packets = set()
            for arm in ARMS:
                with self.subTest(task=task, arm=arm), tempfile.TemporaryDirectory() as tmp:
                    work = Path(tmp) / "work"
                    shutil.copytree(ROOT / "conditions" / arm, work,
                                    ignore=shutil.ignore_patterns("node_modules", "dist"))
                    parent = RUN / arm
                    restore_patch(work, parent)
                    if task == "ranked":
                        parent = RUN / "remainder" / arm
                        restore_patch(work, parent)
                    prior = RUN / "remainder" / arm / "input" if task == "dispatch-view" else parent
                    folder = RUN / task / arm
                    admitted = read_json(folder / "input/checkpoint.json")
                    self.assertEqual(admitted["parentPatchSha256"], sha(parent / "submission.patch"))
                    self.assertEqual(admitted["priorDatabaseSha256"], sha(prior / "database.dump"))
                    dispatch = read_json(folder / "dispatch.json")
                    self.assertEqual(dispatch["source"], admitted["source"])
                    self.assertEqual(dispatch["databaseSha256"], admitted["databaseSha256"])
                    self.assertEqual(dispatch["arm"], arm)
                    packets.add(tuple(dispatch[key] for key in ("packet", "controller", "model",
                                     "execServerSha256", "tokenPolicy", "tokens", "seconds")))
                    for snapshot in (folder, folder / "input"):
                        self.assertEqual(sha(snapshot / "database.dump"),
                                         read_json(snapshot / "checkpoint.json")["databaseSha256"])
                    restore_patch(work, folder)
                    meter = Meter(CALIBRATION)
                    for update in token_updates(folder / "events.jsonl.gz"):
                        meter.update(*update)
                    session = read_json(folder / "session.json")
                    self.assertEqual(meter.summary(), session["budget"])
                    self.assertEqual(meter.usage, session["usage"])
            self.assertEqual(len(packets), 1)
