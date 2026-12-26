"""Exercise the offline CLI and the matched, pre-dispatch and attrition boundaries."""

from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
import unittest

from cohesive_evals.campaign.__main__ import registration, scorecard
from cohesive_evals.campaign.admission import freeze, treatment
from cohesive_evals.campaign.chain import PARTS, by_depth, checkpoint, dispatch, fingerprint
from cohesive_evals.campaign.panel import compare, enroll, inspect_panel
from cohesive_evals.evidence import dump, sha
from cohesive_evals.evolution import index_graph, read

from tests.test_campaign_admission import example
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

    def test_panel_replay_and_drift(self):
        """Keep a historical file change observable without pinning future release checkouts."""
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
        checked = inspect_panel(path, self.root)
        self.assertEqual(checked["obligations"]["warehouse"], [4, 8, 11, 14, 17, 20])
        self.assertEqual(checked["obligations"]["loads"], [10, 19])
        request.write_text("revised")
        with self.assertRaisesRegex(ValueError, "Changed panel input"):
            inspect_panel(path, self.root)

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
        registration = freeze(self.plan, self.packet)
        updated = dispatch(LOADS, run, inherited, registration, fingerprint(registration),
                           self.packet, self.delivery,
                           lambda task, root: (dict(task=task, status="startup"), None))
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
                     self.packet, dict(self.delivery, pins=wrong["plan"]["pins"]), self.fail)
        wrong = deepcopy(registration)
        wrong["plan"]["pins"]["roles"] = fingerprint(roles)
        with self.assertRaisesRegex(ValueError, "interaction mapping at launch"):
            dispatch(LOADS, run, inherited, wrong, fingerprint(wrong),
                     self.packet, dict(self.delivery, pins=wrong["plan"]["pins"]), self.fail)
        (self.packet / "App.cs").write_text("class Replacement {}")
        changed = freeze(self.plan, self.packet)
        with self.assertRaisesRegex(ValueError, "Replaced inherited"):
            dispatch(LOADS, run, inherited, changed, fingerprint(changed),
                     self.packet, self.delivery, self.fail)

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
