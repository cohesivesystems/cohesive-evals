"""Exercise the offline CLI and the matched, pre-dispatch and attrition boundaries."""

from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from cohesive_evals.campaign.__main__ import main, registration, scorecard
from cohesive_evals.campaign.admission import freeze, treatment
from cohesive_evals.campaign.chain import PARTS, by_depth, checkpoint, dispatch, fingerprint
from cohesive_evals.campaign.panel import check_attempt, check_release, compare, enroll, inspect_panel
from cohesive_evals.evidence import dump, sha
from cohesive_evals.evolution import index_graph, read

from tests.test_campaign_admission import example, receipt
from tests.test_campaign_chain import GRAPH, exercise, stop
from tests.test_campaign_quality import GRAPH as LOADS


class PanelTests(unittest.TestCase):
    """Exercise repeated matched blocks and real graph identities without contacting a model."""

    def setUp(self):
        """Use one temporary packet so that controlled differences have an obvious source."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.packet = self.root / "packet"
        self.packet.mkdir()
        self.plan, self.delivery = example(self.packet)

    def arms(self):
        """Freeze two synthetic registrations on the same nominal task."""
        control = dict(self.plan, arm="control", representation="standard")
        return [freeze(plan, self.packet) for plan in (control, self.plan)]

    def panel(self):
        """Pin tiny independent task bytes to the actual stage graphs in a temporary checkout."""
        repo = Path(__file__).resolve().parents[1]
        panel = read(repo / "benchmarks/reset-panel-v1.json")
        panel["inputs"] = {}
        for entry in panel["tracks"].values():
            graph = Path(entry["graph"])
            for name in (graph, graph.with_name("interaction-roles-v1.json")):
                (self.root / name.parent).mkdir(parents=True, exist_ok=True)
                shutil.copy(repo / name, self.root / name)
            for name in entry["tasks"].values():
                request = self.root / name
                request.parent.mkdir(parents=True, exist_ok=True)
                request.write_text("pinned requirement")
                panel["inputs"][name] = sha(request)
        path = self.root / "panel.json"
        dump(path, panel)
        return path, request

    def test_panel_replay_and_drift(self):
        """Keep a historical file change observable without pinning future release checkouts."""
        path, request = self.panel()
        checked = inspect_panel(path, self.root)
        self.assertEqual(checked["obligations"]["warehouse"], [4, 8, 11, 14, 17, 20])
        self.assertEqual(checked["obligations"]["loads"], [10, 19])
        request.write_text("revised")
        with self.assertRaisesRegex(ValueError, "Changed panel input"):
            inspect_panel(path, self.root)

    def test_release_checks_one_panel_snapshot(self):
        """Verify and bind the task to a single read, while still checking checkout drift."""
        path, request = self.panel()
        panel = read(path)
        track = panel["tracks"]["loads"]
        task = track["tasks"]["partial-delivery"]
        pins = dict(panel=fingerprint(panel), graph=track["graphSha256"], roles=track["roles"],
                    task=panel["inputs"][task])
        manifest = dict(plan=dict(track="loads", stage="partial-delivery", pins=pins))
        with patch("cohesive_evals.campaign.panel.read", wraps=read) as reader:
            check_release(manifest, path, self.root)
        self.assertEqual(sum(call.args[0] == path for call in reader.call_args_list), 1)
        request.write_text("changed")
        with self.assertRaisesRegex(ValueError, "Changed panel input"):
            check_release(manifest, path, self.root)

    def test_registration_versions_require_integers(self):
        """Booleans and floats cannot substitute for the outer or embedded version."""
        record = self.arms()[0]
        target = self.root / "envelope.json"
        for outer, inner in ((True, 1), (1.0, 1), (1, True), (1, 1.0)):
            value = dict(record, version=inner)
            dump(target, dict(version=outer, registration=value, sha256=fingerprint(value)))
            with self.subTest(outer=outer, inner=inner), self.assertRaises(ValueError):
                registration(target)

    def test_tampered_registration_envelope(self):
        """Enrollment never silently recomputes the purported preflight identity."""
        record = self.arms()[0]
        envelope = dict(version=1, registration=record, sha256=fingerprint(record))
        target = self.root / "envelope.json"
        dump(target, envelope)
        self.assertEqual(record, registration(target))
        record["plan"]["limits"]["seconds"] += 1
        dump(target, envelope)
        with self.assertRaisesRegex(ValueError, "envelope"):
            registration(target)
        del record["plan"]["preparation"]
        dump(target, dict(envelope, sha256=fingerprint(record)))
        with self.assertRaises((KeyError, ValueError)):
            registration(target)
        with self.assertRaises((KeyError, ValueError)):
            enroll([record, self.arms()[1]], 1, 12)

    def test_intentional_access_controls(self):
        """Unmatched tools or familiarity require specific, recorded reasons."""
        same = enroll(self.arms(), 2, 7)
        for field in ("tools", "semanticTools", "checks", "familiarityControl"):
            arms = self.arms()
            plan = arms[1]["plan"]
            if field == "familiarityControl":
                plan[field] = "prospective exposure"
            else:
                plan["access"][field].append("different")
            with self.assertRaisesRegex(ValueError, "unmatched controls"):
                enroll(arms, 2, 7)
            reason = {field: "registered intervention"}
            result = enroll(arms, 2, 7, differences=reason)
            self.assertEqual(result["differences"], reason)
            self.assertNotEqual(result["comparison"], same["comparison"])
            with self.assertRaisesRegex(ValueError, "unmatched controls"):
                enroll(self.arms(), 2, 7, differences=reason)

    def test_attempt_identity(self):
        """An identical packet on the same schedule does not license exchanging two receipts."""
        arms = self.arms()
        schedule = enroll(arms, 2, 7)
        first, second = [s for s in schedule["slots"] if s["arm"] == "control"]
        ticket = dict(version=1, slot=first["id"], schedule=fingerprint(schedule),
                      registration=first["registration"], attempt="run-one")
        check_attempt(schedule, ticket, arms[0], dict(ticket))
        for field, value in (("slot", second["id"]), ("attempt", "replacement"),
                             ("registration", fingerprint(arms[1])), ("schedule", fingerprint({}))):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "another"):
                check_attempt(schedule, ticket, arms[0], dict(ticket, **{field: value}))
        with self.assertRaisesRegex(ValueError, "schedule"):
            check_attempt(dict(schedule, slots=[second]), ticket, arms[0], ticket)

    def test_receipt_in_command_line(self):
        """Verify the independently retained ticket reaches both launch and effort validation."""
        panel_path, task = self.panel()
        for record in (self.delivery, self.plan):
            record["pins"].update(panel=fingerprint(read(panel_path)), task=sha(task), graph=sha(LOADS),
                                  roles=fingerprint(read(LOADS.parent / "interaction-roles-v1.json")))
        arms = self.arms()
        schedule = enroll(arms, 2, 7)
        slots = [item for item in schedule["slots"] if item["arm"] == "control"]
        pin = fingerprint(arms[0])
        ticket = dict(version=1, schedule=fingerprint(schedule), registration=pin,
                      slot=slots[0]["id"], attempt="trusted-first")
        inputs = dict(schedule=schedule, ticket=ticket, delivery=dict(self.delivery, **ticket),
                      envelope=dict(version=1, registration=arms[0], sha256=pin),
                      receipt=dict(receipt(), **ticket))
        for name, item in inputs.items():
            dump(self.root / name, item)
        args = ["campaign", "admit", self.root / "envelope", pin, self.packet, self.root / "delivery",
                "--schedule", self.root / "schedule", "--ticket", self.root / "ticket",
                "--receipt", self.root / "receipt", "--repo", self.root, "--panel", panel_path]
        with patch.object(sys, "argv", list(map(str, args))), redirect_stdout(io.StringIO()) as output:
            main()
            self.assertEqual(json.loads(output.getvalue())["effort"]["charged"], 1088)
            for field in ("receipt", "delivery"):
                dump(self.root / field, dict(inputs[field], slot=slots[1]["id"]))
                with self.assertRaisesRegex(ValueError, "another slot"):
                    main()
                dump(self.root / field, inputs[field])

    def test_rerun_keeps_the_same_templates_and_arm_order(self):
        """Allow only generation identity to change within a fixed trend."""
        first = enroll(self.arms(), 3, 12)
        self.plan["model"]["revision"] = "v2"
        later = enroll(self.arms(), 3, 12)
        self.assertNotEqual(first["cells"], later["cells"])
        self.assertEqual(first["comparison"], later["comparison"])
        self.assertEqual([s["arm"] for s in first["slots"]], [s["arm"] for s in later["slots"]])
        self.plan["access"]["maxBuilds"] += 1
        self.assertNotEqual(first["comparison"], enroll(self.arms(), 3, 12)["comparison"])
        self.plan["access"]["maxBuilds"] -= 1
        (self.packet / "Guide.md").write_text("# Updated treatment")
        self.assertNotEqual(first["comparison"], enroll(self.arms(), 3, 12)["comparison"])

    def test_matching_and_missing_pairs(self):
        """One scored loss, one unscored arm and one missing arm must remain distinct."""
        manifests = self.arms()
        panel = enroll(manifests, 3, 12)
        results = []
        for slot in panel["slots"]:
            if slot["arm"] == "cohesive" and slot["repeat"] == 2:
                continue
            strict = True if slot["arm"] == "control" else False if slot["repeat"] == 1 else None
            results.append(dict(id=slot["id"], registration=slot["registration"], strict=strict))
        delta = compare(panel, results, "control", "cohesive")
        self.assertEqual((delta["wins"], delta["losses"], delta["ties"]), (0, 1, 0))
        self.assertEqual((len(delta["missing"]), len(delta["unscored"])), (1, 1))
        self.assertEqual(delta["paired"]["rate"], 1/3)
        self.assertEqual(delta["scheduledDeltaBounds"], [-1, -1/3])
        self.assertEqual(delta["headroom"]["cohesive"]["rate"], 1)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare(panel, [*results, results[0]], "control", "cohesive")
        for key in ("fixture", "verifier", "controller", "graph", "roles", "task"):
            unmatched = deepcopy(manifests)
            unmatched[0]["plan"]["pins"][key] = fingerprint("changed")
            with self.assertRaisesRegex(ValueError, "Unmatched"):
                enroll(unmatched, 3, 12)

    def test_pre_dispatch_rejects_a_valid_but_unrelated_starter(self):
        """Even a newly registered packet must match the prior application and lockfiles."""
        inherited = self.root / "checkpoint"
        for part in PARTS:
            folder = inherited / part
            folder.mkdir(parents=True)
            if part == "application":
                shutil.copy(self.packet / "App.cs", folder)
            else:
                (folder / part).write_text("[]")
        shutil.copy(inherited / "locks/locks", self.packet)
        layout = dict(role="lock", delivery="read-only")
        self.plan["layout"]["locks"] = self.delivery["layout"]["locks"] = layout
        self.delivery["deliveredFiles"]["read-only"]["locks"] = sha(self.packet / "locks")
        panel_path, task = self.panel()
        pins = dict(panel=fingerprint(read(panel_path)), task=sha(task))
        for document in (self.plan, self.delivery):
            document["pins"].update(pins)
        parent = checkpoint(inherited)
        self.plan["pins"]["parent"] = self.delivery["pins"]["parent"] = parent
        self.plan["pins"]["graph"] = self.delivery["pins"]["graph"] = sha(LOADS)
        roles = read(LOADS.parent / "interaction-roles-v1.json")
        self.plan["pins"]["roles"] = self.delivery["pins"]["roles"] = fingerprint(roles)
        check = index_graph(read(LOADS))
        passed = dict(task="baseline", status="observed", output=parent,
                      outcomes=dict.fromkeys(check["baseline"], "pass"))
        run = dict(version=1, run="trial-1", lineage="chain-1", track="loads", condition="full",
                   graphSha256=sha(LOADS), steps=[passed])
        def issue():
            """Simulate an independent scheduler issuing a launch and a controller observing it."""
            arms = self.arms()
            schedule = enroll(arms, 1, 123)
            slot = next(s for s in schedule["slots"] if s["arm"] == "cohesive")
            ticket = dict(version=1, registration=slot["registration"], schedule=fingerprint(schedule),
                          slot=slot["id"], attempt="test-attempt")
            self.delivery.update(ticket)
            return arms[1], dict(schedule=schedule, ticket=ticket, repo=self.root, panel_path=panel_path)

        registration, release = issue()
        updated = dispatch(LOADS, run, inherited, registration, fingerprint(registration),
                           self.packet, self.delivery,
                           lambda task, root: (dict(task=task, status="startup"), None), **release)
        self.assertEqual(updated["steps"][-1]["registration"], fingerprint(registration))
        second = deepcopy(updated)
        second["run"] = "chain-2"
        second["steps"][-1]["treatment"] = fingerprint("new model")
        with self.assertRaisesRegex(ValueError, "Separate treatments"):
            by_depth(LOADS, [updated, second])
        path = self.root / "trial.json"
        dump(path, updated)
        scorecard(LOADS, [path], roles)
        roles["tasks"]["partial-delivery"]["interaction.capacity"] = "feature"
        with self.assertRaisesRegex(ValueError, "Changed registered"):
            scorecard(LOADS, [path], roles)
        wrong = deepcopy(registration)
        wrong["plan"]["pins"]["graph"] = fingerprint("another graph")
        with self.assertRaisesRegex(ValueError, "graph"):
            dispatch(LOADS, run, inherited, wrong, fingerprint(wrong),
                     self.packet, dict(self.delivery, pins=wrong["plan"]["pins"]), self.fail, **release)
        wrong = deepcopy(registration)
        wrong["plan"]["pins"]["roles"] = fingerprint(roles)
        with self.assertRaisesRegex(ValueError, "interaction mapping at launch"):
            dispatch(LOADS, run, inherited, wrong, fingerprint(wrong),
                     self.packet, dict(self.delivery, pins=wrong["plan"]["pins"]), self.fail, **release)
        self.delivery["pins"]["task"] = self.plan["pins"]["task"] = fingerprint("other request")
        unrelated, another = issue()
        with self.assertRaisesRegex(ValueError, "Changed task"):
            dispatch(LOADS, run, inherited, unrelated, fingerprint(unrelated),
                     self.packet, self.delivery, self.fail, **another)
        self.plan["pins"]["task"] = self.delivery["pins"]["task"] = pins["task"]
        (self.packet / "App.cs").write_text("class Replacement {}")
        self.delivery["deliveredFiles"]["workspace"]["App.cs"] = sha(self.packet / "App.cs")
        changed, release = issue()
        with self.assertRaisesRegex(ValueError, "Replaced inherited"):
            dispatch(LOADS, run, inherited, changed, fingerprint(changed),
                     self.packet, self.delivery, self.fail, **release)

    def test_conditions_ignore_carried_source_only(self):
        """Two trajectories can inherit different edits but cannot silently change guides."""
        initial = treatment(freeze(self.plan, self.packet))
        self.plan["lineage"] = "new-chain"
        self.plan["pins"]["parent"] = fingerprint("own source")
        (self.packet / "App.cs").write_text("class New {}")
        self.assertEqual(initial, treatment(freeze(self.plan, self.packet)))
        for key, value in [("access", {"maxBuilds": 3}), ("model", {"revision": "v2"}),
                           ("limits", {"seconds": 500})]:
            revised = deepcopy(self.plan)
            revised[key].update(value)
            self.assertNotEqual(initial, treatment(freeze(revised, self.packet)))
        (self.packet / "Guide.md").write_text("New material")
        self.assertNotEqual(initial, treatment(freeze(self.plan, self.packet)))

    def test_checked_in_inventory_and_denominators(self):
        """Check the twenty obligations at cutover and every explicit interaction mapping."""
        trials = [exercise(), stop("startup"), stop("unsupported")]
        paths = []
        for i, trial in enumerate(trials):
            path = self.root / f"run-{i}.json"
            dump(path, trial)
            paths.append(path)
        tags = read(GRAPH.parent / "interaction-roles-v1.json")
        report = scorecard(GRAPH, paths, tags)
        self.assertEqual(report["depth"][1]["quality"]["valid"], 2)
        self.assertEqual(report["depth"][-1]["credit"]["total"], 20)
        self.assertEqual(report["depth"][-1]["unbroken"], 0)
        tags["tasks"]["ranked"].pop("pick.refresh")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            scorecard(GRAPH, paths, tags)
        loads = read(LOADS.parent / "interaction-roles-v1.json")
        self.assertEqual(loads["graphSha256"], sha(LOADS))
        self.assertEqual(set(loads["tasks"]["partial-delivery"]), set(read(LOADS)["tasks"][1]["checks"]))
