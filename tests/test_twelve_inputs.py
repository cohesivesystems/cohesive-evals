"""Validate the checked-in mixed-store reference schedule and its inputs without Docker."""
from hashlib import sha256
from importlib import import_module
from itertools import permutations
import json
import random
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha


ROOT = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view"
CASE = ROOT / "twelve"
CHECKS = list(import_module("relations.sequence.materialized-view.twelve.qualify").CHECKS)
HISTORY = read_json(CASE / "history.json")
AUTHOR_HISTORY = HISTORY["beforeReaders"]["inputs"] | HISTORY["beforeEvolutionReadback"]["inputs"]

# Runner in af2e1e4d before adding the adapter-only UTF-8 comparison.
ORIGINAL_STORE_REFRESH = "85642295850bbe716de1ee4e91673744595cdc0aca687896b7c3fa2e160eedd2"
# Runner in f8bea68 before support for the optimized SDK generation insert.
ORIGINAL_CLIENT_COSTS = "19509fced12e254dd4730b6bc08edd71bc89835200b3b085b4f54792da21b00c"


def fixed_baseline_inputs(paths):
    """Resolve the archived comparison runner used before the grouped storage flag."""
    runner = HISTORY["comparisonRunners"]["fixedBaseline"]["sha256"]
    return {path: runner if path == "compare.py" else grouped_input(path) for path in paths}


def grouped_input(path):
    """Use the frozen pre-scale scripts when verifying historical benchmark reports."""
    if path in HISTORY["grouped"]["inputs"]:
        return HISTORY["grouped"]["inputs"][path]
    return sha(CASE / path)


class TwelveInputTests(unittest.TestCase):
    """Guard reference and control coverage independently of reported pass flags."""

    def test_qualification(self):
        """Require both full schedules and exact failure points for each skipped delivery."""
        report = read_json(CASE / "qualified.json")
        self.assertTrue(report["passed"])
        cases = report["conditions"]["cases"]
        self.assertEqual(len(cases), 6)
        checks = CHECKS
        for arm in ("conventional", "cohesive"):
            self.assertEqual(cases[arm + "_reference"], {"passed": checks, "failed": None})
            for control, target in (("drop_type", "chain"), ("drop_move", "move")):
                record = cases[f"{arm}_{control}"]
                self.assertEqual(record["passed"], checks[:checks.index(target)])
                self.assertEqual(record["failed"], target)
                self.assertEqual(record["reason"], "affected roots")

    def test_inferred_bindings(self):
        """Require the same verdicts for the new constructor and both skipped deliveries."""
        report = read_json(CASE / "bindings.json")
        self.assertTrue(report["passed"])
        result = report["conditions"]
        self.assertEqual(result["revision"], "90250be98e70a41890aa8053db746890a80e493c")
        files = ("bindings.py", "bindings.cs", "compare.py", "qualified.json")
        self.assertEqual(result["inputs"], fixed_baseline_inputs(files))
        cases = read_json(CASE / "qualified.json")["conditions"]["cases"]
        self.assertEqual(result["cases"], {k: v for k, v in cases.items() if k.startswith("cohesive_")})

    def test_sources(self):
        """Require fresh qualification after edits to the contract, references or scorer."""
        sources = [ROOT / "qualify.py", CASE / "qualify.py", ROOT / "scorer/Probe.cs", ROOT / "LoadSearch.csproj", ROOT / "sdk/SHA256SUMS"]
        sources.append(CASE / "Contract.cs")
        for folder in ("references", "scorer"):
            sources.extend((CASE / folder).glob("*.cs"))
        sources.extend((ROOT / "locks").glob("*.json"))
        recorded = read_json(CASE / "qualified.json")["conditions"]["inputs"]
        self.assertEqual(recorded, {str(p.relative_to(ROOT)): sha(p) for p in sources})

    def test_allocation_profile(self):
        """Require intact inputs, verified layouts and complete, disjoint trace windows."""
        report = read_json(CASE / "allocations.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        comparison = read_json(CASE / "grouped-comparison.json")["conditions"]
        self.assertEqual(data["revisions"], comparison["revisions"])
        paths = ("allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj",
                 "compare.py", "benchmark/Program.cs", "qualified.json", "grouped-comparison.json")
        archived = HISTORY["scaleDiagnostic"]["inputs"]
        expected = {path: archived[path] if path in ("compare.py", "benchmark/Program.cs")
                    else sha(CASE / path) for path in paths}
        expected.update(HISTORY["scaleProfiler"]["inputs"])
        expected["allocations.py"] = HISTORY["allocationRunner"]["sha256"]
        self.assertEqual(data["inputs"], expected)
        self.check_allocation_windows(data, grouped=True)

    def test_scale_profile(self):
        """Check both 100K fixtures, operation windows and allocation accounting without timing gates."""
        self.check_scale_profile("scale-allocations.json", "source-allocations.json",
                                 HISTORY["beforeSnapshotReuse"]["inputs"])

    def test_snapshot_profile(self):
        """Check profiles for the SDK that reuses admitted snapshots."""
        self.check_scale_profile("snapshot-profile.json", "snapshot-comparison.json",
                                 HISTORY["beforeFieldStorage"]["inputs"])

    def test_field_profile(self):
        """Verify trace coverage and counters for the SDK using shared field storage."""
        self.check_scale_profile("field-profile.json", "field-comparison.json",
                                 HISTORY["beforeDirectRows"]["inputs"])

    def test_ordinal_profile(self):
        """Verify trace coverage and counters for direct reads of admitted scalar rows."""
        self.check_scale_profile("ordinal-profile.json", "ordinal-comparison.json",
                                 HISTORY["beforeCurrentProfile"]["inputs"])

    def test_current_profile(self):
        """Check the matched concurrency profile on the qualified reference SDK."""
        self.check_scale_profile("current-profile.json", "current-overlap.json",
                                 HISTORY["beforeChildProfile"]["inputs"])

    def test_child_profile(self):
        """Check coverage and counters for both SDKs in the child collection experiment."""
        self.check_scale_profile("child-profile.json", "child-positions.json",
                                 HISTORY["beforeSharedIndexProfile"]["inputs"])

    def test_shared_index_profile(self):
        """Check both SDK revisions and synchronous counters for identity index reuse."""
        self.check_scale_profile("shared-index-profile.json", "shared-index.json",
                                 HISTORY["beforeTypedPages"]["inputs"])

    def check_page_counters(self, report):
        """Verify page, source and collection coverage of disjoint intervals."""
        for run in report["conditions"]["runs"]:
            for sample in run["samples"]:
                phases = sample["phases"]
                roots = sample["roots"]
                pages = (roots + 49) // 50
                for name in ("setup", "evaluation", "dto"):
                    self.assertEqual(phases[name]["count"], pages)
                for name in ("bind", "attach"):
                    self.assertEqual(phases[name]["count"], pages * 11)
                self.assertEqual(phases["indexAndAdvance"]["count"], pages + roots)
                for name in ("parent", "validate"):
                    self.assertEqual(phases[name]["count"], roots)
                for name in ("children", "finish"):
                    self.assertEqual(phases[name]["count"], roots * 4)
                self.assertLessEqual(sum(p["bytes"] for p in phases.values()), sample["allocated"])

    def check_scale_profile(self, filename, comparison, archive):
        """Verify independent counters and trace windows for the matching qualified candidate."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / comparison)["conditions"]
        paired = comparison in ("child-positions.json", "shared-index.json")
        if paired:
            self.check_page_counters(report)
            self.assertEqual(data["revisions"], baseline["revisions"])
            first, second = "parent", "candidate"
        else:
            revision = baseline["revision"] if comparison == "current-overlap.json" else baseline["revisions"]["candidate"]
            self.assertEqual(data["revision"], revision)
            first, second = "conventional", "source"
        paths = ("allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj",
                 comparison, "indexed_sources.py", "reference_scale.py",
                 "Scale.cs", "ScaleCycles.cs", "compare.py", "qualified.json")
        if paired:
            paths += ("RebuildMeter.cs",)
        self.assertEqual(data["inputs"], {p: archive.get(p, sha(CASE / p)) for p in paths})
        self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                         [("flat", first), ("flat", second), ("skew", second), ("skew", first)])
        for run in data["runs"]:
            self.assertEqual(run["lost"], 0)
            busy = 200 if run["shape"] == "flat" else 4451
            samples = run["samples"]
            self.assertEqual([(s["mode"], s["roots"]) for s in samples],
                             [("rebuild", 100000)] + [("busy", busy)] * 3)
            self.assertEqual(set(run["operations"]), {"rebuild", "busy"})
            for sample, window in zip(samples, run["windows"], strict=True):
                self.assertGreater(sample["allocated"], 0)
                self.assertGreater(window, 0)
            for mode, groups in run["operations"].items():
                windows = [w for s, w in zip(samples, run["windows"], strict=True) if s["mode"] == mode]
                self.check_allocation_groups(groups, windows)

    def test_direct_projection(self):
        """Compare identical reads and v3 storage under the pinned direct projection change."""
        self.check_sdk_pair("projection", "461605371e3a97efc01042bb33986a7349f94876", repeat=True)

    def test_input_snapshots(self):
        """Require unchanged traffic and v3 storage in both arms when binding inputs."""
        self.check_sdk_pair("inputs", "6127d9aae3c9fdc4b24c6292e08aef74d29f36a4")

    def test_combined_sdk(self):
        """Verify the integrated revision, grouping opt-in and both workload sizes."""
        self.check_sdk_pair("combined", "bdad3ebdb23c3c612f9a26e6e828d73c7ef90177", grouped=True, repeat=True)
        self.check_sustained("combined", grouped=True)

    def test_storage_layout_on_one_revision(self):
        """Verify that only the grouped opt-in differs on the pinned integrated SDK."""
        revision = "bdad3ebdb23c3c612f9a26e6e828d73c7ef90177"
        self.check_short_series(["layout-comparison.json"], dict(parent=revision, candidate=revision),
                                {"compare.py": HISTORY["layoutRunner"]["sha256"]}, grouped=True)
        self.check_sustained("layout", grouped=True)
        timed = read_json(CASE / "layout-comparison.json")["conditions"]
        self.check_large_diagnostics("layout-diagnostics.json", timed, timed["inputs"])

    def test_single_owner_and_deferred_binding(self):
        """Verify ownership and evaluator changes against the prior single-key revision."""
        self.check_grouped_change("owners", "aec25cab6806347491498113c8ee864c04ef8495",
                                  "2236b0a0e8cec6a1a950cb9d6b0e492d5adbe99f")

    def test_child_assembly(self):
        """Verify compact child projections against the single-owner revision."""
        self.check_grouped_change("children", "2236b0a0e8cec6a1a950cb9d6b0e492d5adbe99f",
                                  "2b6b6696488c655adba93a7ed1782a7b8065c789")

    def test_source_routes(self):
        """Require qualified source lookups with the same affected pages and no dependency writes."""
        report = read_json(CASE / "source-routes.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        prior = read_json(CASE / "reference-scale.json")["conditions"]
        self.assertEqual(data["revision"], prior["revision"])
        paths = ("SourceRoutes.cs", "source_routes.py", "reference_scale.py", "reference-scale.json",
                 "scorer/Program.cs", "scorer/Schema.cs", "scale_cycles.py", "ScaleCycles.cs", "Scale.cs")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.assertEqual(data["cases"]["reference"], {"passed": CHECKS, "failed": None})
        for control, failure in (("drop-type", "chain"), ("drop-move", "move")):
            self.assertEqual(data["cases"][control]["failed"], failure)
        self.check_source_runs(data, prior, "cohesive", "direct")

    def test_indexed_sources(self):
        """Require both published SDK arms to pass the same controls and verified histories."""
        report = read_json(CASE / "indexed-sources.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["revision"], "2a5dbb0dc7247e0d0678fcffe60b700263e96e1f")
        paths = ("indexed_sources.py", "reference_scale.py", "scale_cycles.py", "ScaleCycles.cs",
                 "Scale.cs", "RebuildCosts.cs", "qualified.json", "compare.py", "child_latency.py",
                 "qualify.py", "typescript_compare.py")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs["indexed_sources.py"] = HISTORY["indexedRunner"]["sha256"]
        self.assertEqual(data["inputs"], inputs)
        qualified = read_json(CASE / "qualified.json")["conditions"]["cases"]
        reference = (CASE / "references/Cohesive.cs").read_text()
        for arm, opt_in in (("grouped", ""), ("source", ".UseSourceLookups()")):
            source = reference.replace(".Open(name, Plan,", ".GroupDependenciesByRoot()" + opt_in + ".Open(name, Plan,")
            self.assertEqual(data["bindings"][arm], sha256(source.encode()).hexdigest())
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(data["cases"][arm + "_" + mode], qualified["cohesive_" + mode])
        prior = read_json(CASE / "reference-scale.json")["conditions"]
        self.check_source_runs(data, prior, "grouped", "source")

    def test_source_allocations(self):
        """Require identical source bindings, controls, page sizes and writes on both SDK revisions."""
        self.check_source_pair("source-allocations.json", "2a5dbb0dc7247e0d0678fcffe60b700263e96e1f",
                               "4957bb8d945543cdc44f35df67062c8ef8f7f1dc",
                               HISTORY["beforeSnapshotReuse"]["inputs"]["indexed_sources.py"])

    def test_snapshot_comparison(self):
        """Verify matched builds before and after removing the per-row allocations."""
        self.check_source_pair("snapshot-comparison.json", "4957bb8d945543cdc44f35df67062c8ef8f7f1dc",
                               "b88450e3412f005d3468c81f1e5852b2b2f06f3d", sha(CASE / "indexed_sources.py"))

    def test_field_comparison(self):
        """Require the same Load Search binding and workload on both sides of field packing."""
        self.check_source_pair("field-comparison.json", "b88450e3412f005d3468c81f1e5852b2b2f06f3d",
                               "186fd716f64f0d31e0d92abdde74b7bbdf38de50", sha(CASE / "indexed_sources.py"))

    def test_ordinal_comparison(self):
        """Check the matched workload before and after removing per-row field views."""
        self.check_source_pair("ordinal-comparison.json", "186fd716f64f0d31e0d92abdde74b7bbdf38de50",
                               "09d43c18f17364e08186902814db19961992dc80", sha(CASE / "indexed_sources.py"))

    def check_source_pair(self, filename, parent, candidate, runner):
        """Require both SDK versions to match the previously qualified source lookup binding."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "indexed-sources.json")["conditions"]
        self.assertEqual(data["revisions"], dict(parent=parent, candidate=candidate))
        inputs = {p: sha(CASE / p) for p in baseline["inputs"]}
        inputs["indexed_sources.py"] = runner
        self.assertEqual(data["inputs"], inputs)
        for arm in ("parent", "candidate"):
            self.assertEqual(data["bindings"][arm], baseline["bindings"]["source"])
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(data["cases"][arm + "_" + mode], baseline["cases"]["source_" + mode])
        prior = read_json(CASE / "reference-scale.json")["conditions"]
        self.check_source_runs(data, prior, "parent", "candidate", both_direct=True)

    def test_source_allocations_flat_repeat(self):
        """Check that the follow-up used the same database images, query dictionary and flat schedule."""
        self.check_flat_repeat("source-allocations.json", "source-allocations-flat.json")

    def test_snapshot_flat_repeat(self):
        """Require the repeat of the snapshot comparison to preserve the verified flat schedule."""
        self.check_flat_repeat("snapshot-comparison.json", "snapshot-flat.json")

    def test_ordinal_flat_repeat(self):
        """Match the direct row repeat to the original workload and SQL dictionary."""
        self.check_flat_repeat("ordinal-comparison.json", "ordinal-flat.json")

    def test_ordinal_latency(self):
        """Verify phase accounting, process order and the full flat workload without time gates."""
        report = read_json(CASE / "ordinal-latency.json")
        original = read_json(CASE / "ordinal-comparison.json")
        data = report["conditions"]
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], original["postgresImageId"])
        for key in ("mongoImageId", "revisions", "dotnet"):
            self.assertEqual(data[key], original["conditions"][key])
        inputs = ("ordinal-comparison.json", "ordinal_latency.py", "PageLatency.cs")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in inputs})
        histories = [1, 1, 5, 5, 1, 1]
        self.assertEqual(data["histories"], histories)
        arms = ("parent", "candidate")
        expected = [(i, cycle, arm) for i, builds in enumerate(histories)
                    for cycle in range(-builds, 36)
                    for arm in (arms if (i + cycle + builds) % 2 == 0 else arms[::-1])]
        self.assertEqual([(r["pair"], r["cycle"], r["arm"]) for r in data["runs"]], expected)
        self.check_flat_phases(data, original)

    def test_provider_batches(self):
        """Check the three binding variants, complete permutations and separate driver probes."""
        report = read_json(CASE / "provider-batches.json")
        original = read_json(CASE / "ordinal-comparison.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], original["postgresImageId"])
        data = report["conditions"]
        prior = original["conditions"]
        for key in ("mongoImageId", "dotnet"):
            self.assertEqual(data[key], prior[key])
        self.assertEqual(data["revisions"], dict(parent=prior["revisions"]["candidate"],
                                                candidate="0e36a285babc18c475095422125cfccd0816e829"))
        binding = prior["bindings"]["candidate"]
        self.assertEqual(data["bindings"], dict(parent=binding, candidate=binding,
                         overlap="85ebd6bdad4e72471829cab045eb2081163ead9786c079d111ad79b6788c03df"))
        paths = set(prior["inputs"]) | {"provider_batches.py", "ordinal_latency.py", "persistence.py",
                                       "PageLatency.cs"}
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        arms = ("parent", "candidate", "overlap")
        for arm in arms:
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(data["cases"][arm + "_" + mode], prior["cases"]["candidate_" + mode])
        self.check_flat_phases(data, original)
        runs = data["runs"]
        self.assertEqual([(r["trial"], r["cycle"]) for r in runs],
                         [(i, cycle) for i in range(3) for cycle in range(-1, 31) for _ in arms])
        for trial in range(3):
            steps = [r for r in runs if r["trial"] == trial]
            for start in range(0, 30, 6):
                orders = [tuple(r["arm"] for r in steps if r["cycle"] == cycle)
                          for cycle in range(start, start + 6)]
                self.assertCountEqual(orders, permutations(arms))
            for cycle in (-1, 30):
                self.assertCountEqual([r["arm"] for r in steps if r["cycle"] == cycle], arms)
            for step in steps:
                for sample in step["samples"]:
                    self.assertEqual(sample["driver"] is not None, step["cycle"] == 30)
            probes = {r["arm"]: r["samples"] for r in steps if r["cycle"] == 30}
            for parent, candidate, overlap in zip(*(probes[a] for a in arms), strict=True):
                before = parent["driver"]
                after = candidate["driver"]
                self.assertEqual(after, overlap["driver"])
                self.assertEqual(after["commands"] + after["batches"] + 1,
                                 before["commands"] + before["batches"])
                self.assertEqual(after["commands"] + after["batched"], before["commands"] + before["batched"])
                self.assertEqual(after["finds"], before["finds"])
                self.assertEqual(after["finds"], 3 * candidate["pages"])
                self.assertEqual((before["more"], after["more"]), (0, 0))

    def check_flat_phases(self, data, original):
        """Verify flat writes, SQL volume and complete nonoverlapping phase accounting."""
        changes = [("move", 1), ("vacated", 199), ("joined", 201), ("move", 1),
                   ("restored", 200), ("middle", 200), ("busy", 200)]
        baseline = next(r for r in original["conditions"]["runs"]
                        if r["shape"] == "flat" and r["step"] == 5 and r["arm"] == "parent")
        calls = [sum(cost["calls"] for cost in sample["costs"]) for sample in baseline["samples"]]
        for run in data["runs"]:
            rebuild = run["cycle"] < 0
            if not rebuild:
                self.assertEqual([s["calls"] for s in run["samples"]], calls)
            self.assertEqual([(s["mode"], s["roots"]) for s in run["samples"]],
                             [("rebuild", 100000)] if rebuild else changes)
            for sample in run["samples"]:
                self.assertEqual(sample["pages"], (sample["roots"] + 49) // 50)
                phases = ["control", "binding", "providers", "projection", "dto", "pack", "persist"]
                if not rebuild:
                    phases.extend(["reverse", "rootRead"])
                for key in phases + ["ms", "allocated", "execMs", "calls"]:
                    self.assertGreater(sample[key], 0)
                for key in ("planMs", "pauseMs", "jitMs"):
                    self.assertGreaterEqual(sample[key], 0)
                self.assertAlmostEqual(sum(sample[k] for k in phases), sample["ms"], delta=1)

    def check_flat_repeat(self, comparison, filename):
        """Resolve the repeat's SQL statement IDs against its original benchmark."""
        original = read_json(CASE / comparison)
        repeat = read_json(CASE / filename)
        self.assertTrue(repeat["passed"])
        self.assertEqual(repeat["postgresImageId"], original["postgresImageId"])
        data = repeat["conditions"]
        self.assertEqual(data["original"], sha(CASE / comparison))
        self.assertEqual(data["mongoImageId"], original["conditions"]["mongoImageId"])
        prior = read_json(CASE / "reference-scale.json")["conditions"]
        flat = [s for s in prior["runs"] if s["shape"] == "flat"]
        self.check_source_runs(dict(data, statements=original["conditions"]["statements"]),
                               dict(runs=flat), "parent", "candidate", both_direct=True)

    def check_source_runs(self, data, prior, first, second, *, both_direct=False):
        """Check matched pages, document writes and physical routing against the frozen workload."""
        labels = {"conventional": first, "cohesive": second}
        for step, baseline in zip(data["runs"], prior["runs"], strict=True):
            self.assertEqual((step["shape"], step["step"], step["arm"]),
                             (baseline["shape"], baseline["step"], labels[baseline["arm"]]))
            for sample, expected in zip(step["samples"], baseline["samples"], strict=True):
                roots = sample["roots"]
                self.assertEqual((sample["mode"], roots), (expected["mode"], expected["roots"]))
                self.assertGreater(sample["ms"], 0)
                self.assertGreater(sample["allocated"], 0)
                if not both_direct and step["arm"] == first:
                    arm = "conventional" if first == "conventional" else "cohesive"
                    self.check_reference_statements(sample, arm, data["statements"])
                    continue
                costs = [(data["statements"][c["statement"]], c) for c in sample["costs"]]
                self.assertFalse(any("cohesive_root_dependencies" in sql for sql, _ in costs))
                pages = (roots + 49) // 50
                writes = [c for sql, c in costs if "cohesive_root_documents" in sql]
                self.assertEqual([(c["calls"], c["rows"]) for c in writes], [(pages, roots)])
                reverse = [(sql, c) for sql, c in costs if sql.startswith("select distinct r.")]
                if sample["mode"] == "rebuild":
                    self.assertEqual(reverse, [])
                else:
                    (sql, lookup), = reverse
                    self.assertEqual("facility_id" in sql, sample["mode"] != "move")
                    self.assertEqual((lookup["calls"], lookup["rows"]), (pages + 1, roots))

    def test_source_seek(self):
        """Check both arms against the independently verified skew schedule and page counts."""
        report = read_json(CASE / "source-seek.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        prior = read_json(CASE / "source-routes.json")["conditions"]
        self.assertEqual(data["cases"], prior["cases"])
        self.assertEqual(data["revision"], prior["revision"])
        paths = ("source_seek.py", "source-routes.json", "delayed-owner.json", "source_routes.py", "SourceRoutes.cs")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        expected = [s for s in prior["runs"] if s["arm"] == "direct" and s["shape"] == "skew"
                    and (s["step"] == 0 or s["step"] >= 5)]
        schedule = [(i, arm) for i in range(13) for arm in
                    (("grouped", "seek") if i % 2 == 0 else ("seek", "grouped"))]
        self.assertEqual([(s["step"], s["arm"]) for s in data["runs"]], schedule)
        for step in data["runs"]:
            for sample, baseline in zip(step["samples"], expected[step["step"]]["samples"], strict=True):
                roots = sample["roots"]
                self.assertEqual((sample["mode"], roots), (baseline["mode"], baseline["roots"]))
                if step["arm"] == "grouped":
                    self.check_reference_statements(sample, "cohesive", data["statements"])
                    continue
                costs = [(data["statements"][c["statement"]], c) for c in sample["costs"]]
                self.assertFalse(any("cohesive_root_dependencies" in sql for sql, _ in costs))
                if sample["mode"] == "busy":
                    (sql, lookup), = [(sql, c) for sql, c in costs if "facility_id" in sql and "distinct" in sql]
                    self.assertEqual(sql, read_json(CASE / "delayed-owner.json")["conditions"]["plans"]["bothScalar"]["sql"])
                    self.assertEqual((lookup["calls"], lookup["rows"]), (91, 4451))

    def test_delayed_owner(self):
        """Distinguish published from current owners and require convergence after delayed delivery."""
        report = read_json(CASE / "delayed-owner.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["build"], sha(CASE / "source-routes.json"))
        paths = ("DelayedOwner.cs", "delayed_owner.py", "SourcePages.sql")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        for arm in ("cohesive", "direct"):
            for mode in ("move", "delete"):
                observations = data["cases"][arm + mode]
                moved = mode == "move"
                direct = arm == "direct"
                current = ["Z"] if moved else []
                self.assertEqual(observations["early"], dict(writes=current if direct else ["A"],
                                                             oldHasStop=direct, newHasPier=direct and moved))
                self.assertEqual(observations["settled"], dict(writes=["A"] + current,
                                                               oldHasStop=False, newHasPier=moved))
        self.assertEqual(set(data["plans"]), {"rootArray", "rootScalar", "ownerArray", "ownerScalar",
                                              "bothArray", "bothScalar"})
        for variant in data["plans"].values():
            self.assertEqual(len(variant["rounds"]), 6)
            for result in variant["rounds"]:
                self.assertEqual((result["matched"], result["calls"], result["roots"]), (True, 91, 4451))
            for cursor, plan in variant["plans"].items():
                self.assertEqual(plan["Plan"]["Actual Rows"], 0 if cursor == "100000" else 50)

    def test_child_positions(self):
        """Require matched SDK verdicts, root schedules and indexed reads on both distributions."""
        parent = "9ddf7b9186425ab3d9f62b87fc2efb734adcfe3f"
        candidate = "4ad5419f59a39910a77c4712d323e3ee30180e28"
        self.check_current_pair("child-positions.json", parent, candidate)
        self.check_current_pair("child-positions-reverse.json", candidate, parent)
        self.check_current_pair("child-positions-repeat.json", parent, candidate)

    def test_shared_index(self):
        """Check identity index reuse against merged main in both execution orders."""
        parent = "960b5ac836d799e52afcad9d15b675078ae42cac"
        candidate = "7fd2cb7a56995b56e4c6e49abe735d29c9d2ae35"
        self.check_current_pair("shared-index.json", parent, candidate)
        self.check_current_pair("shared-index-reverse.json", candidate, parent)

    def test_typed_pages(self):
        """Require the opt-in typed SDK to handle the same workload in both positions."""
        main = "dbac5913a3d799f7f3c6e7d19c5df90917c71012"
        probe = "79e17f542067e98a0bb12383618e813cef78cb3f"
        self.check_current_pair("typed-pages.json", main, probe, typed_arm="candidate")
        self.check_current_pair("typed-pages-reverse.json", probe, main, typed_arm="parent")

    def test_immutable_pages(self):
        """Require direct execution on every timed snapshot page, in both SDK orders."""
        main = "dbac5913a3d799f7f3c6e7d19c5df90917c71012"
        snapshot = "5b5033c00766788f54f8c92de912647528fd3ab6"
        self.check_current_pair("immutable-pages.json", main, snapshot, typed_arm="candidate", direct=True)
        self.check_current_pair("immutable-pages-reverse.json", snapshot, main, typed_arm="parent", direct=True)

    def test_spin_comparison(self):
        """Require balanced replacement orders and identical SQL traffic under both spin settings."""
        report = read_json(CASE / "spin-comparison.json")
        inputs = {p: sha(CASE / p) for p in ("page-positions.json", "current-overlap.json")}
        inputs.update(HISTORY["beforeLinuxSpin"]["inputs"])
        self.assertEqual(report["conditions"]["inputs"], inputs)
        self.check_spin_schedule(report)

    def test_linux_phases(self):
        """Reconcile continuous clocks, exact page counts and SQL traffic against zero-spin controls."""
        source = read_json(CASE / "linux-spin.json")
        baseline = source["conditions"]

        paths = ("linux_phases.py", "LinuxPhases.cs", "linux_spin.py", "linux-spin.json", "current-overlap.json")
        arms = ("conventionalzero", "cohesivezero", "conventionalmeter", "cohesivemeter")
        orders = [arms, (arms[0], arms[1], arms[3], arms[2]), (arms[1], arms[2], arms[0], arms[3]),
                  (arms[2], arms[3], arms[1], arms[0]), (arms[3], arms[0], arms[2], arms[1])]
        for reverse, filename in enumerate(("linux-phases.json", "linux-phases-reverse.json")):
            report = read_json(CASE / filename)
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], source["postgresImageId"])
            data = report["conditions"]
            for key in ("linuxImageId", "mongoImageId", "revision"):
                self.assertEqual(data[key], baseline[key])
            self.assertIs(data["reverse"], bool(reverse))
            inputs = {p: sha(CASE / p) for p in paths}
            if not reverse:
                inputs.update(HISTORY["beforeRetirementProbe"]["inputs"])
            self.assertEqual(data["inputs"], inputs)
            runs = data["runs"]
            self.assertEqual([(r["step"], r["arm"]) for r in runs],
                             [(step, arm) for step, order in enumerate(orders)
                              for arm in (reversed(order) if reverse else order)])
            self.check_phase_samples(runs, baseline)

    def test_page_bytes(self):
        """Verify the independent operation schedule and per-page meter coverage without timing thresholds."""
        report = read_json(CASE / "page-bytes.json")
        self.assertTrue(report["passed"])
        prior = read_json(CASE / "retirement-allocations.json")
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], prior["conditions"][key])
        paths = ("page_bytes.py", "LinuxPhases.cs", "linux_phases.py", "retirement-allocations.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        schedule = [(r["arm"], r) for r in prior["conditions"]["runs"]]
        schedule.extend(("sized", r) for r in prior["conditions"]["runs"] if r["arm"] == "compiled")
        for run, (arm, previous) in zip(data["runs"], schedule, strict=True):
            self.assertEqual((run["arm"], run["shape"]), (arm, previous["shape"]))
            for s, old in zip(run["samples"], previous["samples"], strict=True):
                self.assertEqual((s["mode"], s["roots"]), (old["mode"], old["roots"]))
                phases = s["phases"]
                pages = (s["roots"] + 49) // 50
                for phase in ("source", "projection", "pack", "write", "control"):
                    self.assertGreater(phases[phase]["calls"], 0)
                if arm != "conventional":
                    for phase in ("attach", "identitySet", "placement"):
                        self.assertEqual(phases[phase]["calls"], pages * 11)
                    self.assertEqual(phases["snapshots"]["calls"], pages * 22)
                    self.assertEqual(phases["grouping"]["calls"], pages)
                for counter in phases.values():
                    self.assertGreaterEqual(counter["bytes"], 0)

    def test_retirement_allocations(self):
        """Match every trace window to the untraced roots and reconcile site groups with sampled bytes."""
        report = read_json(CASE / "retirement-allocations.json")
        self.assertTrue(report["passed"])
        prior = read_json(CASE / "retirement.json")
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        baseline = prior["conditions"]
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], baseline[key])
        paths = ("retirement_allocations.py", "retirement.json", "allocations.py", "allocations/Program.cs",
                 "allocations/Allocations.csproj", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.assertEqual(data["hosts"]["conventional"]["references/Conventional.cs"],
                         read_json(CASE / "current-overlap.json")["conditions"]["conventional"])
        binding = (CASE / "references/current/Cohesive.cs").read_bytes().replace(
            b".UseSourceLookups()", b".UseSourceLookups(separateDocuments: true)")
        self.assertEqual(data["hosts"]["compiled"]["references/Cohesive.cs"], sha256(binding).hexdigest())
        self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                         [("flat", "conventional"), ("flat", "compiled"),
                          ("skew", "compiled"), ("skew", "conventional")])
        self.check_trace_operations(data, baseline)

    def test_binding_bytes(self):
        """Check synchronous scopes and EventPipe evidence against the published UTF-8 workload."""
        prior = read_json(CASE / "utf8-refresh.json")
        baseline = prior["conditions"]
        paths = ("binding_bytes.py", "BindingBytes.cs", "retirement_allocations.py", "allocations.py",
                 "allocations/Program.cs", "allocations/Allocations.csproj", "linux_spin.py", "client_costs.py",
                 "retirement.json", "retirement-allocations.json", "utf8-refresh.json", "indexed_sources.py")
        for sort, suffix in ((False, ""), (True, "-sorted")):
            report = read_json(CASE / f"binding-bytes{suffix}.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            self.assertIs(data["sort"], sort)
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            for key in ("revision", "linuxImageId", "mongoImageId"):
                self.assertEqual(data[key], baseline[key])
            original = baseline["hosts"]["compiled"]
            self.assertEqual(set(data["hosts"]), set(original))
            changed = {name for name, digest in data["hosts"].items() if digest != original[name]}
            self.assertEqual(changed, {"LoadSearch.dll", "Cohesive.Relations.dll"})
            self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                             [("flat", "compiled"), ("skew", "compiled")])
            self.check_trace_operations(data, baseline)
            for run in data["runs"]:
                for sample in run["samples"]:
                    self.check_binding_regions(sample)

    def check_binding_regions(self, sample):
        """Verify page, branch and record multiplicities and containment of nested counters."""
        regions = sample["regions"]
        roots = sample["roots"]
        pages = (roots + 49) // 50
        for name in ("roots", "setup", "validation", "grouping", "indexes", "scratch", "projection"):
            self.assertEqual(regions[name]["calls"], pages)
        self.assertEqual(regions["ready"]["calls"], 2 * pages)
        for name in ("prepare", "admission", "identitySet", "attach", "owners"):
            self.assertEqual(regions[name]["calls"], 11 * pages)
        for name in ("requests", "capacity"):
            self.assertEqual(regions[name]["calls"], 7 * pages)
        self.assertEqual(regions["rootRecords"]["calls"], roots)
        self.assertEqual(regions["childRecords"]["calls"], 8 * roots)
        self.assertEqual(regions["arrays"]["calls"], 4 * roots)
        self.assertGreaterEqual(regions["scalarRows"]["calls"], 9 * roots)
        for parent, children in (("ready", ["prepare"]), ("prepare", ["requests"]),
                                 ("requests", ["capacity"]), ("attach", ["owners"]),
                                 ("admission", ["identitySet"]),
                                 ("projection", ["rootRecords", "arrays", "childRecords", "indexes", "grouping", "scratch"])):
            self.assertGreaterEqual(regions[parent]["bytes"], sum(regions[c]["bytes"] for c in children))
        top = ("roots", "setup", "ready", "admission", "attach", "validation", "projection")
        self.assertLessEqual(sum(regions[k]["bytes"] for k in top), sample["allocated"])

    def test_document_trace(self):
        """Match serialization traces to the verified skewed schedule and both transport modes."""
        report = read_json(CASE / "document-trace.json")
        prior = read_json(CASE / "document-allocations.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        baseline = prior["conditions"]
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], baseline[key])
        self.assertEqual(data["hosts"], baseline["hosts"]["compiled"])
        paths = ("document_trace.py", "retirement_allocations.py", "allocations.py", "allocations/Program.cs",
                 "allocations/Allocations.csproj", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                         [("skew", "cohesive"), ("skew", "compiled")])
        self.check_trace_operations(data, baseline)
        for run in data["runs"]:
            self.assertIn("Document batch", {g["group"] for g in run["operations"]["rebuild"]})
            for sample in run["samples"]:
                self.assertEqual(sample["packing"]["Utf8"], run["arm"] == "compiled")
                self.assertEqual(sample["packing"]["Rows"], sample["roots"])

    def check_trace_operations(self, data, baseline):
        """Reconcile sampled bytes to the same three publications and twelve cycles."""
        for run in data["runs"]:
            self.assertEqual(run["lost"], 0)
            expected = [s for r in baseline["runs"] if r["shape"] == run["shape"] and r["arm"] == run["arm"]
                        and r["step"] not in (3, 4) for s in r["samples"]]
            phases = ["warmup", "rebuild", "rebuild"] + ["warmup"] * 7
            phases += ["move", "facility", "facility", "move", "facility", "facility", "busy"] * 11
            for sample, old, phase in zip(run["samples"], expected, phases, strict=True):
                self.assertEqual((sample["mode"], sample["roots"], sample["phase"]),
                                 (old["mode"], old["roots"], phase))
                self.assertGreater(sample["allocated"], 0)
                self.assertGreater(sample["sampled"], 0)
            self.assertEqual(set(run["operations"]), {"rebuild", "move", "facility", "busy"})
            for phase, groups in run["operations"].items():
                samples = [s for s in run["samples"] if s["phase"] == phase]
                self.check_allocation_groups(groups, [s["sampled"] for s in samples])

    def test_competing_writers(self):
        """Check stream balance, per-writer sequencing, gate counts and binary provenance."""
        report = read_json(CASE / "writer-moves.json")
        self.assertTrue(report["passed"])
        prior = read_json(CASE / "batch-moves.json")
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        paths = ("writer_moves.py", "WriterMoves.cs", "batch_moves.py", "BatchMoves.cs", "owner-start.json",
                 "optimized-pages.json", "retirement-allocations.json", "client_costs.py", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        original = prior["conditions"]["host"]
        self.assertEqual(data["host"], original | {"LoadSearch.dll": data["host"]["LoadSearch.dll"]})
        self.assertNotEqual(data["host"]["LoadSearch.dll"], original["LoadSearch.dll"])
        order = [(w, mode, None) for w in (1, 2, 4) for mode in ("unique", "repeat", "fold")]
        self.check_writer_streams(data, order)

    def test_batch_lookup(self):
        """Require the expected binary change, balanced streams and non-overlapping group timings."""
        report = read_json(CASE / "batch-lookup.json")
        prior = read_json(CASE / "batch-sizes.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        paths = ("batch_lookup.py", "batch-sizes.json", "sdk-batches.json", "optimized-pages.json",
                 "indexed_sources.py", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.assertNotEqual(data["adapter"], prior["conditions"]["hosts"]["compiled"]["Cohesive.Adapters.Postgres.dll"])
        self.assertEqual(data["length"], 3840)
        self.assertEqual([(r["shape"], r["reverse"]) for r in data["runs"]],
                         [(shape, reverse) for shape in ("flat", "skew") for reverse in (False, True)])
        sizes = [16, 24, 32, 40, 48, 64]
        for run in data["runs"]:
            order = sizes[::-1] if run["reverse"] else sizes
            self.assertEqual([(s["size"], s["perRoot"], s["direction"]) for s in run["streams"]],
                             [(size, per, d) for size in order for per in (1, 2) for d in ("out", "back")])
            for stream in run["streams"]:
                self.assertEqual(set(stream["samples"]), {"conventional", "compiled", "direct"})
                for sample in stream["samples"].values():
                    self.assertEqual(len(sample["starts"]), 3840 // stream["size"])
                    self.assertGreater(sample["allocated"], 0)
                    previous = 0
                    for start, finish in zip(sample["starts"], sample["finishes"], strict=True):
                        self.assertGreaterEqual(start, previous)
                        self.assertGreater(finish, start)
                        previous = finish

    def test_batch_crossover(self):
        """Check same-store assignment balance, negative control and binary isolation."""
        report = read_json(CASE / "batch-crossover.json")
        prior = read_json(CASE / "batch-sizes.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        paths = ("batch_crossover.py", "batch_lookup.py", "batch_sizes.py", "BatchSizes.cs", "sdk-batches.json",
                 "optimized-pages.json", "retirement-allocations.json", "retirement.json",
                 "indexed_sources.py", "client_costs.py", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        original = prior["conditions"]["hosts"]["compiled"]
        changed = ("LoadSearch.dll", "Cohesive.Adapters.Postgres.dll")
        self.assertEqual(data["host"], original | {name: data["host"][name] for name in changed})
        self.assertEqual(data["length"], 3840)
        self.assertEqual([r["shape"] for r in data["runs"]], ["flat", "skew"])
        for run in data["runs"]:
            blocks = [(32, 1), (32, 2), (64, 1)]
            if run["shape"] == "skew":
                blocks.reverse()
            expected = [(size, per, flip) for size, per in blocks for flip in (False, True, True, False) for _ in range(2)]
            self.assertEqual([(s["size"], s["perRoot"], s["flip"]) for s in run["streams"]], expected)
            for sample in run["streams"]:
                self.assertEqual(len(sample["ms"]), 3840 // sample["size"])
                self.assertTrue(all(v > 0 for v in sample["ms"]))

    def test_batch_profile(self):
        """Verify phase totals, SQL counts, trace windows and allocation attribution."""
        report = read_json(CASE / "batch-profile.json")
        prior = read_json(CASE / "batch-sizes.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        paths = ("batch_profile.py", "batch_lookup.py", "batch_sizes.py", "BatchSizes.cs", "sdk-batches.json",
                 "optimized-pages.json", "linux_phases.py", "LinuxPhases.cs", "allocations.py",
                 "allocations/Program.cs", "allocations/Allocations.csproj", "client_costs.py", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.assertEqual(data["length"], 3840)
        for arm, host in data["hosts"].items():
            original = prior["conditions"]["hosts"][arm]
            changed = {"LoadSearch.dll"}
            if arm == "compiled":
                changed.update(("Cohesive.Adapters.Postgres.dll", "Cohesive.Relations.dll"))
            self.assertEqual(host, original | {name: host[name] for name in changed})
        labels = ["warmup", "warmup"] + [f"{size}x{per}" for size in (16, 32, 48, 64)
                                         for per in (1, 2) for _ in range(2)]
        self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                         [("flat", "conventional"), ("flat", "compiled"), ("skew", "compiled"), ("skew", "conventional")])
        for run in data["runs"]:
            self.assertEqual([s["label"] for s in run["samples"]], labels)
            for sample in run["samples"][2:]:
                size, per = map(int, sample["label"].split("x"))
                phases = sample["phases"]
                expected = {"control", "keys", "state", "root", "source", "projection", "pack", "write", "commit"}
                if run["arm"] == "compiled":
                    expected.update(("reverse", "binding"))
                self.assertEqual(set(phases), expected)
                self.assertEqual(phases["commit"]["calls"], 3840 // size)
                self.assertEqual(phases["root"]["calls"], (3840 // size) * (2 if size // per > 50 else 1))
                reverse = 3840 // size + phases["root"]["calls"] if run["arm"] == "compiled" else 0
                self.assertEqual(sample["reverseCalls"], reverse)
                self.assertTrue(0 <= sample["reverseMs"] <= sample["sqlMs"])
                self.assertGreaterEqual(sum(v["bytes"] for v in phases.values()), sample["allocated"])
                self.assertTrue(all(v["ms"] >= 0 and v["cpuMs"] >= 0 and v["bytes"] >= 0 for v in phases.values()))
        self.assertEqual([r["arm"] for r in data["traces"]], ["conventional", "compiled"])
        for trace in data["traces"]:
            self.assertEqual(trace["lost"], 0)
            self.assertEqual([s["label"] for s in trace["samples"]], labels)
            self.assertEqual(len(trace["windows"]), len(labels))
            self.assertEqual(set(trace["operations"]), set(labels[2:]))
            for label, groups in trace["operations"].items():
                total = sum(v for k, v in zip(labels, trace["windows"], strict=True) if k == label)
                self.assertEqual(sum(group["bytes"] for group in groups), total)
                self.assertGreater(total, 0)

    def test_batch_sizes(self):
        """Check size coverage, matched arrivals, runtime provenance and the published percentile tables."""
        reports = [read_json(CASE / name) for name in ("batch-sizes.json", "batch-sizes-repeat.json")]
        for report in reports:
            self.check_batch_sizes(report)
        stats = import_module("relations.sequence.materialized-view.twelve.batch_percentiles")
        tables = (CASE / "batch-percentiles.md").read_text()
        self.assertTrue(tables.endswith("\n".join(stats.render(*reports)) + "\n"))

    def test_fast_batches(self):
        """Keep both application hosts unchanged and require the scorer to use the timed SDK."""
        reports = [read_json(CASE / name) for name in ("fast-batches.json", "fast-batches-repeat.json")]
        previous = read_json(CASE / "batch-sizes.json")
        baseline = read_json(CASE / "optimized-pages.json")["conditions"]
        paths = ("fast_batches.py", "batch_lookup.py", "batch_sizes.py", "BatchSizes.cs", "batch-sizes.json",
                 "indexed_sources.py", "linux_spin.py", "optimized-pages.json")
        for report in reports:
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], previous["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["revision"], "109ba50181e350c9135420083d9e0d758213bf58")
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            self.assertEqual(data["cases"], {k: v for k, v in baseline["cases"].items() if k.startswith("compiled_")})
            hosts = previous["conditions"]["hosts"]
            changed = ("Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll")
            updates = {name: data["hosts"]["compiled"][name] for name in changed}
            for name in changed:
                self.assertNotEqual(updates[name], hosts["compiled"][name])
            self.assertEqual(data["hosts"]["conventional"], hosts["conventional"])
            self.assertEqual(data["hosts"]["compiled"], hosts["compiled"] | updates)
            self.assertEqual(data["hosts"]["checks"], baseline["hosts"]["compiledchecks"] | updates)
            self.check_size_schedule(data)
        stats = import_module("relations.sequence.materialized-view.twelve.batch_percentiles")
        tables = (CASE / "fast-percentiles.md").read_text()
        self.assertTrue(tables.endswith("\n".join(stats.render(*reports)) + "\n"))

    def check_batch_sizes(self, report):
        """Require a full mirrored matrix and preserve the pinned non-host dependencies."""
        self.assertTrue(report["passed"])
        prior = read_json(CASE / "optimized-pages.json")
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        self.assertEqual(data["length"], 4096)
        paths = ("batch_sizes.py", "BatchSizes.cs", "client_costs.py", "linux_spin.py", "sdk-batches.json",
                 "optimized-pages.json", "retirement-allocations.json", "retirement.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        sdk = read_json(CASE / "sdk-batches.json")["conditions"]["host"]
        arms = ("conventional", "compiled")
        for arm in arms:
            original = sdk if arm == "compiled" else prior["conditions"]["hosts"][arm]
            measured = data["hosts"][arm]
            self.assertEqual(measured, original | {"LoadSearch.dll": measured["LoadSearch.dll"]})
            self.assertNotEqual(measured["LoadSearch.dll"], original["LoadSearch.dll"])
        self.check_size_schedule(data)

    def check_size_schedule(self, data):
        """Verify every stream has the fixed arrivals, serial transaction boundaries and sample count."""
        self.assertEqual(data["length"], 4096)
        arms = ("conventional", "compiled")
        self.assertEqual([(r["shape"], r["reverse"]) for r in data["runs"]],
                         [(shape, reverse) for shape in ("flat", "skew") for reverse in (False, True)])
        order = [(size, owners, rate) for size in (4, 8, 16, 32, 64) for owners in (1, 2) for rate in (0, 2000)]
        for run in data["runs"]:
            sequence = order[::-1] if run["reverse"] else order
            self.assertEqual([(s["size"], s["perRoot"], s["rate"]) for s in run["streams"]], sequence)
            for stream in run["streams"]:
                size, rate = stream["size"], stream["rate"]
                self.assertEqual(set(stream["samples"]), set(arms))
                for sample in stream["samples"].values():
                    self.assertGreater(sample["allocated"], 0)
                    self.assertEqual(len(sample["starts"]), 4096 // size)
                    previous = 0
                    for i, (start, end) in enumerate(zip(sample["starts"], sample["finishes"], strict=True)):
                        due = ((i + 1) * size - 1) / 2 if rate else 0
                        self.assertGreaterEqual(start, max(previous, due))
                        self.assertGreater(end, start)
                        previous = end

    def test_batch_percentiles(self):
        """Charge full group completion to each arrival, including backlog and timer delay."""
        stats = import_module("relations.sequence.materialized-view.twelve.batch_percentiles")
        sample = {"starts": [2, 6], "finishes": [6, 8], "allocated": 400}
        self.assertEqual(stats.metrics([sample], 2, 1000), (500, 100, 2, 4, 4, 5, 6, 6))
        self.assertEqual(stats.metrics([sample], 2, 0), (500, 100, 2, 4, 4, 6, 8, 8))
        self.assertEqual(stats.percentiles(range(1, 101)), [50, 95, 99])

    def test_sdk_batches(self):
        """Check adapter isolation and one gate call per four deliveries on the SDK path."""
        report = read_json(CASE / "sdk-batches.json")
        self.assertTrue(report["passed"])
        prior = read_json(CASE / "writer-moves.json")
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        self.assertEqual(data["revision"], "c5726db3af78911f5550ca654f93f6b8542a177d")
        paths = set(prior["conditions"]["inputs"]) | {"sdk_batches.py", "indexed_sources.py", "retirement.json"}
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        original = prior["conditions"]["host"]
        changed = ("LoadSearch.dll", "Cohesive.Adapters.Postgres.dll")
        self.assertEqual(data["host"], original | {name: data["host"][name] for name in changed})
        for name in changed:
            self.assertNotEqual(data["host"][name], original[name])
        order = [(w, mode, api) for w in (1, 2, 4) for mode in ("unique", "repeat")
                 for api in ("sequential", "batch")]
        self.check_writer_streams(data, order)

    def check_writer_streams(self, data, order):
        """Validate balanced arrivals, per-connection serialization and measured gate traffic."""
        self.assertEqual([(r["shape"], r["reverse"]) for r in data["runs"]],
                         [(shape, reverse) for shape in ("flat", "skew") for reverse in (False, True)])
        for run in data["runs"]:
            self.assertEqual(run["durability"], "on/on")
            sequence = order[::-1] if run["reverse"] else order
            self.assertEqual([(s["writers"], s["mode"], s.get("api"), s["direction"]) for s in run["streams"]],
                             [(w, m, a, d) for w, m, a in sequence for d in ("out", "back")])
            for stream in run["streams"]:
                expected_calls = 128 if stream["mode"] == "fold" else 256
                if stream.get("api") == "batch":
                    expected_calls = 64
                self.assertEqual(stream["calls"], expected_calls)
                self.assertGreaterEqual(stream["gateMs"], 0)
                self.assertEqual(len(stream["groups"]), 64)
                writers = stream["writers"]
                for worker in range(writers):
                    previous = 0
                    for group in stream["groups"][worker::writers]:
                        self.assertGreaterEqual(group["begin"], previous)
                        self.assertGreater(group["end"], group["begin"])
                        previous = group["end"]

    def test_transaction_batches(self):
        """Check durable delivery, fixed arrivals and contiguous groups without timing thresholds."""
        report = read_json(CASE / "batch-moves.json")
        self.assertTrue(report["passed"])
        prior = read_json(CASE / "owner-start.json")
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        paths = ("batch_moves.py", "BatchMoves.cs", "owner-start.json", "optimized-pages.json",
                 "retirement-allocations.json", "client_costs.py", "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        original = prior["conditions"]["host"]
        self.assertEqual(data["host"], original | {"LoadSearch.dll": data["host"]["LoadSearch.dll"]})
        self.assertNotEqual(data["host"]["LoadSearch.dll"], original["LoadSearch.dll"])
        profiles = [(256, 0), (8, 32), (1, 4)]
        policies = [(1, 0), (4, 0), (8, 0), (4, 5)]
        self.assertEqual([(r["shape"], r["reverse"]) for r in data["runs"]],
                         [(shape, reverse) for shape in ("flat", "skew") for reverse in (False, True)])
        for run in data["runs"]:
            self.assertTrue(run["rollbackVerified"])
            self.assertEqual(run["durability"], "on/on")
            expected = []
            for index, profile in enumerate(profiles):
                order = policies[index:] + policies[:index]
                if run["reverse"]:
                    order.reverse()
                expected.extend((*profile, *policy, direction) for policy in order for direction in ("out", "back"))
            self.assertEqual([(s["burst"], s["period"], s["cap"], s["wait"], s["direction"])
                              for s in run["streams"]], expected)
            for stream in run["streams"]:
                arrival = [i // stream["burst"] * stream["period"] for i in range(256)]
                first = 0
                prior_finish = 0
                for group in stream["groups"]:
                    start, end = group["start"], group["end"]
                    limit = min(first + stream["cap"], 256)
                    self.assertTrue(first < end <= limit)
                    self.assertGreaterEqual(start, prior_finish)
                    self.assertGreaterEqual(start, min(arrival[first] + stream["wait"], arrival[limit - 1]))
                    self.assertLessEqual(arrival[end - 1], start)
                    if end < limit:
                        self.assertGreater(arrival[end], start)
                    self.assertGreater(group["finish"], start)
                    prior_finish = group["finish"]
                    first = end
                self.assertEqual(first, 256)

    def test_direct_owner_measurements(self):
        """Verify the published adapter, cold-start controls and separately sampled SQL waits."""
        prior = read_json(CASE / "optimized-pages.json")
        baseline = prior["conditions"]
        paths = {"owner_start.py", "Startup.cs", "single_moves.py", "client_costs.py", "linux_spin.py",
                 "optimized-pages.json", "current-overlap.json", "retirement-allocations.json", "retirement.json"}
        for traced in (False, True):
            report = read_json(CASE / ("owner-waits.json" if traced else "owner-start.json"))
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["revision"], "26dfd3a9428aa6527d4d5190eafac8324985948e")
            changed = {"LoadSearch.dll", "Cohesive.Adapters.Postgres.dll"}
            arms = ("trial", "prepare", "rehearse")
            if traced:
                paths.update(("owner_waits.py", "MoveObserver.cs", "linux_phases.py", "LinuxPhases.cs"))
                changed.add("Cohesive.Relations.dll")
                arms = ("trial",)
            else:
                self.assertEqual(data["cases"], {k: v for k, v in baseline["cases"].items() if k.startswith("compiled_")})
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            original = baseline["hosts"]["compiled"]
            self.assertEqual(data["host"], original | {k: data["host"][k] for k in changed})
            expected = [(shape, rev, a) for shape in ("flat", "skew") for rev in (False, True) for a in arms]
            self.assertEqual([(r["shape"], r["reverse"], r["arm"]) for r in data["runs"]], expected)
            for run in data["runs"]:
                self.assertEqual(len(run["samples"]), 256)
                for index, sample in enumerate(run["samples"]):
                    self.assertEqual((sample["mode"], sample["roots"]), ("move", 1))
                    self.assertEqual((sample["calls"], sample["rows"], sample["reverseCalls"]), (14, 16, 0))
                    self.assertEqual(sample["startup"] is not None, index == 0 and run["arm"] != "trial")
                    if sample["startup"]:
                        self.assertGreater(sample["startup"]["ms"], 0)
                        self.assertGreaterEqual(sample["startup"]["jitMs"], 0)
                    self.assertEqual("observation" in sample, traced)
                    if traced:
                        self.assertTrue(0 <= sample["commitMs"] <= sample["sqlMs"])
                        observation = sample["observation"]
                        self.assertGreaterEqual(observation["gapMs"], 0)
                        self.assertGreaterEqual(observation["ambiguous"], 0)
                        self.assertTrue({"commit", "source", "root", "state", "write"} <= sample["phases"].keys())
                        for key, count in observation["waits"].items():
                            self.assertIn(key.split("/")[0], sample["phases"])
                            self.assertGreater(count, 0)

    def test_single_moves(self):
        """Check both mirror orders, adapter isolation, per-move traffic and phase coverage."""
        prior = read_json(CASE / "optimized-pages.json")
        baseline = prior["conditions"]
        paths = ("single_moves.py", "client_costs.py", "linux_phases.py", "LinuxPhases.cs", "linux_spin.py",
                 "optimized-pages.json", "current-overlap.json", "retirement-allocations.json", "retirement.json")
        adapter = "Cohesive.Adapters.Postgres.dll"
        program = "LoadSearch.dll"
        for phases in (False, True):
            report = read_json(CASE / ("single-move-phases.json" if phases else "single-moves.json"))
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["revision"], baseline["revision"])
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            hosts = data["hosts"]
            for arm in ("conventional", "compiled"):
                original = baseline["hosts"][arm]
                changed = {program}
                if phases and arm == "compiled":
                    changed.update((adapter, "Cohesive.Relations.dll"))
                self.assertEqual(hosts[arm], original | {k: hosts[arm][k] for k in changed})
                self.assertNotEqual(hosts[arm][program], original[program])
            if not phases:
                self.assertEqual(hosts["trial"], hosts["compiled"] | {adapter: hosts["trial"][adapter]})
                self.assertNotEqual(hosts["trial"][adapter], hosts["compiled"][adapter])
                self.assertEqual(data["cases"], {k: v for k, v in baseline["cases"].items() if k.startswith("compiled_")})
            arms = ("conventional", "compiled") if phases else ("conventional", "compiled", "trial")
            expected = [(shape, rev, a) for shape in ("flat", "skew") for rev in (False, True) for a in arms]
            self.assertEqual([(r["shape"], r["reverse"], r["arm"]) for r in data["runs"]], expected)
            for r in data["runs"]:
                self.assertEqual(len(r["samples"]), 256)
                traffic = {"conventional": (10, 12, 0), "compiled": (16, 17, 2), "trial": (14, 16, 0)}
                for s in r["samples"]:
                    self.assertEqual((s["mode"], s["roots"]), ("move", 1))
                    self.assertEqual((s["calls"], s["rows"], s["reverseCalls"]), traffic[r["arm"]])
                    self.assertTrue(all(s[k] > 0 for k in ("ms", "allocated", "writeMs")))
                    self.assertGreaterEqual(s["sqlMs"], s["writeMs"])
                    self.assertTrue(all(s[k] >= 0 for k in ("jitMs", "pauseMs", "userMs", "kernelMs")))
                    self.assertEqual("phases" in s, phases)
                    if phases:
                        names = {"control", "state", "root", "source", "projection", "pack", "write", "commit"}
                        if r["arm"] == "compiled":
                            names.update(("binding", "reverse"))
                        self.assertEqual(set(s["phases"]), names)
                        self.assertTrue(all(v >= 0 for v in s["phases"].values()))

    def test_document_persistence(self):
        """Check the full write matrix, its matched first-build trial and provenance."""
        prior = read_json(CASE / "client-costs.json")
        for name in ("document-writes", "fresh-scan"):
            report = read_json(CASE / (name + ".json"))
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["revision"], prior["conditions"]["revision"])
            paths = ["client-costs.json", "page-collections.json", "linux_spin.py", name.replace("-", "_") + ".py"]
            if name == "document-writes":
                paths.append("document_writes.sql")
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            runs = data["runs"]
            if name == "document-writes":
                arms = {f"{form}_{write}" for form in ("flat", "nested", "record") for write in ("insert", "upsert")}
                self.assertEqual([r["position"] for r in runs], list(range(1, 37)))
                for i in range(6):
                    self.assertEqual({r["arm"] for r in runs[6*i:6*i+6]}, arms)
                    self.assertEqual({r["arm"] for r in runs[i::6]}, arms)
                for r in runs:
                    self.assertEqual((r["pages"], r["roots"]), (2000, 100000))
                    self.assertTrue(all(r[k] > 0 for k in ("parse_ms", "execution_ms", "wal")))
            else:
                expected = [(i, arm) for i in range(6) for arm in
                            (("baseline", "trial") if i % 2 == 0 else ("trial", "baseline"))]
                self.assertEqual([(r["batch"], r["arm"]) for r in runs], expected)
                sql = read_json(CASE / "current-overlap.json")["conditions"]["statements"][16]
                for r in runs:
                    self.assertEqual((r["mode"], r["roots"]), ("rebuild", 100000))
                    self.assertEqual((r["write"]["calls"], r["write"]["rows"]), (2000, 100000))
                    self.assertEqual(r["calls"], 26017)
                    query = sql.replace("cohesive_root_documents", "cohesive_root_source_documents")
                    if r["arm"] == "trial":
                        query = query.split("\non conflict")[0]
                    self.assertEqual(r["write"]["query"].strip(), query)
                    self.assertGreater(r["ms"], 0)
                    self.assertGreater(r["sqlMs"], r["write"]["execMs"])

        checks = read_json(CASE / "fresh-scan-checks.json")
        self.assertTrue(checks["passed"])
        self.assertEqual(checks["postgresImageId"], prior["postgresImageId"])
        self.assertEqual(checks["conditions"]["adapter"], read_json(CASE / "fresh-scan.json")["conditions"]["adapter"])
        cases = read_json(CASE / "page-collections.json")["conditions"]["cases"]
        self.assertEqual(checks["conditions"]["cases"], {k: v for k, v in cases.items() if k.startswith("compiled_")})

    def test_update_cpu(self):
        """Verify thread regions and field, child and snapshot counts on the 200-root path."""
        report = read_json(CASE / "update-cpu.json")
        prior = read_json(CASE / "page-collections.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        self.assertEqual(data["revision"], prior["conditions"]["revision"])
        paths = ("update_cpu.py", "PageCpu.cs", "client_costs.py", "page-collections.json",
                 "retirement-allocations.json", "retirement.json", "linux_spin.py")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs["client_costs.py"] = ORIGINAL_CLIENT_COSTS
        self.assertEqual(data["inputs"], inputs)
        self.assertEqual([r["arm"] for r in data["runs"]], ["coarse", "fine", "fine", "coarse"])
        self.assertNotEqual(data["hosts"]["fine"]["Cohesive.Relations.dll"],
                            data["hosts"]["coarse"]["Cohesive.Relations.dll"])
        calls = dict(roots=4, requests=8, admit=44, attach=44, prepare=4, group=4, indexes=4, materialize=4)
        for run in data["runs"]:
            self.assertEqual([s["mode"] for s in run["samples"]], ["restored", "middle", "busy"] * 52)
            for sample in run["samples"]:
                self.assertEqual(sample["roots"], 200)
                counters = sample["counters"]
                self.assertEqual({k: v["calls"] for k, v in counters["threadMs"].items()}, calls)
                detail = counters["elapsedMs"]
                for region in (detail, counters["threadMs"]):
                    self.assertTrue(all(v["ms"] >= 0 for v in region.values()))
                if run["arm"] == "coarse":
                    self.assertEqual(detail, {})
                else:
                    rows = detail["empty"]["calls"]
                    self.assertGreaterEqual(rows, 1800)
                    expected = dict(empty=rows, convert=rows, validate=rows, store=rows, identity=rows-200,
                                    forwardFill=28, forwardSort=28, rootRead=200, childRead=1600,
                                    childCreate=1600, sortAndArray=800, rootCreate=200)
                    self.assertEqual({k: v["calls"] for k, v in detail.items()}, expected)

    def test_client_costs(self):
        """Check the original comparison and separate instrumented phase run."""
        self.check_client_costs("page-collections.json", ("client-costs.json", "client-phases.json"))

    def test_optimized_client_costs(self):
        """Verify the extended warm schedule against the measured SDK release and controls."""
        self.check_client_costs("optimized-pages.json", ("optimized-costs.json",))

    def check_client_costs(self, source, reports):
        """Require independent fixtures, matched orders and complete CPU observations."""
        prior = read_json(CASE / source)
        frozen = {(r["shape"], r["arm"], r["step"]): r["samples"] for r in prior["conditions"]["runs"]}
        for name in reports:
            metered = name == "client-phases.json"
            report = read_json(CASE / name)
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            for key in ("revision", "linuxImageId", "mongoImageId"):
                self.assertEqual(data[key], prior["conditions"][key])
            paths = ["client_costs.py", source, "current-overlap.json",
                     "retirement-allocations.json", "linux_spin.py"]
            if metered:
                paths.extend(["client_phases.py", "LinuxPhases.cs", "linux_phases.py", "retirement.json"])
            inputs = {p: sha(CASE / p) for p in paths}
            if source == "page-collections.json":
                inputs["client_costs.py"] = ORIGINAL_CLIENT_COSTS
            self.assertEqual(data["inputs"], inputs)
            self.assertEqual(set(data["hosts"]), {"conventional", "compiled"})
            order = []
            for shape, batches, steps in (("skew", 2 if metered else 6, 1), ("flat", 2, 57)):
                for batch in range(batches):
                    for step in range(steps):
                        arms = ["conventional", "compiled"]
                        if (step % 4 in (1, 2)) != bool(batch % 2):
                            arms.reverse()
                        order.extend((shape, batch, step, arm) for arm in arms)
            self.assertEqual([(r["shape"], r["batch"], r["step"], r["arm"]) for r in data["runs"]], order)
            for r in data["runs"]:
                expected = frozen[r["shape"], r["arm"], min(r["step"], 16)]
                for s, old in zip(r["samples"], expected, strict=True):
                    self.assertEqual((s["mode"], s["roots"]), (old["mode"], old["roots"]))
                    self.assertEqual(s["calls"], sum(c["calls"] for c in old["costs"]))
                    if r["step"] < 17:
                        self.assertEqual(s["rows"], sum(c["rows"] for c in old["costs"]))
                    self.assertGreaterEqual(s["sqlMs"], s["writeMs"])
                    for key in ("ms", "allocated", "wal", "writeMs"):
                        self.assertGreater(s[key], 0)
                    for key in ("userMs", "kernelMs", "jitMs", "pauseMs", "items"):
                        self.assertGreaterEqual(s[key], 0)
                    self.assertEqual("phases" in s, metered)
                    if metered:
                        phases = s["phases"]
                        pages = (s["roots"] + 49) // 50
                        self.assertEqual(phases["projection"]["calls"], pages)
                        self.assertEqual(phases["pack"]["calls"], pages)
                        self.assertEqual("binding" in phases, r["arm"] == "compiled")
                        self.assertTrue({"source", "control", "write"} <= phases.keys())
                        for phase in phases.values():
                            self.assertGreaterEqual(phase["cpuMs"], 0)
                            self.assertGreaterEqual(phase["ms"], 0)

    def test_flat_updates(self):
        """Require mirrored schedules, independent expected root counts and identical traffic in each pair."""
        report = read_json(CASE / "flat-updates.json")
        prior = read_json(CASE / "page-collections.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        for key in ("parent", "revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], prior["conditions"][key])
        paths = ("flat_updates.py", "page-collections.json", "current-overlap.json", "retirement-allocations.json",
                 "linux_spin.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        frozen = {r["step"]: r["samples"] for r in prior["conditions"]["runs"]
                  if r["shape"] == "flat" and r["arm"] == "compiled"}
        order = []
        for batch in range(2):
            for step in range(57):
                arms = ["cohesive", "compiled"]
                if (step % 4 in (1, 2)) != bool(batch):
                    arms.reverse()
                order.extend((batch, step, arm) for arm in arms)
        self.assertEqual([(r["batch"], r["step"], r["arm"]) for r in data["runs"]], order)
        for a, b in zip(data["runs"][::2], data["runs"][1::2], strict=True):
            step = a["step"]
            for x, y, old in zip(a["samples"], b["samples"], frozen[min(step, 16)], strict=True):
                self.assertEqual(x["profile"], y["profile"])
                counts = {i: (calls, rows) for i, calls, rows in data["profiles"][x["profile"]]}
                self.assertEqual(counts[16], ((old["roots"] + 49) // 50, old["roots"]))
                if step < 17 or old["mode"] == "busy":
                    self.assertEqual([tuple(c) for c in data["profiles"][x["profile"]]], self.traffic(old))
                for sample in (x, y):
                    self.assertEqual((sample["mode"], sample["roots"]), (old["mode"], old["roots"]))
                    self.assertGreater(sample["ms"], 0)
                    self.assertGreater(sample["allocated"], 0)
                    self.assertGreaterEqual(sample["gen0"], sample["gen2"])
                    self.assertGreaterEqual(sample["sqlMs"], sample["writeMs"])

    def test_page_structures(self):
        """Require coverage of original request, owner and identity counters."""
        self.check_structure_probe("page-structures.json", "page-setup.json", forward=False)

    def test_forward_maps(self):
        """Check the current SDK and request index experiment against independent controls."""
        self.check_structure_probe("forward-maps.json", "page-collections.json", forward=True)

    def check_structure_probe(self, filename, source, forward):
        """Check fixture identity, fallback qualification and direct meter counts against the verified schedule."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        prior = read_json(CASE / source)
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        original = prior["conditions"]
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], original[key])
        paths = ("page_structures.py", "ChildPositions.cs", "RebuildMeter.cs", source,
                 "retirement-allocations.json", "retirement.json", "linux_spin.py")
        inputs = {p: sha(CASE / p) for p in paths}
        if not forward:
            # Original collection probe from 4211edb, before the forward index option.
            inputs["page_structures.py"] = "7cfdafef734bf56191d036bd0d18f285378ff2ca4d4af356e4cd73327163b42c"
        self.assertEqual(data["inputs"], inputs)
        self.assertEqual(data["cases"], {arm + suffix: original["cases"]["compiled" + suffix]
                                        for arm in ("baseline", "trial")
                                        for suffix in ("_reference", "_drop_type", "_drop_move")})
        self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                         [("flat", "baseline"), ("flat", "trial"), ("skew", "trial"), ("skew", "baseline")])
        for run in data["runs"]:
            reference = [s for r in original["runs"] if r["shape"] == run["shape"] and r["arm"] == "compiled"
                         and r["step"] not in (3, 4) for s in r["samples"]]
            for s, expected in zip(run["samples"], reference, strict=True):
                self.assertEqual((s["mode"], s["roots"]), (expected["mode"], expected["roots"]))
                pages = (s["roots"] + 49) // 50
                intervals = s["intervals"]
                counts = {"rootSet": pages, "rootAdds": s["roots"], "grouping": pages,
                          "materialize": pages, "forwardIndex": pages, "idSet": 11 * pages,
                          "inverseOwners": 4 * pages, "inverseKeys": 4 * pages}
                for key in ("forwardMap", "forwardFill", "forwardKeys", "forwardOwners"):
                    counts[key] = 7 * pages
                if run["arm"] == "baseline":
                    counts.update(inverseMap=4 * pages, inverseFill=4 * pages)
                if forward:
                    counts = {k: v for k, v in counts.items() if k.startswith("forward") or k == "materialize"}
                    counts["inverseOwners"] = 4 * pages
                    self.assertEqual(set(intervals), set(counts))
                else:
                    self.assertEqual(set(intervals), set(counts) | {"idAdds"})
                    self.assertGreater(intervals["idAdds"]["count"], 0)
                for key, count in counts.items():
                    self.assertEqual(intervals[key]["count"], count)
                self.assertTrue(all(v["bytes"] >= 0 for v in intervals.values()))
                self.assertLessEqual(sum(v["bytes"] for v in intervals.values()), s["allocated"])

    def test_page_setup(self):
        """Verify the original capacity and placement experiment against its archived runner."""
        # The first pair used the runner from cff2dc2, before the collections option.
        self.check_page_comparison("retirement", "page-setup", "025d90ee38bc36dec33cdf015d2188b6efc52867",
                                   "8dfc601cc89336c27aa407980637001c70353151c9c6556b9b9b86c5ec939a44")

    def test_page_collections(self):
        """Check both uninstrumented orders with the previous SDK as the new baseline."""
        self.check_page_comparison("page-setup", "page-collections", "b4aba26c7f911924c310561df607cc8e5bfe1f23",
                                   "afe61779b281b7e1b5144bae978237120e59e924b7ceb20b265f1c9f850dcbb1")

    def test_skew_tail(self):
        """Check both worker orders, measured load and the full-refresh skewed workload."""
        self.check_skew_schedule("skew-tail.json", 52)

    def test_fanout_pages(self):
        """Validate each page assignment and the corresponding independent SQL call count."""
        self.check_skew_schedule("fanout-pages.json", 100, varied=True)

    def test_fanout_profile(self):
        """Require every high-fanout profile to preserve the original workload and phase coverage."""
        self.check_skew_schedule("fanout-profile.json", 40, varied=True, metered=True)

    def test_payload_costs(self):
        """Require verified page counts, pinned hosts and alternating payload-only controls."""
        prior = read_json(CASE / "fanout-profile.json")
        report = read_json(CASE / "payload-costs.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], prior["conditions"][key])
        inputs = dict(prior["conditions"]["inputs"])
        for name in ("PayloadProbe.cs", "payload_costs.py"):
            inputs[name] = sha(CASE / name)
        self.assertEqual(data["inputs"], inputs)
        order = [("conventional", 400), ("conventional", 800), ("compiled", 800), ("compiled", 400)]
        for row, expected in zip(data["runs"], order, strict=True):
            self.assertEqual((row["arm"], row["size"]), expected)
            self.assertEqual(row["roots"], 4451)
            self.assertEqual(row["pages"], (4451 + row["size"] - 1) // row["size"])
            self.assertGreater(row["bytes"], 0)
            self.assertTrue(0 <= row["idle"] <= 100)
            self.assertGreater(row["wallMs"], 0)
            writes = {3, 5} if row["arm"] == "conventional" else {16}
            self.assertEqual({c["statement"] for c in row["writes"]}, writes)
            for cost in row["writes"]:
                self.assertEqual(cost["calls"], row["pages"])
                self.assertEqual(cost["rows"], row["roots"])
                self.assertGreater(cost["planMs"], 0)
                self.assertGreater(cost["execMs"], 0)
            self.assertEqual(len(row["runs"]), 16)
            for index, sample in enumerate(row["runs"]):
                pair, position = divmod(index, 2)
                self.assertEqual(sample["pair"], pair)
                self.assertEqual(sample["parse"], bool((pair + position) % 2))
                self.assertGreater(sample["ms"], 0)
                self.assertGreaterEqual(sample["plan"], 0)
                self.assertGreaterEqual(sample["exec"], 0)

    def test_fanout_store_profile(self):
        """Check provider overlap, write coverage and statement counters for the large rename."""
        self.check_skew_schedule("store-profile.json", 40, varied=True, metered=True)
        data = read_json(CASE / "store-profile.json")["conditions"]
        for row in data["runs"]:
            for arm, result in row["results"].items():
                for sample in result["samples"]:
                    if sample["mode"] != "busy":
                        self.assertNotIn("stores", sample)
                        self.assertNotIn("server", sample)
                        continue
                    self.check_store_spans(sample, arm, full=True)

    def check_store_spans(self, sample, arm, *, full):
        """Require every read and write page and ensure all driver spans fit their outer clocks."""
        pages = (4451 + sample["page"] - 1) // sample["page"]
        counts = {"reverse": pages + 1, "commit": 1, "sql.roots": pages,
                  "mongo.facilities": pages, "mongo.preferences": pages, "mongo.profiles": pages}
        if arm == "compiled":
            counts.update({"sql.tables": 2 * pages, "upsert": pages})
            writes = {16}
        else:
            for name in ("sql.stops", "sql.shipments", "sql.tracking_events", "sql.dispatch_notes",
                         "delete", "insert"):
                counts[name] = pages
            writes = {3, 5}
        spans = sample["stores"]
        calls = spans["calls"]
        self.assertEqual({k: v["count"] for k, v in calls.items()}, counts)
        for name in ("sqlOnly", "mongoOnly", "overlap"):
            self.assertGreaterEqual(spans[name], 0)
        covered = spans["sqlOnly"] + spans["mongoOnly"] + spans["overlap"]
        self.assertLessEqual(covered, sample["phases"]["source"]["ms"] + 0.001)
        sql = sum(v["ms"] for k, v in calls.items() if k.startswith("sql."))
        self.assertAlmostEqual(sql, spans["sqlOnly"] + spans["overlap"], places=4)
        write = sum(v["ms"] for k, v in calls.items() if k in ("delete", "insert", "upsert"))
        self.assertLessEqual(write, sample["phases"]["write"]["ms"] + 0.001)
        if not full:
            return
        statements = {c["statement"]: c for c in sample["server"]}
        for index in writes:
            self.assertEqual(statements[index]["calls"], pages)
            self.assertEqual(statements[index]["rows"], 4451)
        for counter, total in (("calls", "calls"), ("walBytes", "wal"), ("rows", "rows"), ("execMs", "sqlMs")):
            self.assertAlmostEqual(sum(c[counter] for c in statements.values()), sample[total], places=5)
        for cost in statements.values():
            for key in ("hits", "reads", "dirtied", "walBytes", "execMs"):
                self.assertGreaterEqual(cost[key], 0)

    def test_fanout_trials(self):
        """Check rotated variants against the previously verified workload and exact child counts."""
        self.check_reader_trials("fanout-trials.json", ["control", "reuse", "larger", "both", "detail"], 10)

    def test_compiled_reader_profile(self):
        """Require direct, verified execution and one calibrated reading for each expected region."""
        self.check_reader_trials("reader-profile.json", ["control", "groups", "fields", "repeat"], 8)

    def test_compiled_output_guards(self):
        """Require equivalent scalar predicates before every verified high-fanout cycle."""
        self.check_reader_trials("guard-trials.json", ["control", "compiled"], 16)

    def test_store_trials(self):
        """Check both schedules and all three payloads against the qualified workload."""
        variants = ["control", "early", "flat", "early-flat", "strings", "early-strings"]
        self.check_reader_trials("store-trials.json", variants, 12)

    def check_store_trial(self, sample, trial, pages):
        """Require three deferred leaves per early page and a complete upsert per change."""
        self.assertEqual(sample["deferred"], (trial % 2) * 3 * pages)
        if sample["mode"] == "rebuild":
            return
        write = sample["upsert"]
        self.assertEqual(write["rows"], sample["roots"])
        self.assertEqual(write["calls"], pages)
        self.assertGreater(write["planMs"], 0)
        self.assertGreater(write["execMs"], 0)
        self.assertAlmostEqual(write["execMs"], sample["writeMs"])
        if sample["mode"] == "busy":
            self.check_store_spans(sample, "compiled", full=False)

    def check_reader_trials(self, archive, variants, rounds):
        """Match workload, binary inputs, rotated schedules and diagnostic call counts."""
        prior = read_json(CASE / "fanout-profile.json")
        report = read_json(CASE / archive)
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], prior["conditions"][key])
        inputs = dict(prior["conditions"]["inputs"])
        if "early" in variants:
            inputs = dict(read_json(CASE / "store-profile.json")["conditions"]["inputs"])
            for name in ("store_trials.py", "fanout_trials.py"):
                inputs[name] = sha(CASE / name)
            self.assertEqual(len(data["selects"]), 3)
            for sql, operation in zip(data["selects"], ("jsonb_to_recordset", "jsonb_array_elements",
                                                        "body::jsonb"), strict=True):
                self.assertIn(operation, sql)
        elif "compiled" in variants:
            for name in ("GuardProbe.cs", "guard_probe.py", "fanout_trials.py"):
                inputs[name] = sha(CASE / name)
        elif "groups" in variants:
            # Runner before the two-arm guard trial.
            inputs["fanout_trials.py"] = "d7e66a5230a48087622e508c6e6cacf169f9de6210f1c0050f2f4ab3a54b0d06"
            for name in ("ReaderProbe.cs", "reader_probe.py"):
                inputs[name] = sha(CASE / name)
        else:
            # Runner before the reader-specific schedule was added.
            inputs["fanout_trials.py"] = "597916c7782abfc0f789b10bd5638ab56951aa337e1f8e9e1b71ea6268ff98d6"
            inputs["FanoutProbe.cs"] = sha(CASE / "FanoutProbe.cs")
        self.assertEqual(data["inputs"], inputs)
        reference = prior["conditions"]["runs"]
        width = 2 * len(variants)
        steps = 5 + rounds * width
        self.assertEqual(len(data["runs"]), 2 * steps)
        for i, row in enumerate(data["runs"]):
            batch, step = divmod(i, steps)
            self.assertEqual((row["batch"], row["step"]), (batch, step))
            trial, size = 0, 50
            expected = reference[step] if step < 5 else None
            if step >= 5:
                cycle = step - 5 if not batch else steps - 1 - step
                position = (cycle // width + cycle % width) % width
                trial, index = divmod(position, 2)
                size = (400, 800)[index]
                expected = reference[5 + index]
                self.assertTrue(1 <= len(row["windows"]) <= 12)
                self.assertTrue(all(0 <= v <= 100 for v in row["windows"]))
            self.assertTrue(0 <= row["idle"] <= 100)
            self.assertEqual(row["variant"], variants[trial])
            for sample, old in zip(row["samples"], expected["results"]["compiled"]["samples"], strict=True):
                self.assertEqual(sample["variant" if "early" in variants else "trial"], trial)
                self.assertEqual(sample["page"], size)
                for key in ("mode", "roots", "calls"):
                    self.assertEqual(sample[key], old[key])
                self.check_fanout_phases(sample, "compiled", size)
                roots = sample["roots"]
                pages = (roots + size - 1) // size
                if "early" in variants:
                    self.check_store_trial(sample, trial, pages)
                    continue
                if "compiled" in variants:
                    # Two types, presence, nullability, constraints and field levels, 26 images.
                    verdict = sample["detail"]
                    self.assertEqual(verdict["comparisons"], 2**5 * 26)
                    self.assertTrue(0 < verdict["accepted"] < verdict["comparisons"])
                    self.assertEqual(verdict, data["runs"][0]["samples"][0]["detail"])
                    continue
                if variants[trial] == "groups":
                    # Root and two stops traverse forward edges. All nine rows copy and validate.
                    counts = {"Empty": 9 * roots, "Index": pages, "Follow": 3 * roots,
                              "Copy": 9 * roots, "Guards": 9 * roots}
                elif variants[trial] == "fields":
                    # Six root edges and two stop edges. Seven root fields, six stop fields
                    # and twelve fields across the remaining six child rows.
                    counts = {"Empty": 33 * roots, "Key": 8 * roots, "Resolve": 8 * roots,
                              "Scalar": 25 * roots, "Contract": 25 * roots}
                elif variants[trial] == "detail":
                    counts = {"Group": pages, "RootOrder": pages, "ReadRoot": roots, "RootDto": roots,
                              "FindChildren": 4 * roots, "Sort": 4 * roots, "Array": 4 * roots,
                              "Empty": 8 * roots, "ReadChild": 8 * roots, "ChildDto": 8 * roots}
                else:
                    self.assertIsNone(sample["detail"])
                    continue
                self.assertEqual(set(sample["detail"]), set(counts))
                for name, part in sample["detail"].items():
                    self.assertEqual(part["calls"], counts[name])
                    self.assertGreaterEqual(part["ms"], 0)
                    if variants[trial] == "detail":
                        self.assertGreaterEqual(part["bytes"], 0)

    def check_fanout_phases(self, sample, arm, size):
        """Check page coverage, direct execution and the continuous wall clock."""
        pages = (sample["roots"] + size - 1) // size
        phases = sample["phases"]
        self.assertNotIn("fallback", phases)
        for phase in ("projection", "json"):
            self.assertEqual(phases[phase]["calls"], pages)
        if arm == "compiled":
            for phase in ("roots", "validate", "identities"):
                self.assertEqual(phases[phase]["calls"], pages)
            for phase in ("admit", "attach"):
                self.assertEqual(phases[phase]["calls"], 11 * pages)
            self.assertGreaterEqual(phases["requests"]["calls"], pages)
        for phase in phases.values():
            self.assertGreater(phase["calls"], 0)
            for key in ("ms", "cpuMs", "bytes"):
                self.assertGreaterEqual(phase[key], 0)
        # The outer stopwatch starts just after the meter and stops just before it.
        measured = sum(p["ms"] for p in phases.values())
        self.assertAlmostEqual(measured, sample["ms"], delta=max(1, sample["ms"] * 0.02))

    def check_skew_schedule(self, archive, cycles, varied=False, metered=False):
        """Require intact skewed workloads, load observations and matched execution order."""
        prior = read_json(CASE / "full-refresh.json")
        report = read_json(CASE / archive)
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        paths = ("skew_tail.py", "client_costs.py", "full-refresh.json", "current-overlap.json",
                 "retirement-allocations.json", "linux_spin.py")
        inputs = {p: sha(CASE / p) for p in paths}
        if varied:
            # Before adding the flat SDK pair and build admission option.
            inputs["skew_tail.py"] = "faea374c4f645a9842a75bb34e4250e20439ab2600ae7f7edce2bbad0c9f2a53"
            inputs["fanout_pages.py"] = sha(CASE / "fanout_pages.py")
        else:
            # Before the worker gained an optional cycle count for the page-size experiment.
            inputs["skew_tail.py"] = "8b912d8ce710c760f04b3f112d393f91fa008c04208eb35448791c72a3c6c092"
        if metered:
            for name in ("fanout_profile.py", "fanout-pages.json", "linux_phases.py", "LinuxPhases.cs",
                         "indexed_sources.py", "retirement.json"):
                inputs[name] = sha(CASE / name)
        if archive == "store-profile.json":
            for name in ("store_profile.py", "StoreTimeline.cs"):
                inputs[name] = sha(CASE / name)
        self.assertEqual(data["inputs"], inputs)
        for key in ("revision", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], prior["conditions"][key])
        self.check_monitored_pairs(data, prior, "skew", ("conventional", "compiled"), cycles, varied, metered)

    def test_utf8_flat(self):
        """Require the published adapter pair, shared counter executable and original flat changes."""
        for suffix in ("", "-repeat"):
            self.check_utf8_flat(suffix)

    def check_utf8_flat(self, suffix):
        """Keep both orders of each independent pair of flat fixtures."""
        prior = read_json(CASE / "utf8-refresh.json")
        report = read_json(CASE / f"utf8-flat{suffix}.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
        data = report["conditions"]
        baseline = prior["conditions"]
        for key in ("revision", "parent", "linuxImageId", "mongoImageId"):
            self.assertEqual(data[key], baseline[key])
        paths = ("utf8_flat.py", "skew_tail.py", "client_costs.py", "linux_spin.py", "utf8-refresh.json",
                 "current-overlap.json", "retirement-allocations.json")
        inputs = {p: sha(CASE / p) for p in paths}
        if not suffix:
            # First run used the old error label after launching each correctly named flat worker.
            previous = (CASE / "skew_tail.py").read_bytes().replace(
                b"{shape}{batch}{arm}-{step}", b"skew{batch}{arm}-{step}")
            inputs["skew_tail.py"] = sha256(previous).hexdigest()
        self.assertEqual(data["inputs"], inputs)
        variants = ("cohesive", "compiled")
        counter = data["hosts"]["compiled"]["LoadSearch.dll"]
        for arm in variants:
            self.assertEqual(data["hosts"][arm], baseline["hosts"][arm] | {"LoadSearch.dll": counter})
        self.check_monitored_pairs(data, prior, "flat", variants, 52)
        for row in data["runs"]:
            left, right = row["results"].values()
            for a, b in zip(left["samples"], right["samples"], strict=True):
                self.assertEqual((a["calls"], a["rows"]), (b["calls"], b["rows"]))

    def check_monitored_pairs(self, data, prior, shape, variants, cycles, varied=False, metered=False):
        """Match the verified operation sequence and enforce the paired CPU admission protocol."""
        frozen = {(r["arm"], r["step"]): r["samples"] for r in prior["conditions"]["runs"]
                  if r["shape"] == shape}
        self.assertEqual(set(data["hosts"]), set(variants))
        self.assertEqual(len(data["runs"]), 2 * (5 + cycles))
        for i, row in enumerate(data["runs"]):
            batch, step = divmod(i, 5 + cycles)
            size = 50
            if metered and step >= 5:
                size = (400, 800)[(step - 5 + batch) % 2]
            elif varied and step >= 5:
                order = [50, 100, 200, 400, 800]
                if batch:
                    order.reverse()
                rotation, position = divmod(step - 5, 5)
                size = order[(rotation + position) % 5]
            self.assertEqual((row["batch"], row["step"]), (batch, step))
            arms = list(variants)
            if (step % 4 in (1, 2)) != bool(batch):
                arms.reverse()
            self.assertEqual(list(row["results"]), arms)
            self.assertGreater(row["elapsedUs"], 0)
            for key in ("cpuUs", "ioUs", "memoryUs"):
                self.assertGreaterEqual(row[key], 0)
            windows = row["windows"]
            if step < 5 and shape == "skew":
                self.assertEqual(windows, [])
            else:
                self.assertTrue(1 <= len(windows) <= 12)
                self.assertTrue(all(0 <= w < 70 for w in windows[:-1]))
                self.assertTrue(0 <= windows[-1] <= 100)
                self.assertTrue(len(windows) == 12 or windows[-1] >= 70)
            for arm, result in row["results"].items():
                self.assertTrue(0 <= result["idle"] <= 100)
                expected = frozen[arm, min(step, 16)]
                for sample, old in zip(result["samples"], expected, strict=True):
                    for key in ("roots", "mode"):
                        self.assertEqual(sample[key], old[key])
                    if metered:
                        self.check_fanout_phases(sample, arm, size)
                    if varied:
                        self.assertEqual(sample["page"], size)
                    calls = sum(c["calls"] for c in old["costs"])
                    if size > 50 and old["mode"] != "move":
                        # One cursor probe after the final page, plus fixed transaction work.
                        pages = (old["roots"] + size - 1) // size
                        calls = 8 * pages + 4 if arm == "conventional" else 11 * pages + 5
                    self.assertEqual(sample["calls"], calls)
                    if step < 17 and size == 50:
                        self.assertEqual(sample["rows"], sum(c["rows"] for c in old["costs"]))
                    self.assertGreaterEqual(sample["sqlMs"], sample["writeMs"])
                    for key in ("ms", "allocated", "writeMs", "wal"):
                        self.assertGreater(sample[key], 0)
                    for key in ("userMs", "kernelMs", "jitMs", "pauseMs", "items"):
                        self.assertGreaterEqual(sample[key], 0)

    def test_document_allocations(self):
        """Require the published full workload, unchanged traffic and matching serialized lengths."""
        paths = ("document_allocations.py", "DocumentProbe.cs", "LinuxPhases.cs", "client_costs.py",
                 "fanout_profile.py", "linux_phases.py", "retirement.py", "linux_spin.py", "store-refresh.json",
                 "retirement.json", "retirement-allocations.json", "current-overlap.json", "store_refresh.py")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs["store_refresh.py"] = ORIGINAL_STORE_REFRESH
        for suffix in ("", "-reverse"):
            prior = read_json(CASE / f"store-refresh{suffix}.json")
            report = read_json(CASE / f"document-allocations{suffix}.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            baseline = prior["conditions"]
            self.assertEqual(data["inputs"], inputs)
            for key in ("revision", "reverse", "linuxImageId", "mongoImageId"):
                self.assertEqual(data[key], baseline[key])
            for arm, host in data["hosts"].items():
                original = baseline["hosts"][arm]
                self.assertEqual(set(host), set(original))
                changed = {"LoadSearch.dll"}
                if arm == "compiled":
                    changed.update({"Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll"})
                self.assertEqual({k for k in host if host[k] != original[k]}, changed)
            expected = {(r["shape"], r["step"]): r for r in baseline["runs"] if r["arm"] == "compiled"}
            lengths = {}
            for row, ref in zip(data["runs"], baseline["runs"], strict=True):
                for key in ("shape", "step", "arm"):
                    self.assertEqual(row[key], ref[key])
                if row["arm"] != "conventional":
                    ref = expected[row["shape"], row["step"]]
                for i, (sample, old) in enumerate(zip(row["samples"], ref["samples"], strict=True)):
                    self.assertEqual(sample["mode"], old["mode"])
                    self.assertEqual(sample["roots"], old["roots"])
                    # Current diagnostic IDs 39 and 40 omit the previous generation's insert.
                    traffic = sorted([{40: 39, 41: 40}.get(k, k), n, r] for k, n, r in self.traffic(old))
                    self.assertEqual(sample["traffic"], traffic)
                    pack = sample["packing"]
                    pages = (old["roots"] + 49) // 50
                    self.assertEqual((pack["Rows"], pack["Pages"]), (old["roots"], pages))
                    self.assertEqual(pack["Utf8"], row["arm"] == "compiled")
                    self.assertTrue(0 < pack["Bytes"] <= sample["allocated"])
                    self.assertGreater(pack["Payload"], 0)
                    self.assertEqual(sample["phases"]["json"]["calls"], pages)
                    self.assertNotIn("fallback", sample["phases"])
                    # Conventional arrays add two brackets and rows-1 commas per populated page.
                    length = pack["Payload"]
                    if row["arm"] == "conventional":
                        length -= pages + old["roots"]
                    key = row["shape"], row["step"], i
                    self.assertEqual(lengths.setdefault(key, length), length)

    def test_store_refresh(self):
        """Match published hosts, SQL calls and affected rows across both full schedules."""
        self.check_store_refresh("full-refresh", "store-refresh", "fc4c3e4ad167df96dc32accada4843c3af6a2ff1")

    def test_utf8_refresh(self):
        """Require identical SQL and hosts except for the production UTF-8 PostgreSQL adapter."""
        self.check_store_refresh("store-refresh", "utf8-refresh", "08cc2820f209d9a441bf48ecd062f5779caa88ff")

    def test_sorted_refresh(self):
        """Verify the SDK pin, both evidence digests and the Relations-only change."""
        pin = read_json(CASE / "sdk-baseline.json")
        revision = "cdf7180bf325fcb5dc68340dcdb2e91af9aec20b"
        self.assertEqual(pin["sdk"], revision)
        self.assertEqual(pin["arm"], "compiled")
        self.check_store_refresh("utf8-refresh", "sorted-refresh", revision)
        reports = ["sorted-refresh.json", "sorted-refresh-reverse.json"]
        self.assertEqual(sorted(pin["reports"]), sorted(reports))
        for name in reports:
            data = read_json(CASE / name)["conditions"]
            self.assertEqual(data["parent"], pin["parent"])
            evidence = pin["reports"][name]
            self.assertEqual(evidence["sha256"], sha(CASE / name))
            self.assertEqual(data["hosts"]["compiled"]["Cohesive.Relations.dll"], evidence["relationsSha256"])
            self.assertEqual(data["hosts"]["compiled"]["Cohesive.Adapters.Postgres.dll"], pin["postgresSha256"])
            for arm in ("conventional", "cohesive", "compiled"):
                cases = data["cases"]
                self.assertEqual(cases[f"{arm}_reference"], {"passed": CHECKS, "failed": None})
                self.assertEqual(cases[f"{arm}_drop_type"]["failed"], "chain")
                self.assertEqual(cases[f"{arm}_drop_move"]["failed"], "move")

    def test_first_publication(self):
        """Require all six fresh-start orders and match each arm's initial SQL volume."""
        full = read_json(CASE / "sorted-refresh.json")
        pin = read_json(CASE / "sdk-baseline.json")
        self.assertEqual(pin["firstPublicationSha256"], sha(CASE / "first-publication.json"))
        report = read_json(CASE / "first-publication.json")
        self.assertTrue(report["passed"])
        self.assertEqual(report["postgresImageId"], full["postgresImageId"])
        data = report["conditions"]
        for key in ("parent", "revision"):
            self.assertEqual(data[key], full["conditions"][key])
        paths = ("first_publication.py", "sorted-refresh.json", "retirement-allocations.json",
                 "current-overlap.json", "client_costs.py", "linux_spin.py", "skew_tail.py", "retirement.py")
        self.assertEqual(data["inputs"], {name: sha(CASE / name) for name in paths})
        initial = {(step["shape"], step["arm"]): step["samples"][0] for step in full["conditions"]["runs"]
                   if step["step"] == 0}
        arms = ("conventional", "cohesive", "compiled")
        self.assertEqual(len(data["runs"]), 12)
        for shape in ("flat", "skew"):
            rows = [row for row in data["runs"] if row["shape"] == shape]
            self.assertCountEqual([tuple(row["order"]) for row in rows], permutations(arms))
            self.assertCountEqual([row["batch"] for row in rows], range(6))
            for row in rows:
                self.assertTrue(row["windows"])
                self.assertCountEqual(row["results"], arms)
                for arm, sample in row["results"].items():
                    prior = initial[shape, arm]
                    for key in ("mode", "roots"):
                        self.assertEqual(sample[key], prior[key])
                    for key in ("calls", "rows"):
                        self.assertEqual(sample[key], sum(cost[key] for cost in prior["costs"]))
                    for key in ("ms", "allocated"):
                        self.assertGreater(sample[key], 0)
                    self.assertTrue(0 <= sample["idle"] <= 100)

    def check_store_refresh(self, source, target, revision):
        """Compare both rotations with the preceding SDK's corresponding operations."""
        transport_changed = target == "store-refresh"
        paths = ("store_refresh.py", "retirement.py", "linux_spin.py", "compiled_pages.py",
                 "fast_batches.py", "indexed_sources.py", "optimized-pages.json", f"{source}.json",
                 "current-overlap.json")
        inputs = {p: sha(CASE / p) for p in paths}
        if transport_changed:
            inputs["store_refresh.py"] = ORIGINAL_STORE_REFRESH
        elif target == "utf8-refresh":
            # Runner before adding the Relations-only comparison.
            inputs["store_refresh.py"] = "1c455c710f4fac57fd71cef10622d0a05b9f0afda3c280a9c9a45b91bd868d6a"
        select = "select $1, root, body::jsonb from unnest($2::text[], $3::text[]) d(root, body)"
        insert = 'insert into "public".cohesive_root_documents\n' + select
        writes = [insert + "\non conflict (scope, root) do update set body=excluded.body", insert]
        # Both orders copy the exact hosts from the first build. Only the schedule
        # and measured workload come from the corresponding forward/reverse report.
        hosts = read_json(CASE / f"{source}.json")["conditions"]["hosts"]
        for suffix in ("", "-reverse"):
            prior = read_json(CASE / f"{source}{suffix}.json")
            report = read_json(CASE / f"{target}{suffix}.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            original = prior["conditions"]
            self.assertEqual(data["revision"], revision)
            self.assertEqual(data["parent"], original["revision"])
            self.assertEqual(data["writes"], writes)
            self.assertEqual(data["inputs"], inputs)
            for key in ("reverse", "linuxImageId", "mongoImageId", "cases"):
                self.assertEqual(data[key], original[key])
            names = ["Cohesive.Adapters.Postgres.dll"]
            if target == "sorted-refresh":
                names = ["Cohesive.Relations.dll"]
            elif transport_changed:
                names.append("Cohesive.Relations.dll")
            changed = {k: data["hosts"]["compiled"][k] for k in names}
            for kind in ("", "checks"):
                control = "conventional" + kind
                parent = hosts["compiled" + kind]
                self.assertEqual(data["hosts"][control], hosts[control])
                self.assertEqual(data["hosts"]["cohesive" + kind], parent)
                self.assertEqual(data["hosts"]["compiled" + kind], parent | changed)
                for name in names:
                    self.assertNotEqual(changed[name], parent[name])
            reference = {(r["shape"], r["step"]): r for r in original["runs"] if r["arm"] == "compiled"}
            for step, old in zip(data["runs"], original["runs"], strict=True):
                for key in ("shape", "step", "arm"):
                    self.assertEqual(step[key], old[key])
                if step["arm"] != "conventional":
                    old = reference[step["shape"], step["step"]]
                # The array transport changed SQL once. UTF-8 keeps the same statement IDs.
                ids = {16: 40, 39: 41} if transport_changed and step["arm"] == "compiled" else {}
                for sample, previous in zip(step["samples"], old["samples"], strict=True):
                    for key in ("mode", "roots"):
                        self.assertEqual(sample[key], previous[key])
                    expected = sorted((ids.get(i, i), calls, rows) for i, calls, rows in self.traffic(previous))
                    self.assertEqual(self.traffic(sample), expected)
                    for key in ("ms", "allocated"):
                        self.assertGreater(sample[key], 0)
                    for key in ("userMs", "kernelMs"):
                        self.assertGreaterEqual(sample[key], 0)

    def test_full_refresh(self):
        """Match the original workload with only the direct move lookup removed on the new SDK."""
        paths = ("full_refresh.py", "retirement.py", "linux_spin.py", "compiled_pages.py",
                 "fast_batches.py", "optimized-pages.json", "fast-batches.json", "current-overlap.json")
        baseline = read_json(CASE / "optimized-pages.json")["conditions"]
        fast = read_json(CASE / "fast-batches.json")["conditions"]
        replacements = {name: fast["hosts"]["compiled"][name]
                        for name in ("Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll")}
        for suffix in ("", "-reverse"):
            prior = read_json(CASE / f"optimized-pages{suffix}.json")
            report = read_json(CASE / f"full-refresh{suffix}.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], prior["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            self.assertEqual(data["revision"], fast["revision"])
            self.assertEqual(data["parent"], baseline["revision"])
            for key in ("reverse", "linuxImageId", "mongoImageId", "cases"):
                self.assertEqual(data[key], prior["conditions"][key])
            for kind in ("", "checks"):
                control = "conventional" + kind
                original = baseline["hosts"]["compiled" + kind]
                self.assertEqual(data["hosts"][control], baseline["hosts"][control])
                self.assertEqual(data["hosts"]["cohesive" + kind], original)
                self.assertEqual(data["hosts"]["compiled" + kind], original | replacements)
            expected = prior["conditions"]["runs"]
            # The optimized arm from the last comparison is the baseline for both SDKs.
            sdk = {(r["shape"], r["step"]): r for r in expected if r["arm"] == "compiled"}
            for step, old in zip(data["runs"], expected, strict=True):
                for key in ("shape", "step", "arm"):
                    self.assertEqual(step[key], old[key])
                if old["arm"] == "cohesive":
                    old = sdk[old["shape"], old["step"]]
                for sample, previous in zip(step["samples"], old["samples"], strict=True):
                    for key in ("mode", "roots"):
                        self.assertEqual(sample[key], previous[key])
                    traffic = self.traffic(previous)
                    if step["arm"] == "compiled" and previous["mode"] == "move":
                        traffic.remove((34, 2, 1))
                    self.assertEqual(self.traffic(sample), traffic)
                    for key in ("ms", "allocated"):
                        self.assertGreater(sample[key], 0)
                    for key in ("userMs", "kernelMs"):
                        self.assertGreaterEqual(sample[key], 0)
                    for cost in sample["costs"]:
                        self.assertGreaterEqual(cost["walBytes"], 0)

    def test_optimized_pages(self):
        """Verify both orders of the combined SDK change and the exact fresh-only insert boundary."""
        self.check_page_comparison("page-collections", "optimized-pages", "da740d575fa16681632933c41e4a13a15d5c9fe5",
                                   sha(CASE / "page_setup.py"), fresh=True)

    def check_page_comparison(self, source, result, revision, runner_hash, fresh=False):
        """Require identical application hosts, workload, controls and matched SQL row counts."""
        paths = ("retirement.py", source + ".json", "linux_spin.py", "compiled_pages.py", "current-overlap.json")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs["page_setup.py"] = runner_hash
        libraries = {"Cohesive.Relations.dll"}
        if fresh:
            libraries.update(("Cohesive.dll", "Cohesive.Adapters.Postgres.dll"))
            statements = read_json(CASE / "current-overlap.json")["conditions"]["statements"]
            insert = len(statements)
        for suffix in ("", "-reverse"):
            previous = read_json(CASE / f"{source}{suffix}.json")
            report = read_json(CASE / f"{result}{suffix}.json")
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], previous["postgresImageId"])
            data = report["conditions"]
            prior = previous["conditions"]
            for key in ("reverse", "linuxImageId", "mongoImageId", "cases"):
                self.assertEqual(data[key], prior[key])
            self.assertEqual(data["revision"], revision)
            self.assertEqual(data["parent"], prior["revision"])
            self.assertEqual(data["inputs"], inputs)
            hosts = data["hosts"]
            original = read_json(CASE / (source + ".json"))["conditions"]["hosts"]
            for kind in ("", "checks"):
                self.assertEqual(hosts["conventional" + kind], original["conventional" + kind])
                base = hosts["cohesive" + kind]
                self.assertEqual(base, original["compiled" + kind])
                candidate = hosts["compiled" + kind]
                for library in libraries:
                    self.assertNotEqual(candidate[library], base[library])
                self.assertEqual(candidate, base | {key: hosts["compiled"][key] for key in libraries})
            if fresh:
                trial = read_json(CASE / "fresh-scan.json")["conditions"]["runs"][1]["write"]["query"]
                self.assertEqual(data["freshInsert"], trial.strip().replace("cohesive_root_source_documents",
                                                                          "cohesive_root_documents"))
            for step, old in zip(data["runs"], prior["runs"], strict=True):
                for key in ("shape", "step", "arm"):
                    self.assertEqual(step[key], old[key])
                for sample, expected in zip(step["samples"], old["samples"], strict=True):
                    self.assertEqual((sample["mode"], sample["roots"]), (expected["mode"], expected["roots"]))
                    traffic = self.traffic(expected)
                    if fresh and step["arm"] == "compiled" and step["step"] < 5:
                        # A new generation starts empty. Incremental changes must still use upserts.
                        self.assertIn((16, 2000, 100000), traffic)
                        traffic.remove((16, 2000, 100000))
                        traffic.append((insert, 2000, 100000))
                    self.assertEqual(self.traffic(sample), traffic)
                    self.assertGreater(sample["ms"], 0)
                    self.assertGreater(sample["allocated"], 0)
                    self.assertGreaterEqual(sample["userMs"] + sample["kernelMs"], 0)

    @staticmethod
    def traffic(sample):
        """Ignore timing and WAL variance while retaining every statement's calls and rows."""
        return sorted((c["statement"], c["calls"], c["rows"]) for c in sample["costs"])

    def test_generation_retirement(self):
        """Match both orders to the original roots, SQL calls, write counts and fault verdicts."""
        linux = read_json(CASE / "linux-spin.json")
        baseline = linux["conditions"]
        control = read_json(CASE / "current-overlap.json")["conditions"]
        expected = {(r["shape"], r["step"], r["arm"]): r["samples"] for r in control["runs"]}
        cases = dict(baseline["cases"])
        cases.update({k.replace("cohesive_", "compiled_"): v for k, v in baseline["cases"].items()
                      if k.startswith("cohesive_")})
        names = ("conventional", "cohesive", "compiled")
        paths = ("retirement.py", "compiled_pages.py", "linux_spin.py", "current_scale.py", "reference_scale.py",
                 "Scale.cs", "ScaleCycles.cs", "linux-spin.json", "current-overlap.json")

        for reverse, file in enumerate(("retirement.json", "retirement-reverse.json")):
            report = read_json(CASE / file)
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], linux["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            self.assertEqual(data["parent"], read_json(CASE / "compiled-pages.json")["conditions"]["revision"])
            self.assertEqual(data["revision"], "c666e9551dac4692c626f94e2c7cf4e21910b723")
            self.assertEqual(data["cases"], cases)
            for key in ("linuxImageId", "mongoImageId"):
                self.assertEqual(data[key], baseline[key])
            for name in names:
                for suffix in ("", "checks"):
                    source = "cohesive" if name == "compiled" else name
                    config = "LoadSearch.runtimeconfig.json"
                    self.assertEqual(data["hosts"][name + suffix][config],
                                     baseline["manifests"][source + suffix][config])
            self.assertIs(data["reverse"], bool(reverse))
            schedule = []
            for shape in ("flat", "skew"):
                for step in range(17):
                    order = list(names)
                    for _ in range(step % 3):
                        order.append(order.pop(0))
                    if (shape == "skew") != bool(reverse):
                        order.reverse()
                    schedule.extend((shape, step, arm) for arm in order)
            self.assertEqual([(r["shape"], r["step"], r["arm"]) for r in data["runs"]], schedule)
            for r in data["runs"]:
                source = "cohesive" if r["arm"] == "compiled" else r["arm"]
                prior = expected[r["shape"], r["step"], source]
                for sample, old in zip(r["samples"], prior, strict=True):
                    self.assertEqual((sample["mode"], sample["roots"]), (old["mode"], old["roots"]))
                    self.assertEqual(self.traffic(sample), self.traffic(old))
                    self.assertGreater(sample["ms"], 0)
                    self.assertGreater(sample["allocated"], 0)
                    self.assertGreaterEqual(sample["userMs"] + sample["kernelMs"], 0)

    def test_compiled_pages(self):
        """Check both schedules, controls and host identity without pinning timing results."""
        original = read_json(CASE / "linux-spin.json")
        baseline = original["conditions"]
        paths = ("compiled_pages.py", "linux_phases.py", "LinuxPhases.cs", "linux_spin.py",
                 "linux-spin.json", "current-overlap.json")
        cases = dict(baseline["cases"])
        cases.update({k.replace("cohesive_", "compiled_"): v for k, v in baseline["cases"].items()
                      if k.startswith("cohesive_")})
        names = ("conventionalzero", "cohesivezero", "compiledzero",
                 "conventionalmeter", "cohesivemeter", "compiledmeter")
        orders = ("012345", "015243", "120354", "231405", "342510")
        for reverse, file in enumerate(("compiled-pages.json", "compiled-pages-reverse.json")):
            report = read_json(CASE / file)
            self.assertTrue(report["passed"])
            self.assertEqual(report["postgresImageId"], original["postgresImageId"])
            data = report["conditions"]
            self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
            self.assertEqual(data["parent"], baseline["revision"])
            self.assertEqual(data["revision"], "5a63c720f5207b26485b68ec32b0f98237f7819a")
            self.assertEqual(data["cases"], cases)
            for key in ("linuxImageId", "mongoImageId"):
                self.assertEqual(data[key], baseline[key])
            for suffix in ("checks", "zero"):
                host = data["hosts"][suffix]
                prior = baseline["manifests"]["cohesive" + suffix]
                self.assertNotEqual(host["Cohesive.Relations.dll"], prior["Cohesive.Relations.dll"])
                changed = {"Cohesive.Relations.dll", "Cohesive.dll", "Cohesive.Adapters.Postgres.dll"}
                self.assertEqual(host, prior | {key: host[key] for key in changed})
            self.assertIs(data["reverse"], bool(reverse))
            self.assertEqual([(r["step"], r["arm"]) for r in data["runs"]],
                             [(step, names[int(i)]) for step, order in enumerate(orders)
                              for i in (reversed(order) if reverse else order)])
            self.check_phase_samples(data["runs"], baseline)

    def check_phase_samples(self, runs, baseline):
        """Require the same traffic and phase coverage for all Linux projection variants."""
        expected = {(r["arm"], r["step"]): self.traffic(r) for r in baseline["runs"] if r["shape"] == "skew"}
        for sample in runs:
            self.assertEqual((sample["mode"], sample["roots"]), ("rebuild", 100000))
            arm = sample["arm"]
            control = arm.replace("meter", "zero").replace("compiled", "cohesive")
            self.assertEqual(self.traffic(sample), expected[control, sample["step"]])
            if arm.endswith("zero"):
                self.assertNotIn("phases", sample)
                continue
            phases = sample["phases"]
            calls = dict(source=2001, projection=2000, pack=2000, write=4000, control=2002)
            if control == "cohesivezero":
                calls.update(source=6001, binding=6000, write=2000)
            self.assertEqual({k: v["calls"] for k, v in phases.items()}, calls)
            for phase in phases.values():
                self.assertGreater(phase["cpuMs"], 0)
                self.assertGreater(phase["ms"], 0)
            self.assertAlmostEqual(sum(v["ms"] for v in phases.values()), sample["ms"], delta=10)
            # Linux user and system time are reported separately at a coarser resolution.
            self.assertAlmostEqual(sum(v["cpuMs"] for v in phases.values()),
                                   sample["userMs"] + sample["kernelMs"], delta=40)

    def test_linux_retirement(self):
        """Check the rollback experiment exercised the document cascade in opposing orders."""
        stores = read_json(CASE / "linux-phases-reverse.json")["conditions"]["retirement"]
        self.assertEqual(set(stores), {"cohesivezero", "cohesivemeter"})
        for name, store in stores.items():
            order = [True, False, False, True, True, False]
            if name == "cohesivemeter":
                order = [not value for value in order]
            self.assertEqual([t["enabled"] for t in store["trials"]], order)
            for trial in store["trials"]:
                triggers = trial["triggers"]
                documents = [t for t in triggers if t["Constraint Name"] == "cohesive_root_documents_scope_fkey"]
                self.assertEqual([t["Calls"] for t in documents], [1])
                dependency = [t for t in triggers if t["Constraint Name"] == store["constraint"]]
                self.assertEqual([t["Calls"] for t in dependency], [100000] if trial["enabled"] else [])
                self.assertGreater(trial["ms"], 0)

    def test_linux_spin(self):
        """Verify Linux runtime provenance, both paired builds and the archived Mac schedule."""
        report = read_json(CASE / "linux-spin.json")
        self.check_spin_schedule(report)
        mac = read_json(CASE / "spin-comparison.json")
        data = report["conditions"]
        inputs = {p: sha(CASE / p) for p in ("spin-comparison.json", "current-overlap.json")}
        inputs.update(HISTORY["beforeReverseSpin"]["inputs"])
        self.assertEqual(data["inputs"], inputs)
        self.assertEqual(report["postgresImageId"], mac["postgresImageId"])
        self.assertEqual(data["mongoImageId"], mac["conditions"]["mongoImageId"])
        self.assertIn("linux-arm64", data["dotnetInfo"])
        self.assertIn(mac["conditions"]["dotnet"], data["dotnetInfo"])
        self.assertTrue(data["linuxImageId"].startswith("sha256:"))
        self.assertGreater(data["cpus"], 0)
        hosts = data["manifests"]
        config = "LoadSearch.runtimeconfig.json"
        for arm in ("conventional", "cohesive"):
            self.assertIn("LoadSearch.dll", hosts[arm])
            self.assertIn("LoadSearch.dll", hosts[arm + "checks"])
            zero = hosts[arm + "zero"]
            self.assertNotEqual(hosts[arm][config], zero[config])
            self.assertEqual(hosts[arm] | {config: zero[config]}, zero)
        self.assertEqual([(r["shape"], r["step"], r["arm"]) for r in data["runs"]],
                         [(r["shape"], r["step"], r["arm"]) for r in mac["conditions"]["runs"]])

    def test_linux_reverse_spin(self):
        """Require a fresh run of the same binaries with every four-worker block reversed."""
        first = read_json(CASE / "linux-spin.json")
        report = read_json(CASE / "linux-spin-reverse.json")
        self.check_spin_schedule(report)
        self.assertEqual(report["postgresImageId"], first["postgresImageId"])
        data = report["conditions"]
        self.assertTrue(data["reverse"])
        paths = ("linux_spin.py", "spin_comparison.py", "spin-comparison.json", "current-overlap.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        for key in ("manifests", "linuxImageId", "mongoImageId", "kernel", "cpus", "dotnetInfo"):
            self.assertEqual(data[key], first["conditions"][key])
        runs = first["conditions"]["runs"]
        expected = [(r["shape"], r["step"], r["arm"]) for i in range(0, len(runs), 4)
                    for r in reversed(runs[i:i + 4])]
        self.assertEqual([(r["shape"], r["step"], r["arm"]) for r in data["runs"]], expected)

    def check_spin_schedule(self, report):
        """Check all four conditions against the original qualifications and SQL workload."""
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["revision"], "a842a19ec2367579bfa581303bb7251c61a6e043")
        self.assertEqual(data["spinKey"], "System.Threading.ThreadPool.UnfairSemaphoreSpinLimit")
        control = read_json(CASE / "current-overlap.json")["conditions"]
        self.assertEqual(data["cases"], control["cases"])
        arms = {"conventional", "cohesive", "conventionalzero", "cohesivezero"}
        runs = data["runs"]
        self.assertEqual(len(runs), 40)
        for shape in ("flat", "skew"):
            orders = []
            for step in range(5):
                group = [r for r in runs if r["shape"] == shape and r["step"] == step]
                self.assertEqual(len(group), 4)
                self.assertEqual({r["arm"] for r in group}, arms)
                if step:
                    orders.append([r["arm"] for r in group])
                traffic = {}
                for sample in group:
                    self.assertEqual((sample["mode"], sample["roots"]), ("rebuild", 100000))
                    for key in ("userMs", "kernelMs", "ms", "allocated"):
                        self.assertGreater(sample[key], 0)
                    traffic[sample["arm"]] = sorted(
                        (c["statement"], c["calls"], c["rows"]) for c in sample["costs"])
                for arm in ("conventional", "cohesive"):
                    self.assertEqual(traffic[arm], traffic[arm + "zero"])
                    expected, = (r["samples"][0] for r in control["runs"]
                                 if r["shape"] == shape and r["step"] == step and r["arm"] == arm)
                    self.assertEqual(traffic[arm], sorted(
                        (c["statement"], c["calls"], c["rows"]) for c in expected["costs"]))
            for position in zip(*orders):
                self.assertEqual(set(position), arms)
            neighbors = [pair for order in orders for pair in zip(order, order[1:])]
            self.assertCountEqual(neighbors, permutations(arms, 2))

    def test_client_stacks(self):
        """Match trace coverage to verified replacements without asserting a performance result."""
        managed = read_json(CASE / "client-stacks.json")
        native = read_json(CASE / "native-stacks.json")
        stacks = read_json(CASE / "stack-samples.json")
        baseline = read_json(CASE / "qualified.json")["conditions"]["cases"]
        for report in (managed, native):
            self.assertTrue(report["passed"])
            data = report["conditions"]
            self.assertEqual(data["revision"], "a842a19ec2367579bfa581303bb7251c61a6e043")
            self.assertEqual(data["cases"], {"candidate_" + key: baseline["cohesive_" + key]
                                             for key in ("reference", "drop_type", "drop_move")})
            for run in data["runs"]:
                self.assertEqual(len(run["samples"]), 3)
                for sample in run["samples"]:
                    self.assertEqual((sample["mode"], sample["roots"]), ("rebuild", 100000))
                    for key in ("userMs", "kernelMs", "ms"):
                        self.assertGreater(sample[key], 0)
        for data, paths in (
            (managed["conditions"], ("client_stacks.py", "page-positions.json", "reference_scale.py",
                                     "child_latency.py", "allocations.py", "allocations/Allocations.csproj")),
            (native["conditions"], ("native_stacks.py", "client-stacks.json")),
            (stacks, ("client-stacks.json", "native-stacks.json", "ClientStacks.cs", "summarize_stacks.py")),
        ):
            self.assertEqual(data["inputs"], {path: sha(CASE / path) for path in paths})
        runs = managed["conditions"]["runs"]
        self.assertEqual([r["shape"] for r in runs], ["flat", "skew"])
        for run in runs:
            trace = stacks["managed"][run["shape"]]
            self.assertEqual(trace["lost"], 0)
            for window, sample in zip(trace["windows"], run["samples"], strict=True):
                self.assertAlmostEqual(window["ms"], sample["ms"], delta=10)
                self.assertGreater(window["external"], 0)
                self.assertGreater(window["managed"], 0)
                self.assertEqual(sum(g["count"] for g in window["groups"]), window["managed"])
        runs = native["conditions"]["runs"]
        self.assertEqual([(r["shape"], r["spinLimit"]) for r in runs],
                         [("flat", None), ("flat", 0), ("skew", 0), ("skew", None)])
        for run in runs:
            name = run["shape"] + ("default" if run["spinLimit"] is None else "zero")
            for trace, sample in zip(stacks["native"][name], run["samples"][1:], strict=True):
                self.assertGreaterEqual(sample["ms"], 6500)
                self.assertGreaterEqual(trace["lastMs"] - trace["firstMs"], 4000)
                self.assertEqual(sum(trace["threads"].values()), trace["samples"])
                self.assertLessEqual(trace["yieldCount"] + trace["spinCount"], trace["samples"])
                self.assertLessEqual(sum(trace["topLeaves"].values()), trace["samples"])

    def test_page_cpu(self):
        """Require verified documents, full phase coverage and alternating detail on both fixtures."""
        report = read_json(CASE / "page-cpu.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["revision"], "a842a19ec2367579bfa581303bb7251c61a6e043")
        paths = ("page_cpu.py", "PageCpu.cs", "page-positions.json", "reference_scale.py", "child_latency.py")
        self.assertEqual(data["inputs"], {path: sha(CASE / path) for path in paths})
        baseline = read_json(CASE / "qualified.json")["conditions"]["cases"]
        self.assertEqual(data["cases"], {"candidate_" + k: baseline["cohesive_" + k]
                                         for k in ("reference", "drop_type", "drop_move")})
        schedule = [(shape, i) for shape in ("flat", "skew") for i in range(5)]
        self.assertEqual([(r["shape"], r["step"]) for r in data["runs"]], schedule)
        for run in data["runs"]:
            self.assertEqual((run["mode"], run["roots"]), ("rebuild", 100000))
            cpu = run["cpu"]
            phases = cpu["threadMs"]
            self.assertEqual({k: v["calls"] for k, v in phases.items()}, dict(
                setupAndRoots=2000, requests=4000, bind=22000, attach=22000,
                prepareProjection=2000, projection=2000))
            self.assertGreater(cpu["processMs"], sum(v["ms"] for v in phases.values()))
            detail = cpu["elapsedMs"]
            for value in (*phases.values(), *detail.values()):
                self.assertGreater(value["ms"], 0)
            if run["step"] % 2 != int(run["shape"] == "flat"):
                self.assertEqual(detail, {})
                continue
            rows = detail["convert"]["calls"]
            self.assertGreater(rows, 900000)
            self.assertEqual({k: v["calls"] for k, v in detail.items()}, dict(
                empty=rows, convert=rows, validateInput=rows, store=rows, lookups=900000,
                slotContractsAndReads=900000, validateOutput=900000, childDto=800000, rootDto=100000))

    def test_page_positions(self):
        """Require typed execution for both the tuple and page position implementations."""
        snapshot = "5b5033c00766788f54f8c92de912647528fd3ab6"
        positions = "a842a19ec2367579bfa581303bb7251c61a6e043"
        self.check_current_pair("page-positions.json", snapshot, positions, typed_arm="both", direct=True)
        self.check_current_pair("page-positions-reverse.json", positions, snapshot, typed_arm="both", direct=True)

    def check_current_pair(self, filename, parent, candidate, *, typed_arm=None, direct=False):
        """Check the revision order, behavioral verdicts and SQL traffic against the frozen schedule."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        original = read_json(CASE / "current-overlap.json")
        self.assertEqual(report["postgresImageId"], original["postgresImageId"])
        baseline = original["conditions"]
        data = report["conditions"]
        self.assertEqual(data["mongoImageId"], baseline["mongoImageId"])
        self.assertEqual(data["revisions"], dict(parent=parent, candidate=candidate))
        paths = ("current_pair.py", "current-overlap.json", "references/current/Cohesive.cs")
        self.assertEqual(data.get("typedArm"), typed_arm)
        self.assertIs(data.get("requireDirect", False), direct)
        expected = {path: sha(CASE / path) for path in paths}
        if typed_arm is None:
            expected["current_pair.py"] = HISTORY["beforeTypedPages"]["inputs"]["current_pair.py"]
        elif not direct:
            expected["current_pair.py"] = HISTORY["beforeImmutablePages"]["inputs"]["current_pair.py"]
        elif typed_arm != "both":
            expected["current_pair.py"] = HISTORY["beforePagePositions"]["inputs"]["current_pair.py"]
        self.assertEqual(data["inputs"], expected)
        for arm in ("parent", "candidate"):
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(data["cases"][arm + "_" + mode], baseline["cases"]["cohesive_" + mode])
        self.check_source_runs(dict(data, statements=baseline["statements"]), baseline,
                               "parent", "candidate", both_direct=True)

        runs = data["runs"]
        for left, right in zip(runs[::2], runs[1::2], strict=True):
            for a, b in zip(left["samples"], right["samples"], strict=True):
                self.assertEqual(self.traffic(a), self.traffic(b))

    def test_current_scale(self):
        """Check both fresh qualifications and the promoted four-provider binding on both fixtures."""
        self.check_current_scale("current-scale.json", HISTORY["beforeConventionalOverlap"]["inputs"])

    def test_current_overlap(self):
        """Require the control to change only the conventional binding and preserve the schedule."""
        control = self.check_current_scale("current-overlap.json", {})
        original = read_json(CASE / "current-scale.json")
        for key in ("postgresImageId", "postgresImage"):
            self.assertEqual(control[key], original[key])
        data = control["conditions"]
        for key in ("mongoImageId", "dotnet"):
            self.assertEqual(data[key], original["conditions"][key])
        self.assertTrue(data["overlap"])
        self.assertEqual(data["conventional"], "4694000abe66404a3b20a60968fd47219254118bc0ba43f357ef5ee041e4fdca")
        self.assertNotEqual(data["conventional"], data["inputs"]["references/Conventional.cs"])

    def check_current_scale(self, filename, archive):
        """Validate the runner, controls, per-page commits, direct lookups and document writes."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        data = report["conditions"]
        providers = read_json(CASE / "provider-batches.json")["conditions"]
        self.assertEqual(data["revision"], providers["revisions"]["candidate"])
        self.assertEqual(data["cases"], read_json(CASE / "qualified.json")["conditions"]["cases"])
        reference = "references/current/Cohesive.cs"
        paths = ("current_scale.py", "reference_scale.py", "indexed_sources.py", "scale_cycles.py",
                 "ScaleCycles.cs", "Scale.cs", "RebuildCosts.cs", "child_latency.py", "compare.py",
                 "qualify.py", "typescript_compare.py", "qualified.json", "references/Conventional.cs", reference)
        self.assertEqual(data["inputs"], {path: archive.get(path, sha(CASE / path)) for path in paths})
        self.assertEqual(data["inputs"][reference], providers["bindings"]["overlap"])
        prior = read_json(CASE / "reference-scale.json")["conditions"]
        self.check_source_runs(data, prior, "conventional", "cohesive")
        for step in data["runs"]:
            if step["arm"] == "cohesive":
                for sample in step["samples"]:
                    commits = [c["calls"] for c in sample["costs"]
                               if data["statements"][c["statement"]].lower() == "commit"]
                    self.assertEqual(commits, [2002 if sample["mode"] == "rebuild" else 1])
        return report

    def test_reference_scale(self):
        """Match both uninstrumented references to the verified workload and page schedule."""
        report = read_json(CASE / "reference-scale.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        prior = read_json(CASE / "scale-cycles.json")["conditions"]
        self.assertEqual(data["revision"], prior["revisions"]["candidate"])
        paths = ("reference_scale.py", "scale_cycles.py", "ScaleCycles.cs", "Scale.cs", "RebuildCosts.cs",
                 "child_latency.py", "compare.py", "qualify.py", "typescript_compare.py", "qualified.json",
                 "refresh-qualification.json", "references/Conventional.cs", "references/Cohesive.cs")
        self.assertEqual(data["inputs"], {path: sha(CASE / path) for path in paths})
        labels = {"parent": "conventional", "candidate": "cohesive"}
        for step, previous in zip(data["runs"], prior["runs"], strict=True):
            self.assertEqual((step["shape"], step["step"], step["arm"]),
                             (previous["shape"], previous["step"], labels[previous["arm"]]))
            for sample, expected in zip(step["samples"], previous["samples"], strict=True):
                self.assertEqual((sample["mode"], sample["roots"]), (expected["mode"], expected["roots"]))
                self.assertGreater(sample["allocated"], 0)
                self.assertGreater(sample["ms"], 0)
                self.check_reference_statements(sample, step["arm"], data["statements"])

    def check_reference_statements(self, sample, arm, statements):
        """Require the same document writes and distinguish reverse lookup from direct ownership."""
        costs = [(statements[c["statement"]].lower(), c) for c in sample["costs"]]
        roots = sample["roots"]
        pages = (roots + 49) // 50
        rebuild = sample["mode"] == "rebuild"
        cohesive = arm == "cohesive"
        inserts = [c for sql, c in costs if sql.startswith("insert into") and "documents" in sql]
        self.assertEqual([(c["calls"], c["rows"]) for c in inserts], [(pages, roots)])
        commits, = [c for sql, c in costs if sql == "commit"]
        self.assertEqual(commits["calls"], pages + 1 + int(cohesive) if rebuild else 1)
        if cohesive:
            self.check_scale_sql(dict(sample, trace={"costs": sample["costs"]}), statements)
        else:
            self.assertFalse(any("cohesive_root_dependencies" in sql for sql, _ in costs))
            lookups = [c for sql, c in costs if sql.startswith("select distinct s.load_id")]
            if rebuild or sample["mode"] == "move":
                self.assertEqual(lookups, [])
            else:
                self.assertEqual([(c["calls"], c["rows"]) for c in lookups], [(pages + 1, roots)])

    def test_scale_cycles(self):
        """Require balanced order, stable generations and exact fan-out after both moves."""
        report = read_json(CASE / "scale-cycles.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "refresh-scale.json")["conditions"]
        self.assertEqual(data["revisions"], baseline["revisions"])
        paths = ("scale_cycles.py", "ScaleCycles.cs", "Scale.cs", "PageLatency.cs", "GenerationProbe.cs",
                 "RebuildCosts.cs", "refresh-scale.json", "scale.json", "child_latency.py", "persistence.py")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs["scale_cycles.py"] = HISTORY["cycleRunner"]["sha256"]
        self.assertEqual(data["inputs"], inputs)
        arms = ("parent", "candidate")
        expected = [(shape, step, arm) for index, shape in enumerate(("flat", "skew")) for step in range(17)
                    for arm in (arms if (index + step) % 2 == 0 else arms[::-1])]
        self.assertEqual([(r["shape"], r["step"], r["arm"]) for r in data["runs"]], expected)
        for run in data["runs"]:
            original = next(r for r in baseline["runs"] if (r["arm"], r["shape"]) == (run["arm"], run["shape"]))
            low, mid, busy = [original["sizes"][i]["owners"] for i in (0, 250, -1)]
            if run["step"] < 5:
                sample, = run["samples"]
                self.assertEqual((sample["mode"], sample["roots"]), ("rebuild", 100000))
                trace = sample["trace"]
                self.assertEqual(trace["generation"], run["step"] + 1)
                self.assertEqual(trace["retire"]["rows"], int(run["step"] > 0))
                self.assertEqual(trace["after"]["digest"], original["samples"][0]["trace"]["after"]["digest"])
                self.assertEqual(trace["after"]["generations"], 1)
                self.assertEqual("statistics" in trace, run["arm"] == "candidate")
                self.assertEqual("statistics" in sample["timing"]["phases"], run["arm"] == "candidate")
            else:
                self.assertEqual([(s["mode"], s["roots"]) for s in run["samples"]],
                                 [("move", 1), ("vacated", low - 1), ("joined", mid + 1), ("move", 1),
                                  ("restored", low), ("middle", mid), ("busy", busy)])
            for sample in run["samples"]:
                trace = sample["trace"]
                pages = (sample["roots"] + 49) // 50
                self.assertEqual(sample["timing"]["pages"], pages)
                self.assertEqual(trace["commit"]["calls"], pages + 2 if sample["mode"] == "rebuild" else 1)
                self.assertEqual(trace["document"]["rows"], sample["roots"])
                self.assertEqual(trace["dependency"]["calls"], pages)
                changed = sample["mode"] in ("move", "rebuild")
                self.assertEqual(trace["dependency"]["rows"], sample["roots"] if changed else 0)
                if sample["mode"] != "rebuild":
                    self.assertEqual(trace["reverse"]["rows"], sample["roots"])
                    if run["arm"] == "candidate" and not changed:
                        self.assertEqual(trace["dependency"]["walBytes"], 0)

    def test_publication_statistics_and_prefilter(self):
        """Verify both qualified SDK builds, matched changes and generation-level evidence."""
        self.check_refresh_scale("refresh", "7db37a747197dc4debd16597be0543b98386d29a")
        self.check_refresh_scale("refresh-skip", "4a80306fa11b8546fab80d0a1e7fdcb8a9d7a47a")

    def check_refresh_scale(self, prefix, revision):
        """Validate the initial skip-locked run and bounded-wait rerun against their own pins."""
        qualification = read_json(CASE / f"{prefix}-qualification.json")
        self.assertTrue(qualification["passed"])
        pair = qualification["conditions"]
        self.assertTrue(pair["groupedBaseline"])
        self.assertTrue(pair["diagnostics"])
        self.assertEqual(pair["inputs"], {path: sha(CASE / path) for path in pair["inputs"]})
        cases = read_json(CASE / "qualified.json")["conditions"]["cases"]
        for arm in ("parent", "candidate"):
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(pair["cases"][f"{arm}_{mode}"], cases[f"cohesive_{mode}"])
        report = read_json(CASE / f"{prefix}-scale.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        source = read_json(CASE / "scale.json")["conditions"]
        self.assertEqual(data["revisions"], pair["revisions"])
        self.assertEqual(data["revisions"]["parent"], source["revision"])
        self.assertEqual(data["revisions"]["candidate"], revision)
        paths = ("refresh_scale.py", "refresh-qualification.json", "scale.json", "scale.py")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs["refresh-qualification.json"] = sha(CASE / f"{prefix}-qualification.json")
        self.assertEqual(data["inputs"], inputs)
        self.assertEqual([(r["shape"], r["arm"]) for r in data["runs"]],
                         [("flat", "parent"), ("flat", "candidate"), ("skew", "candidate"), ("skew", "parent")])
        for run in data["runs"]:
            original = next(r for r in source["runs"] if r["shape"] == run["shape"] and r["count"] == 100000)
            self.assertEqual(run["count"], original["count"])
            self.assertEqual(run["sizes"], original["sizes"])
            for s, expected in zip(run["samples"], original["samples"], strict=True):
                for key in ("mode", "key", "roots"):
                    self.assertEqual(s[key], expected[key])
                self.check_scale_sql(s, data["statements"])
                if s["mode"] == "rebuild":
                    result = s["trace"]["after"]
                    for key in ("digest", "roots", "memberships", "generations", "documents"):
                        self.assertEqual(result[key], expected["trace"]["after"][key])
                    analyses = [c for c in s["trace"]["costs"]
                                if data["statements"][c["statement"]].lower().startswith("analyze")]
                    self.assertEqual(sum(c["calls"] for c in analyses), int(run["arm"] == "candidate"))
                    if run["arm"] == "candidate" and prefix == "refresh":
                        self.assertTrue(s["currentScope"])
                elif run["arm"] == "candidate":
                    write, = [c for c in s["trace"]["costs"]
                              if "with packed" in data["statements"][c["statement"]]]
                    self.assertEqual(write["walBytes"], 0)

    def test_lookup_probe(self):
        """Verify the real refresh schedule, ordered cursor coverage and per-statement WAL."""
        report = read_json(CASE / "lookup-probe.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "scale.json")["conditions"]
        self.assertEqual(data["revision"], baseline["revision"])
        paths = ("lookup_probe.py", "LookupProbe.cs", "scale.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.check_lookup_history(data, baseline)

    def test_lookup_statistics(self):
        """Check the fixed-statistics histories against the same independent workload."""
        report = read_json(CASE / "lookup-statistics.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "scale.json")["conditions"]
        self.assertEqual(data["revision"], baseline["revision"])
        paths = ("lookup_statistics.py", "lookup-probe.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        for run in data["runs"]:
            for sample in run["samples"][::4]:
                self.assertEqual(sample["trace"]["after"]["autoVacuum"], 0)
        self.check_lookup_history(data, baseline)

    def check_lookup_history(self, data, baseline):
        """Require the same builds, target keys, write sets and extra controls in both series."""
        self.assertEqual([r["shape"] for r in data["runs"]], ["flat", "skew"])
        for run in data["runs"]:
            source = next(r for r in baseline["runs"] if r["count"] == 100000 and r["shape"] == run["shape"])
            for sample, expected in zip(run["samples"], source["samples"], strict=True):
                for key in ("mode", "key", "roots"):
                    self.assertEqual(sample[key], expected[key])
                self.check_scale_sql(sample, data["statements"])
            changes = [s for s in run["samples"] if s["mode"] != "rebuild"]
            controls = ("repeat", "analyzed", "checkpoint", "again")
            expected = [(s["mode"], s["roots"]) for s in changes]
            target = changes[0] if run["shape"] == "flat" else changes[-1]
            expected.extend((mode, target["roots"]) for mode in controls)
            for probe, (mode, roots) in zip(run["probes"], expected, strict=True):
                self.assertEqual(probe["mode"], mode)
                self.check_lookup_pages(probe, roots)
            for probe, sample in zip(run["probes"][:9], changes, strict=True):
                cost, = [c for c in sample["trace"]["costs"]
                         if "with packed" in data["statements"][c["statement"]]]
                self.assertEqual(probe["totals"]["WAL Bytes"], cost["walBytes"])

    def check_lookup_pages(self, probe, roots):
        """Keep actual plans and WAL attribution independently checkable without latency thresholds."""
        rows = [min(50, roots - i) for i in range(0, roots, 50)] + [0]
        self.assertEqual([s["rows"] for s in probe["scans"]], rows)
        self.assertEqual(len(probe["reverseMs"]), len(rows))
        self.assertEqual(len(probe["examples"]), len({0, len(rows) // 2, len(rows) - 2, len(rows) - 1}))
        self.assertGreater(sum(s["hits"] + s["reads"] for s in probe["scans"]), 0)
        totals = probe["totals"]
        self.assertEqual(totals["Conflicting Tuples"], roots)
        self.assertEqual(totals["Rows Removed by Conflict Filter"], roots)
        locks = [r for r in probe["wal"] if r["resource_manager"] == "Heap" and r["record_type"] == "LOCK"]
        self.assertEqual(sum(r["records"] for r in locks), roots)
        self.assertLessEqual(sum(r["images"] for r in locks), totals["WAL Bytes"])

    def test_scale_histories(self):
        """Verify matched populations, coverage, publication and changed-root counts at scale."""
        report = read_json(CASE / "scale.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["revision"], read_json(CASE / "generations.json")["conditions"]["revision"])
        paths = ("scale.py", "Scale.cs", "GenerationProbe.cs", "RebuildCosts.cs", "persistence.py", "child_latency.py",
                 "benchmark/Program.cs", "benchmark/Sustained.cs", "compare.py", "typescript_compare.py",
                 "children-comparison.json", "qualified.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        self.assertCountEqual([(r["count"], r["shape"]) for r in data["runs"]],
                              [(n, shape) for n in (10000, 100000) for shape in ("flat", "skew")])
        for run in data["runs"]:
            count = run["count"]
            sizes = run["sizes"]
            self.assertEqual({x["id"] for x in sizes}, {f"o{i}" for i in range(500)})
            self.assertEqual(sum(x["owners"] for x in sizes), count)
            self.assertEqual([x["owners"] for x in sizes], sorted(x["owners"] for x in sizes))
            if run["shape"] == "flat":
                self.assertEqual(sizes[0]["owners"], sizes[-1]["owners"])
            else:
                self.assertLess(sizes[0]["owners"], sizes[250]["owners"])
                self.assertGreater(sizes[-1]["owners"], count // 25)
            builds = 6 if count == 10000 else 3
            self.assertEqual(len(run["samples"]), builds * 4)
            publications = set()
            digests = set()
            previous = None
            for generation in range(builds):
                rebuild, *changes = run["samples"][4 * generation:4 * generation + 4]
                self.assertEqual((rebuild["mode"], rebuild["roots"]), ("rebuild", count))
                self.check_scale_sql(rebuild, data["statements"])
                trace = rebuild["trace"]
                self.assertEqual(trace["before"]["published"], previous)
                after = trace["after"]
                self.assertEqual((after["generations"], after["roots"], after["memberships"], after["documents"]),
                                 (1, count, 12 * count, count))
                previous = after["published"]
                publications.add(previous)
                digests.add(after["digest"])
                for change, mode, key in zip(changes, ("rare", "median", "hot"), (sizes[0], sizes[250], sizes[-1]),
                                             strict=True):
                    self.assertEqual((change["mode"], change["key"], change["roots"]),
                                     (mode, key["id"], key["owners"]))
                    self.check_scale_sql(change, data["statements"])
            self.assertEqual(len(publications), builds)
            self.assertNotIn(None, publications)
            self.assertEqual(len(digests), 1)
            self.assertNotIn(None, digests)

    def check_scale_sql(self, sample, statements):
        """Check driver-independent row and transaction counters for rebuilds and paged lookups."""
        costs = [(statements[c["statement"]], c) for c in sample["trace"]["costs"]]
        pages = (sample["roots"] + 49) // 50
        rebuild = sample["mode"] == "rebuild"
        commits, = [c for sql, c in costs if sql == "COMMIT"]
        self.assertEqual(commits["calls"], pages + 2 if rebuild else 1)
        docs, = [c for sql, c in costs if "cohesive_root_documents" in sql]
        self.assertEqual((docs["calls"], docs["rows"]), (pages, sample["roots"]))
        writes, = [c for sql, c in costs if "cohesive_root_dependencies" in sql and "insert into" in sql]
        changed = sample["mode"] in ("rebuild", "move")
        self.assertEqual((writes["calls"], writes["rows"]), (pages, sample["roots"] if changed else 0))
        if not rebuild:
            lookup, = [c for sql, c in costs if "cohesive_root_dependencies" in sql and "insert into" not in sql]
            self.assertEqual((lookup["calls"], lookup["rows"]), (pages + 1, sample["roots"]))

    def test_committed_generations(self):
        """Require distinct publications, stable memberships and committed page writes in both arms."""
        report = read_json(CASE / "generations.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        fixture = read_json(CASE / "packing.json")["conditions"]
        self.assertEqual(data["revision"], fixture["revision"])
        paths = ("generations.py", "GenerationProbe.cs", "RebuildCosts.cs", "persistence.py", "child_latency.py",
                 "benchmark/Program.cs", "benchmark/Sustained.cs", "compare.py", "typescript_compare.py",
                 "children-comparison.json", "qualified.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        arms = ("normal", "vacuum")
        expected = [(i, arm) for i in range(4) for arm in (arms if i % 2 == 0 else arms[::-1])]
        self.assertEqual([(r["round"], r["arm"]) for r in data["runs"]], expected)
        digests = set()
        for run in data["runs"]:
            previous = None
            published = set()
            for i, sample in enumerate(run["samples"]):
                for key in ("mode", "roots", "selects", "rows", "finds", "returned"):
                    self.assertEqual(sample[key], fixture["samples"][i % 3][key])
                trace = sample["trace"]
                if i % 3:
                    self.assertIsNone(trace)
                    continue
                self.assertEqual(trace["generation"], i // 3 + 1)
                self.assertEqual(trace["vacuumMs"] is not None, run["arm"] == "vacuum" and i == 12)
                before, after = trace["before"], trace["after"]
                self.assertEqual(before["published"], previous)
                if previous:
                    self.assertEqual(before["digest"], after["digest"])
                previous = after["published"]
                self.assertIsNotNone(previous)
                published.add(previous)
                digests.add(after["digest"])
                self.assertEqual((after["generations"], after["documents"], after["roots"], after["memberships"]),
                                 (1, 512, 512, 5696))
                self.check_generation_costs(trace, data["statements"])
            self.assertEqual(len(run["samples"]), 36)
            self.assertEqual(len(published), 12)
        self.assertEqual(len(digests), 1)
        self.assertNotIn(None, digests)

    def check_generation_costs(self, trace, statements):
        """Validate PostgreSQL counters independently of the measured times and GIN layout."""
        costs = [(statements[c["statement"]], c) for c in trace["costs"]]
        commits, = [c for sql, c in costs if sql == "COMMIT"]
        self.assertEqual(commits["calls"], 13)
        dependency, = [c for sql, c in costs if "cohesive_root_dependencies" in sql]
        self.assertEqual((dependency["calls"], dependency["rows"]), (11, 512))
        self.assertGreater(dependency["walBytes"], 0)
        retirement, = [c for sql, c in costs if sql.startswith("delete from")]
        self.assertEqual(retirement["rows"], int(trace["generation"] > 1))
        for snapshot in (trace["before"], trace["after"]):
            self.assertGreaterEqual(snapshot["dataPages"], 0)
            self.assertGreater(snapshot["indexBytes"], 0)

    def test_dependency_packing(self):
        """Verify the SDK fixture and balanced packing/index controls without latency gates."""
        report = read_json(CASE / "packing.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "persistence.json")["conditions"]
        self.assertEqual(data["revision"], baseline["revision"])
        paths = ("packing.py", "packing.sql", "persistence.py", "child_latency.py", "benchmark/Program.cs",
                 "benchmark/Sustained.cs", "compare.py", "typescript_compare.py", "children-comparison.json", "qualified.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        control = next(r for r in baseline["controls"] if r["size"] == 50)
        self.assertEqual(data["storage"], control["storage"])
        for sample, original in zip(data["samples"], control["samples"], strict=True):
            for key in ("mode", "roots", "selects", "rows", "finds", "returned"):
                self.assertEqual(sample[key], original[key])
        rows = data["rows"]
        self.assertEqual(len(rows), 192)
        for retired in (0, 5):
            subset = [r for r in rows if r["retired"] == retired]
            orders = [tuple(r["arm"] for r in subset[i:i + 4]) for i in range(0, len(subset), 4)]
            self.assertCountEqual(orders, permutations(("sdk_plain", "sdk_gin", "ready_plain", "ready_gin")))
        for position, row in enumerate(rows, 1):
            self.assertEqual(row["position"], position)
            for key in ("data_before", "data_after"):
                if row["arm"].endswith("_gin"):
                    self.assertGreaterEqual(row[key], 0)
                else:
                    self.assertIsNone(row[key])
            self.assertEqual((row["pages"], row["roots"], row["memberships"]), (11, 512, 5696))
            self.assertGreater(row["ms"], 0)
            self.assertGreater(row["wal"], 0)

    def test_persistence_pages(self):
        """Check page coverage, durable settings and equal logical work across page sizes."""
        report = read_json(CASE / "persistence.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "child-control.json")["conditions"]
        self.assertEqual(data["revision"], baseline["revisions"]["candidate"])
        self.assertEqual(data["fsyncAndSyncCommit"], "on|on")
        paths = ("persistence.py", "child_latency.py", "PageLatency.cs", "RebuildCosts.cs", "benchmark/Program.cs",
                 "benchmark/Sustained.cs", "compare.py", "typescript_compare.py", "children-comparison.json", "qualified.json")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        for series in ("runs", "controls"):
            self.assertCountEqual([(r["round"], r["size"]) for r in data[series]],
                                  [(i, size) for i in range(6) for size in (20, 50)])
            for run in data[series]:
                self.assertEqual(run["storage"], baseline["runs"][0]["storage"])
                expected = [("rebuild", 512), ("single", 1), ("group", 64)] * 6
                self.assertEqual([(s["mode"], s["roots"]) for s in run["samples"]], expected)
                for sample in run["samples"]:
                    pages = (sample["roots"] + run["size"] - 1) // run["size"]
                    self.assertEqual(sample["finds"], 3 * pages)
                    self.assertEqual(sample["selects"], 9 * pages + int(sample["mode"] == "rebuild"))
                    self.assertEqual(sample["rows"], 9 * sample["roots"] + 4 * pages)
                    if series == "controls":
                        self.assertTrue({"timing", "costs", "driver"}.isdisjoint(sample))
                        continue
                    self.check_persistence_trace(sample, pages, data["statements"])

    def check_persistence_trace(self, sample, pages, statements):
        """Distinguish page transactions from atomic live refreshes in the server evidence."""
        self.assertEqual(sample["timing"]["pages"], pages)
        self.assertGreater(sample["driver"]["calls"], 0)
        self.assertGreater(sample["driver"]["statements"], sample["driver"]["calls"])
        self.assertGreater(sample["timing"]["phases"]["batch"], 0)
        commits = sum(c["calls"] for c in sample["costs"]
                      if statements[c["statement"]].upper() == "COMMIT")
        if sample["mode"] == "rebuild":
            self.assertEqual(commits, pages + 2)
            self.assertGreater(sample["timing"]["phases"]["retire"], 0)
        else:
            self.assertEqual(commits, 1)
        for cost in sample["costs"]:
            self.assertIn(cost["statement"], range(len(statements)))
            self.assertGreater(cost["calls"], 0)
    def test_interleaved_child_latency(self):
        """Check all paired cycles, phase coverage and matching source traffic without timing gates."""
        for control, name in [(False, "child-latency.json"), (True, "child-control.json")]:
            with self.subTest(name=name):
                self.check_child_cycles(read_json(CASE / name), control)

    def check_child_cycles(self, report, control):
        """Verify both SDK builds ran the same workloads with and without probe code."""
        self.assertEqual(report["conditions"].get("control", False), control)
        self.assertTrue(report["passed"])
        data = report["conditions"]
        comparison = read_json(CASE / "children-comparison.json")["conditions"]
        self.assertEqual(data["revisions"], comparison["revisions"])
        paths = ("child_latency.py", "PageLatency.cs", "benchmark/Program.cs", "benchmark/Sustained.cs",
                 "compare.py", "typescript_compare.py", "children-comparison.json", "qualified.json")
        inputs = {p: sha(CASE / p) for p in paths}
        if not control:
            inputs["child_latency.py"] = HISTORY["childTimingRunner"]["sha256"]
        self.assertEqual(data["inputs"], inputs)
        settings = (True,) if control else (True, False)
        expected = [(i, tiered, arm) for i in range(6) for tiered in settings
                    for arm in ("parent", "candidate")]
        self.assertCountEqual([(r["round"], r["tiered"], r["arm"]) for r in data["runs"]], expected)
        source = next(r for r in comparison["runs"] if r["arm"] == "parent")
        for run in data["runs"]:
            self.assertEqual(run["storage"], source["storage"])
            for sample, original in zip(run["samples"], source["samples"] * 6, strict=True):
                for key in ("mode", "roots", "selects", "rows", "finds", "returned"):
                    self.assertEqual(sample[key], original[key])
                if control:
                    self.assertNotIn("timing", sample)
                    continue
                timing = sample["timing"]
                self.assertEqual(timing["pages"], (sample["roots"] + 19) // 20)
                self.assertEqual(set(timing["phases"]),
                                 {"control", "binding", "providers", "projection", "dto", "pack", "persist"})
                self.assertGreater(min(timing["phases"].values()), 0)
                self.assertGreater(sample["dependencyMs"], 0)
                self.assertGreater(sample["sourceMs"], 0)
                self.assertGreaterEqual(timing["pauseMs"], 0)
                self.assertGreaterEqual(timing["jitMs"], 0)

    def test_in_memory_child_pages(self):
        """Verify that the database-free control uses the same pair, page shapes and plan."""
        data = read_json(CASE / "child-pages.json")
        comparison = read_json(CASE / "children-comparison.json")["conditions"]
        self.assertEqual(data["revisions"], comparison["revisions"])
        paths = ("child_pages.py", "ChildPages.cs", "Contract.cs", "references/Cohesive.cs", "../LoadSearch.csproj",
                 "children-comparison.json", "compare.py", "typescript_compare.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        arms = ("parent", "candidate")
        expected = [(i, arm) for i in range(6) for arm in (arms if i % 2 == 0 else arms[::-1])]
        self.assertEqual([(r["round"], r["arm"]) for r in data["runs"]], expected)
        for run in data["runs"]:
            self.assertEqual([(s["count"], s["pages"]) for s in run["samples"]], [(1, 2000), (20, 2000)])
            for sample in run["samples"]:
                self.assertGreater(sample["ms"], 0)
                self.assertGreater(sample["allocated"], 0)

    def check_grouped_change(self, experiment, parent, candidate):
        """Require both grouped layouts throughout timing, sustained and allocation runs."""
        revisions = dict(parent=parent, candidate=candidate)
        series = [f"{experiment}-comparison.json", f"{experiment}-repeat.json"]
        self.check_short_series(series, revisions, {}, grouped=True, grouped_baseline=True)
        self.check_sustained(experiment, grouped=True, grouped_baseline=True)
        self.check_profile(experiment, revisions, {}, grouped=True, grouped_baseline=True)

    def test_single_key_paging(self):
        """Separate the grouped SDK change from the layout choice on the optimized build."""
        previous = "bdad3ebdb23c3c612f9a26e6e828d73c7ef90177"
        current = "aec25cab6806347491498113c8ee864c04ef8495"
        for name, baseline in (("key", previous), ("ordered", current)):
            revisions = dict(parent=baseline, candidate=current)
            self.check_short_series([f"{name}-comparison.json"], revisions, {}, grouped=True,
                                    grouped_baseline=name == "key")
            self.check_sustained(name, grouped=True, grouped_baseline=name == "key")
        self.check_sustained("key", grouped=True, grouped_baseline=True, series="repeat")
        timed = read_json(CASE / "ordered-comparison.json")["conditions"]
        self.check_large_diagnostics("ordered-diagnostics.json", timed, timed["inputs"])

    def test_reverse_plans(self):
        """Verify both stores and exact cursor samples without fixing planner choices or timings."""
        report = read_json(CASE / "reverse-plans.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "layout-diagnostics.json")["conditions"]
        self.assertEqual(data["revisions"], baseline["revisions"])
        paths = ("reverse_plans.py", "reverse_plans.sql", "layout-diagnostics.json")
        self.assertEqual(data["inputs"], {path: sha(CASE / path) for path in paths})
        self.assertEqual([r["arm"] for r in data["runs"]], ["parent", "candidate"])
        fixtures = {"single": range(1, 2), "group": range(1, 65), "other": range(2, 2049)}
        for run in data["runs"]:
            original = next(r for r in baseline["runs"] if r["arm"] == run["arm"])
            self.assertEqual(run["storage"], original["storage"])
            variants = ["sdk", "direct"] if run["arm"] == "candidate" else ["sdk"]
            self.assertCountEqual([(r["variant"], r["key"]) for r in run["probes"]],
                                  [(v, key) for v in variants for key in fixtures])
            for probe in run["probes"]:
                ids = [f"{n:04d}" for n in fixtures[probe["key"]]]
                calls = (len(ids) + 19) // 20 + 1
                self.assertEqual((probe["roots"], probe["calls"]), (len(ids), calls))
                self.assertGreater(probe["hits"] + probe["reads"], 0)
                indices = sorted({0, calls // 2, calls - 2, calls - 1})
                for i, page in zip(indices, probe["examples"], strict=True):
                    offset = min(20 * i, len(ids))
                    self.assertEqual(page["cursor"], ids[offset - 1] if offset else "")
                    self.assertEqual(page["roots"], ids[offset:offset + 20])
                    self.assertEqual(page["plan"]["Plan"]["Actual Rows"], len(page["roots"]))

    def check_sdk_pair(self, experiment, candidate, *, repeat=False, grouped=False):
        """Match qualification, traffic and allocation windows to one pinned comparison."""
        baseline = read_json(CASE / "scan-comparison.json")["conditions"]["revisions"]["candidate"]
        revisions = dict(parent=baseline, candidate=candidate)
        history = {"projection": "directProjection", "inputs": "inputs"}
        archived = {"compare.py": HISTORY["combinedRunner"]["sha256"],
                    "allocations.py": HISTORY["preOwnersProfiler"]["sha256"]}
        if experiment in history:
            archived.update(HISTORY[history[experiment]]["inputs"])
        comparison = f"{experiment}-comparison.json"
        series = [comparison]
        if repeat:
            series.append(f"{experiment}-repeat.json")
        self.check_short_series(series, revisions, archived, grouped=grouped)
        self.check_profile(experiment, revisions, archived, grouped=grouped)

    def check_profile(self, experiment, revisions, archived, *, grouped, grouped_baseline=False):
        """Check input provenance and allocations for the same pair as the timing series."""
        comparison = f"{experiment}-comparison.json"
        profile = read_json(CASE / f"{experiment}-allocations.json")
        self.assertTrue(profile["passed"])
        traced = profile["conditions"]
        self.assertEqual(traced["revisions"], revisions)
        paths = ("allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj",
                 "compare.py", "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json",
                 comparison)
        archived = HISTORY["scaleProfiler"]["inputs"] | archived
        self.assertEqual(traced["inputs"], {path: archived.get(path, sha(CASE / path)) for path in paths})
        self.check_allocation_windows(traced, grouped=grouped, grouped_baseline=grouped_baseline)

    def check_short_series(self, series, revisions, archived, *, grouped, grouped_baseline=False):
        """Check balanced timing runs, identical reads and physical storage for the expected pair."""
        reads = {}
        for name in series:
            report = read_json(CASE / name)
            self.assertTrue(report["passed"])
            timed = report["conditions"]
            self.assertFalse(timed["diagnostics"])
            self.assertEqual(timed.get("groupedBaseline", False), grouped_baseline)
            if grouped:
                original = read_json(CASE / "grouped-comparison.json")["conditions"]
                self.assertEqual(timed["groupedSource"], original["groupedSource"])
            else:
                self.assertNotIn("groupedSource", timed)
            self.check_schedule(timed, ("conventional", "parent", "candidate"),
                                same_revision=revisions["parent"] == revisions["candidate"])
            self.assertEqual(timed["revisions"], revisions)
            inputs = ("compare.py", "benchmark.py", "benchmark/Program.cs", "qualified.json", "benchmark/Sustained.cs")
            self.assertEqual(timed["inputs"], {path: archived.get(path, sha(CASE / path)) for path in inputs})
            for run in timed["runs"]:
                if grouped and run["arm"] != "conventional":
                    version, rows = (4, 512) if grouped_baseline or run["arm"] == "candidate" else (3, 5696)
                    self.assertEqual(run["storage"], dict(version=version, rows=rows, memberships=5696))
                for sample in run["samples"]:
                    self.assertGreater(sample["allocated"], 0)
                    self.assertGreater(sample["ms"], 0)
                    if run["arm"] != "conventional":
                        counts = tuple(sample[key] for key in ("selects", "rows", "finds", "returned"))
                        self.assertEqual(counts, reads.setdefault(sample["mode"], counts))

    def check_allocation_groups(self, groups, windows):
        """Require disjoint attribution and bounded lists of sampled sites and types."""
        self.assertEqual(len({g["group"] for g in groups}), len(groups))
        self.assertEqual(sum(g["bytes"] for g in groups), sum(windows))
        for group in groups:
            self.assertGreater(group["ticks"], 0)
            for field in ("sites", "types"):
                self.assertTrue(group[field])
                self.assertLessEqual(sum(item["bytes"] for item in group[field]), group["bytes"])

    def check_allocation_windows(self, data, *, grouped, grouped_baseline=False):
        """Check all marked rebuild windows and the expected storage layout of each SDK arm."""
        order = ["Conventional", "parent", "candidate"]
        self.assertEqual([r["arm"] for r in data["runs"]], order + order[::-1])
        for run in data["runs"]:
            self.assertEqual(run["lost"], 0)
            for field in ("allocated", "windows"):
                self.assertEqual(len(run[field]), 10)
                self.assertGreater(min(run[field]), 0)
            self.check_allocation_groups(run["groups"], run["windows"])
            if run["arm"] == "Conventional":
                self.assertIsNone(run["storage"])
            else:
                uses_groups = grouped_baseline or (grouped and run["arm"] == "candidate")
                version, rows = (4, 512) if uses_groups else (3, 5696)
                self.assertEqual(run["storage"], dict(version=version, rows=rows, memberships=5696))

    def test_measurements(self):
        """Require all alternating pairs and complete observations against the qualified inputs."""
        report = read_json(CASE / "benchmark.json")["conditions"]
        self.assertIn(report["qualification"], HISTORY["qualifications"])
        self.assertEqual(report["runner"], grouped_input("benchmark.py"))
        self.assertEqual(report["workload"], HISTORY["runners"]["benchmark/Program.cs"])
        arms = ["Conventional", "Cohesive"]
        expected = [(i, arm) for i in range(6) for arm in (arms[::-1] if i % 2 else arms)]
        self.assertEqual([(r["pair"], r["arm"]) for r in report["runs"]], expected)
        for run in report["runs"]:
            self.assertGreater(run["peakBytes"], 0)
            samples = run["samples"]
            self.assertEqual([(s["mode"], s["roots"]) for s in samples],
                             [("rebuild", 512), ("single", 1), ("group", 64)])
            for sample in samples:
                for field in ("ms", "allocated", "selects", "rows", "finds", "returned"):
                    self.assertGreater(sample[field], 0)

    def test_submissions(self):
        """Match each provider pair to stage six and verify the fail-fast grade and source."""
        author = import_module("relations.sequence.materialized-view.pilot.author")
        results = CASE / "results"
        report = read_json(results / "results.json")
        self.assertEqual(report["package"], sha(author.PACKAGE))
        checks = CHECKS
        self.assertEqual(len(report["runs"]), 4)
        for arm in author.ARMS:
            start = author.materialize(ROOT / "references" / f"{arm}.cs", 6)
            pair = [r for r in report["runs"] if r["arm"] == arm]
            self.assertCountEqual([r["provider"] for r in pair], ["gpt", "claude"])
            for field in ("prompt", "inputs"):
                self.assertEqual(pair[0][field], pair[1][field])
            for r in pair:
                self.assertEqual(r["stage"], 7)
                self.assertEqual(r["initial"], sha256(start.encode()).hexdigest())
                self.assertEqual(r["charged"], r["uncached"] + r["output"])
                self.assertEqual(r["stop"] == "token-budget", r["charged"] >= 60_000)
                self.assertEqual(r["source"], sha(results / f"7-{r['provider']}-{arm}.cs"))
                verdict = r["verdicts"]
                if r["kind"] == "passed":
                    self.assertEqual(verdict, {"passed": checks, "failed": None})
                elif r["kind"] == "behavior":
                    self.assertEqual(verdict["passed"], checks[:checks.index(verdict["failed"])])
                else:
                    self.assertIsNone(verdict)

    def test_qualification_archive(self):
        """Rebuild each historical digest from unchanged cases and the recorded scorer inputs."""
        for digest, changes in HISTORY["qualifications"].items():
            report = read_json(CASE / "qualified.json")
            inputs = report["conditions"]["inputs"]
            # The original runner predated the shared build helper.
            del inputs["qualify.py"]
            inputs["twelve/qualify.py"] = HISTORY["runners"]["qualify.py"]
            self.assertEqual(set(changes), {"scorer/Probe.cs", "twelve/scorer/Program.cs"})
            inputs.update(changes)
            encoded = (json.dumps(report, indent=2) + "\n").encode()
            self.assertEqual(sha256(encoded).hexdigest(), digest)

    def test_sdk_comparison(self):
        """Validate the SDK lineage, all evidence inputs and balanced measurement schedules."""
        series = {}
        traffic = {}
        mongo = {}
        for name in ("comparison", "postgres-comparison", "scan-comparison", "scan-overlap",
                     "joins-comparison", "joins-review", "fresh-comparison", "fresh-repeat"):
            with self.subTest(series=name):
                report = read_json(CASE / f"{name}.json")["conditions"]
                revisions = report["revisions"]
                series[name] = revisions
                self.assertIn(report["inputs"]["qualified.json"], HISTORY["qualifications"])
                runner = HISTORY["comparisonRunners"].get(name)
                for path in ("compare.py", "benchmark.py", "benchmark/Program.cs"):
                    expected = runner["sha256"] if runner and path == "compare.py" else HISTORY["runners"][path]
                    self.assertEqual(report["inputs"][path], expected)
                self.check_schedule(report, ("conventional", "parent", "candidate"))
                for run in report["runs"]:
                    revision = revisions.get(run["arm"], "conventional")
                    for sample in run["samples"]:
                        for field in ("allocated", "ms", "selects", "rows", "finds", "returned"):
                            self.assertGreater(sample[field], 0)
                        mode = sample["mode"]
                        # SQL plans can change across commits. The same revision in
                        # another arm or round must still produce the same traffic.
                        sql = sample["selects"], sample["rows"]
                        self.assertEqual(sql, traffic.setdefault((revision, mode), sql))
                        documents = sample["finds"], sample["returned"]
                        self.assertEqual(documents, mongo.setdefault(mode, documents))
        self.assertEqual(series["comparison"]["candidate"], series["postgres-comparison"]["parent"])
        scan = series["scan-comparison"]
        # Only the recovery example changed after the batching run.
        self.assertEqual(scan["parent"], "ab3f1c1ee03d96dc191bb02a83b30f7283c9a1b6")
        # Pin #741 independently of the reports that use it as their comparison base.
        self.assertEqual(scan["candidate"], "67f325e72d4f7d510d8beb7eab20042f6b0175bb")
        self.assertEqual(scan, series["scan-overlap"])
        for name in ("joins-comparison", "joins-review", "fresh-comparison"):
            self.assertEqual(scan["candidate"], series[name]["parent"])
        self.assertEqual(series["joins-review"]["candidate"], "46e8753d5294ffc56c329d2c2b9c71a996d73b87")
        self.assertEqual(series["fresh-repeat"], series["fresh-comparison"])

    def test_grouped_storage(self):
        """Pin the opt-in edit, storage cardinalities and the complete timed and diagnostic schedules."""
        original = (CASE / "references/Cohesive.cs").read_text()
        self.assertEqual(original.count(".Open(name, Plan,"), 1)
        grouped = original.replace(".Open(name, Plan,", ".GroupDependenciesByRoot().Open(name, Plan,")
        baseline = read_json(CASE / "scan-comparison.json")["conditions"]["revisions"]["candidate"]
        inputs = ("compare.py", "benchmark.py", "benchmark/Program.cs", "qualified.json")
        traffic = {}
        drivers = {}
        for series, traced in (("grouped-comparison", False), ("grouped-repeat", False),
                               ("grouped-diagnostics", True), ("overlap-owners", False),
                               ("overlap-owners-diagnostics", True)):
            report = read_json(CASE / f"{series}.json")
            self.assertTrue(report["passed"])
            data = report["conditions"]
            self.assertIs(data["diagnostics"], traced)
            overlap = series.startswith("overlap-owners")
            expected = {path: grouped_input(path) for path in inputs}
            if overlap:
                # The independent prototype used the original binding and pre-opt-in runner.
                candidate = "a854723863958b889e7506f749d254680a439a44"
                expected["compare.py"] = HISTORY["comparisonRunners"]["fixedBaseline"]["sha256"]
                self.assertNotIn("groupedSource", data)
            else:
                candidate = "f9d7669f83774873e34fd7e3f35ce84686ce9110"
                self.assertEqual(data["groupedSource"], sha256(grouped.encode()).hexdigest())
            self.assertEqual(data["revisions"], dict(parent=baseline, candidate=candidate))
            self.assertEqual(data["inputs"], expected)
            self.check_schedule(data, ("parent", "candidate") if traced else ("conventional", "parent", "candidate"))
            for run in data["runs"]:
                if run["arm"] == "conventional":
                    self.assertNotIn("storage", run)
                    continue
                version, rows = (4, 512) if run["arm"] == "candidate" else (3, 5696)
                if not overlap:
                    self.assertEqual(run["storage"], dict(version=version, rows=rows, memberships=5696))
                for sample in run["samples"]:
                    mode = sample["mode"]
                    source = sample["source"] if traced else sample
                    counts = source["selects"], source["rows"]
                    self.assertEqual(counts, traffic.setdefault(mode, counts))
                    if traced:
                        self.assertEqual(sample["driver"], drivers.setdefault(mode, sample["driver"]))
                        self.assertGreater(sample["dependency"]["execMs"], 0)
                        self.assertEqual(sample["dependency"]["inserted"], rows if mode == "rebuild" else 0)
                    else:
                        self.assertGreater(sample["ms"], 0)
                        self.assertGreater(sample["allocated"], 0)

    def test_grouped_scale(self):
        """Verify the crossed workloads, exact storage counts and equivalent source traffic."""
        report = read_json(CASE / "grouped-scale.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertFalse(data["diagnostics"])
        original = read_json(CASE / "grouped-comparison.json")["conditions"]
        for key in ("revisions", "groupedSource", "cases"):
            self.assertEqual(data[key], original[key])
        self.assertEqual(data["inputs"], {**HISTORY["scale"]["inputs"],
                                          "qualified.json": sha(CASE / "qualified.json")})
        # Each root has ten non-facility keys. The first 64 have two different
        # original facilities. Extra stops reference three more unique facilities.
        memberships = {(512, 2): 5696, (2048, 2): 22592, (512, 5): 7232, (2048, 5): 28736}
        traffic = {}
        self.assertEqual(len(data["runs"]), 72)
        for (loads, stops), keys in memberships.items():
            runs = [row for row in data["runs"] if (row["loads"], row["stops"]) == (loads, stops)]
            modes = [("rebuild", loads), ("single", 1), ("group", 64), ("other", loads - 1)]
            orders = permutations(("conventional", "parent", "candidate"))
            expected = [(i, arm) for i, order in enumerate(orders) for arm in order]
            self.assertEqual([(row["round"], row["arm"]) for row in runs], expected)
            for row in runs:
                arm = row["arm"]
                self.assertGreater(row["peakBytes"], 0)
                if arm == "conventional":
                    self.assertNotIn("storage", row)
                else:
                    version, count = (4, loads) if arm == "candidate" else (3, keys)
                    self.assertEqual(row["storage"], dict(version=version, rows=count, memberships=keys))
                self.assertEqual([(s["mode"], s["roots"]) for s in row["samples"]], modes)
                for sample in row["samples"]:
                    for field in ("ms", "allocated", "selects", "rows", "finds", "returned"):
                        self.assertGreater(sample[field], 0)
                    key = loads, stops, sample["mode"], arm == "conventional"
                    counts = tuple(sample[k] for k in ("selects", "rows", "finds", "returned"))
                    self.assertEqual(counts, traffic.setdefault(key, counts))

    def test_grouped_scale_diagnostics(self):
        """Separate planner maintenance from timing and verify matching reads on the largest fixture."""
        timed = read_json(CASE / "grouped-scale.json")["conditions"]
        self.check_large_diagnostics("grouped-scale-diagnostics.json", timed, HISTORY["scaleDiagnostic"]["inputs"])

    def check_large_diagnostics(self, filename, timed, inputs):
        """Require paired planner settings and the same large fixture traffic across experiments."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        data = report["conditions"]
        for field in ("cases", "groupedSource", "revisions"):
            self.assertEqual(data[field], timed[field])
        self.assertTrue(data["diagnostics"])
        self.assertEqual(data["inputs"], inputs)
        expected = [(i, analyze, arm) for i, order in enumerate(permutations(("parent", "candidate")))
                    for analyze in (bool(i), not bool(i)) for arm in order]
        self.assertEqual([(row["round"], row["analyze"], row["arm"]) for row in data["runs"]], expected)
        scale = read_json(CASE / "grouped-scale.json")["conditions"]
        workload = {r["arm"]: r for r in scale["runs"] if (r["loads"], r["stops"]) == (2048, 5)}
        drivers = {}
        for row in data["runs"]:
            self.assertEqual((row["loads"], row["stops"]), (2048, 5))
            original = workload[row["arm"]]
            self.assertEqual(row["storage"], original["storage"])
            for sample, before in zip(row["samples"], original["samples"], strict=True):
                mode = sample["mode"]
                self.assertEqual(mode, before["mode"])
                self.assertEqual(sample["driver"], drivers.setdefault(mode, sample["driver"]))
                for field in ("selects", "rows"):
                    self.assertEqual(sample["source"][field], before[field])
                reverse = sample["reverse"]
                self.assertEqual(reverse["rows"], 0 if mode == "rebuild" else before["roots"])
                self.assertEqual(reverse["calls"], 0 if mode == "rebuild" else (before["roots"] + 19) // 20 + 1)
                dependency = sample["dependency"]
                self.assertEqual(dependency["inserted"], row["storage"]["rows"] if mode == "rebuild" else 0)
                self.assertGreater(dependency["execMs"], 0)

    def test_sustained_updates(self):
        """Require all balanced orders, populated statistics and exact writes across both move directions."""
        self.check_sustained("grouped", grouped=True)
        self.check_sustained("projection", grouped=False)

    def check_sustained(self, experiment, *, grouped, grouped_baseline=False, series="sustained"):
        """Check repeated change verdicts and layout counts against the corresponding SDK pair."""
        report = read_json(CASE / f"{experiment}-{series}.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        prior = read_json(CASE / f"{experiment}-comparison.json")["conditions"]
        for key in ("cases", "revisions"):
            self.assertEqual(data[key], prior[key])
        paths = ("compare.py", "benchmark.py", "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json")
        expected = {path: sha(CASE / path) for path in paths}
        self.assertEqual(data.get("groupedBaseline", False), grouped_baseline)
        if experiment == "layout":
            expected["compare.py"] = HISTORY["layoutRunner"]["sha256"]
        if experiment in ("projection", "combined"):
            expected["compare.py"] = HISTORY["combinedRunner"]["sha256"]
        if grouped:
            self.assertEqual(data["groupedSource"], prior["groupedSource"])
            if experiment == "grouped":
                expected["compare.py"] = HISTORY["directProjection"]["inputs"]["compare.py"]
        else:
            self.assertNotIn("groupedSource", data)
        self.assertEqual(data["inputs"], expected)
        self.assertFalse(data["diagnostics"])
        orders = permutations(("conventional", "parent", "candidate"))
        expected = [(i, arm) for i, order in enumerate(orders) for arm in order]
        self.assertEqual([(row["round"], row["arm"]) for row in data["runs"]], expected)
        batches = [("move", 20, 20), ("vacated", 20, 0), ("current", 20, 20),
                   ("single", 1, 1), ("group", 1, 64), ("other", 1, 2047)]
        for row in data["runs"]:
            self.assertEqual((row["loads"], row["stops"], row["verified"]), (2048, 5, 2048))
            tables = row["initial"]["tables"]
            self.assertEqual(tables["loads"]["estimate"], 2048)
            self.assertEqual(tables["stops"]["estimate"], 10240)
            if row["arm"] != "conventional":
                uses_groups = grouped_baseline or (grouped and row["arm"] == "candidate")
                version, count = (4, 2048) if uses_groups else (3, 28736)
                self.assertEqual(tables["cohesive_root_dependencies"]["estimate"], count)
                for phase in ("initial", "final"):
                    self.assertEqual((row[phase]["rows"], row[phase]["memberships"]), (count, 28736))
                self.assertEqual(row["storage"], dict(version=version, rows=count, memberships=28736))
            self.assertEqual([(s["cycle"], s["mode"], s["operations"], s["writes"]) for s in row["samples"]],
                             [(i, *batch) for i in range(1, 9) for batch in batches])
            for sample in row["samples"]:
                self.assertGreater(sample["ms"], 0)

    def test_typescript_references(self):
        """Pin both controls, the four-arm runner and the two additional SDK snapshots."""
        previous = read_json(CASE / "grouped-sustained.json")["conditions"]
        baseline = read_json(CASE / "qualified.json")["conditions"]["cases"]
        files = ["typescript_compare.py", "benchmark.py", "benchmark/Program.cs",
                 "benchmark/Sustained.cs", "qualified.json"]
        files.extend("typescript/" + name for name in (
            "package.json", "package-lock.json", "tsconfig.json", "Bridge.cs", "Metric.cs",
            "store.ts", "conventional.ts", "effect.ts", "alchemy.ts", "worker.ts"))
        for name in ("typescript-comparison", "typescript-sdk"):
            report = read_json(CASE / f"{name}.json")
            self.assertTrue(report["passed"])
            data = report["conditions"]
            inputs = {path: sha(CASE / path) for path in files}
            arms = ("csharp", "conventional", "effect", "alchemy")
            cases = {arm + "_" + mode: baseline["conventional_" + mode]
                     for arm in arms for mode in ("reference", "drop_type", "drop_move")}
            if name == "typescript-sdk":
                arms += ("parent", "candidate")
                cases.update(previous["cases"])
                for key in ("revisions", "groupedSource"):
                    self.assertEqual(data[key], previous[key])
                inputs["grouped-sustained.json"] = sha(CASE / "grouped-sustained.json")
                inputs["compare.py"] = HISTORY["directProjection"]["inputs"]["compare.py"]
                inputs["typescript_compare.py"] = HISTORY["typescriptSdk"]["runner"]
            else:
                inputs["typescript_compare.py"] = HISTORY["typescript"]["runner"]
            self.assertEqual(data["inputs"], inputs)
            self.assertEqual(data["cases"], cases)
            self.check_orders(data["runs"], arms, 8 if len(arms) == 4 else 6)

    def check_orders(self, runs, arms, rounds):
        """Check every arm, position and adjacent pair independently in each balanced block."""
        self.assertEqual([r["round"] for r in runs], [i for i in range(rounds) for _ in arms])
        n = len(arms)
        for start in range(0, len(runs), n * n):
            orders = [[r["arm"] for r in runs[i:i + n]] for i in range(start, start + n * n, n)]
            for order in [*orders, *zip(*orders)]:
                self.assertCountEqual(order, arms)
            neighbors = [pair for order in orders for pair in zip(order, order[1:])]
            self.assertCountEqual(neighbors, permutations(arms, 2))

    def test_typescript_traffic(self):
        """Require exact writes and driver calls independently of latency and memory rankings."""
        # Each conventional page reads roots and four collections, writes twice
        # and issues three Mongo finds. Reverse scans include a terminal query.
        batches = [("move", 20, 20, 160, 60), ("vacated", 20, 0, 40, 0),
                   ("current", 20, 20, 200, 60), ("single", 1, 1, 10, 3),
                   ("group", 1, 64, 34, 12), ("other", 1, 2047, 826, 309)]
        expected = [(cycle, *batch) for cycle in range(1, 9) for batch in batches]
        # SDK reverse fanout adds a call per page. The paged write path
        # batches commands, so count Npgsql calls separately from statements.
        sdk_queries = {"move": 160, "vacated": 60, "current": 160, "single": 8, "group": 23, "other": 518}
        sdk_expected = [(cycle, mode, operations, writes, sdk_queries[mode], finds)
                        for cycle, mode, operations, writes, _, finds in expected]
        for name in ("typescript-comparison", "typescript-sdk"):
            data = read_json(CASE / f"{name}.json")["conditions"]
            for row in data["runs"]:
                self.assertEqual(row["verified"], 2048)
                self.assertGreater(row["peakBytes"], 0)
                tables = row["initial"]["tables"]
                self.assertEqual((tables["loads"]["estimate"], tables["stops"]["estimate"]), (2048, 10240))
                actual = [(s["cycle"], s["mode"], s["operations"], s["writes"],
                           s["cost"]["queries"], s["cost"]["finds"]) for s in row["samples"]]
                rebuild = row["rebuild"]
                if row["arm"] in ("parent", "candidate"):
                    version, count = (3, 28736) if row["arm"] == "parent" else (4, 2048)
                    self.assertEqual(row["storage"], dict(version=version, rows=count, memberships=28736))
                    for phase in ("initial", "final"):
                        self.assertEqual((row[phase]["rows"], row[phase]["memberships"]), (count, 28736))
                    self.assertEqual(actual, sdk_expected)
                    self.assertEqual((rebuild["queries"], rebuild["finds"]), (423, 309))
                else:
                    for phase in ("initial", "final"):
                        self.assertGreater(row[phase]["tables"]["documents"]["bytes"], 0)
                        self.assertNotIn("cohesive_root_dependencies", row[phase]["tables"])
                    self.assertEqual(actual, expected)
                    self.assertEqual((rebuild["queries"], rebuild["finds"]), (931, 309))
                for cost in [rebuild] + [s["cost"] for s in row["samples"]]:
                    self.assertGreater(cost["ms"], 0)
                    self.assertGreater(cost["queries"], 0)
                    self.assertGreater(cost["allocated"], 0)

    def test_gin_updates(self):
        """Check equivalent replacements, pending-list cleanup and every ordered lookup window."""
        for filename in ("gin-updates.json", "gin-updates-repeat.json"):
            with self.subTest(filename=filename):
                self.check_gin_series(read_json(CASE / filename))

    def check_gin_series(self, report):
        """Check the recorded inputs and all four conditions in each balanced round."""
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "ordered-comparison.json")["conditions"]
        self.assertEqual(data["revision"], baseline["revisions"]["candidate"])
        paths = ("gin_updates.py", "GinProbe.cs", "RebuildCosts.cs", "compare.py", "typescript_compare.py",
                 "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json", "ordered-comparison.json")
        self.assertEqual(data["inputs"], {path: sha(CASE / path) for path in paths})
        block = [(512, "immediate"), (512, "buffered"), (2048, "immediate"), (2048, "buffered")]
        expected = [(i, roots, arm) for i in range(6)
                    for roots, arm in (block if i % 2 == 0 else reversed(block))]
        self.assertEqual([(r["round"], r["roots"], r["arm"]) for r in data["runs"]], expected)
        for run in data["runs"]:
            roots = run["roots"]
            memberships = {512: 5696, 2048: 28736}[roots]
            self.assertEqual(run["storage"], dict(version=4, rows=roots, memberships=memberships))
            self.assertGreater(run["ms"], 0)
            cost = run["dependency"]
            self.assertEqual((cost["calls"], cost["rows"]), ((roots + 19) // 20, roots))
            self.assertGreater(cost["walBytes"], 0)
            gin = run["gin"]
            self.assertEqual(gin["limit"], "4MB")
            self.assertEqual(gin["cleaned"], gin["Pages"])
            self.assertGreater(gin["cleanMs"], 0)
            if run["arm"] == "buffered":
                self.assertEqual(gin["Tuples"], roots)
                self.assertGreater(gin["Pages"], 0)
                self.assertGreater(gin["cleanWal"], 0)
            else:
                self.assertEqual((gin["Pages"], gin["Tuples"], gin["cleanWal"]), (0, 0, 0))
            for phase in ("dirty", "drained"):
                self.assertEqual([(p["key"], p["calls"], p["rows"]) for p in gin[phase]],
                                 [("single", 30, 30), ("group", 30, 600), ("other", 30, 600)])
                self.assertTrue(all(p["execMs"] > 0 for p in gin[phase]))

    def test_optimized_rebuild_profiles(self):
        """Pin the optimized build and check stack samples and independent statement windows."""
        baseline = read_json(CASE / "ordered-comparison.json")["conditions"]
        trace = read_json(CASE / "ordered-allocations.json")
        self.assertTrue(trace["passed"])
        traced = trace["conditions"]
        self.assertEqual(traced["revisions"], baseline["revisions"])
        shared = ("compare.py", "benchmark/Program.cs", "benchmark/Sustained.cs", "qualified.json",
                  "ordered-comparison.json")
        paths = (*shared, "allocations.py", "allocations/Program.cs", "allocations/Allocations.csproj")
        inputs = {p: sha(CASE / p) for p in paths}
        inputs.update(HISTORY["scaleProfiler"]["inputs"])
        inputs["allocations.py"] = HISTORY["preOwnersProfiler"]["sha256"]
        self.assertEqual(traced["inputs"], inputs)
        self.check_allocation_windows(traced, grouped=True)

        for filename in ("rebuild-phases.json", "rebuild-phases-repeat.json"):
            self.check_rebuild_phases(filename, baseline, shared)

    def check_rebuild_phases(self, filename, baseline, shared):
        """Verify the full paired schedule and phase counts without imposing a speed threshold."""
        report = read_json(CASE / filename)
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["revision"], baseline["revisions"]["candidate"])
        paths = (*shared, "rebuild_phases.py", "rebuild_index.sql", "RebuildMeter.cs", "RebuildCosts.cs",
                 "typescript_compare.py")
        self.assertEqual(data["inputs"], {p: sha(CASE / p) for p in paths})
        arms = ("Conventional", "Cohesive")
        expected = [(i, arm) for i in range(6) for arm in (arms if i % 2 == 0 else arms[::-1])]
        self.assertEqual([(r["round"], r["arm"]) for r in data["runs"]], expected)
        sql = [q.replace('"', '').replace("public.", "") for q in data["statements"]]
        self.assertFalse(any("from writes" in q for q in sql))
        for run in data["runs"]:
            self.assertEqual(run["roots"], 512)
            self.assertGreater(run["ms"], 0)
            costs = run["costs"]
            self.assertGreater(sum(c["planMs"] for c in costs), 0)
            grouped = run["arm"] == "Cohesive"
            table = "cohesive_root_documents" if grouped else "documents"
            writes = [c for c in costs if sql[c["statement"]].startswith(f"insert into {table}")]
            self.assertEqual([(c["calls"], c["rows"]) for c in writes], [(26, 512)])
            phases = run["phases"]
            if not grouped:
                self.assertIsNone(phases)
                continue
            dependencies = [c for c in costs if "insert into cohesive_root_dependencies" in sql[c["statement"]]]
            self.assertEqual([(c["calls"], c["rows"]) for c in dependencies], [(26, 512)])
            self.assertEqual(set(run["indexReplay"]), {"indexed", "plain"})
            for replay in run["indexReplay"].values():
                self.assertEqual(replay["pages"], 26)
                self.assertGreater(replay["ms"], 0)
                self.assertGreater(replay["wal"], 0)
            self.assertLess(sum(v["bytes"] for v in phases.values()), run["allocated"])
            for key in ("setup", "build", "indexes", "dto", "verify", "documentBatch", "dependencyBatch"):
                self.assertEqual(phases[key]["count"], 26)
            for key in ("parent", "finish", "validate"):
                self.assertEqual(phases[key]["count"], 512)
            self.assertEqual(phases["collection"]["count"], 512 * 4)
            for key in ("childRead", "childFields", "childInsert"):
                self.assertEqual(phases[key]["count"], 512 * 4 * 2)
            for key in ("admit", "attach"):
                self.assertEqual(phases[key]["count"], 26 * 11)

    def test_rebuild_statement_costs(self):
        """Require the actual publication, matching pages and nonempty planning and WAL observations."""
        report = read_json(CASE / "rebuild-costs.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "typescript-sdk.json")["conditions"]
        for key in ("revisions", "groupedSource", "mongoImageId"):
            self.assertEqual(data[key], baseline[key])
        paths = ("rebuild_costs.py", "RebuildCosts.cs", "typescript_compare.py", "compare.py",
                 "typescript/Metric.cs", "benchmark/Program.cs", "benchmark/Sustained.cs",
                 "grouped-sustained.json", "qualified.json")
        expected = {path: sha(CASE / path) for path in paths}
        expected["compare.py"] = HISTORY["combinedRunner"]["sha256"]
        self.assertEqual(data["inputs"], expected)
        orders = permutations(("csharp", "parent", "candidate"))
        self.assertEqual([(r["round"], r["arm"]) for r in data["runs"]],
                         [(i, arm) for i, order in enumerate(orders) for arm in order])
        sql = [query.replace('"', '').replace("public.", "") for query in data["statements"]]
        for row in data["runs"]:
            self.assertEqual(row["verified"], 2048)
            self.assertEqual(row["rebuild"]["finds"], 309)
            self.assertGreater(row["rebuild"]["ms"], 0)
            self.assertGreater(sum(c["planMs"] for c in row["costs"]), 0)
            inserts = {}
            for cost in row["costs"]:
                query = sql[cost["statement"]]
                for table in ("documents", "cohesive_root_documents", "cohesive_root_dependencies"):
                    if "insert into " + table in query:
                        self.assertNotIn(table, inserts)
                        inserts[table] = (cost["calls"], cost["rows"])
                        self.assertGreater(cost["walBytes"], 0)
                        self.assertGreater(cost["execMs"], 0)
            if row["arm"] == "csharp":
                self.assertEqual(inserts, {"documents": (103, 2048)})
            else:
                count = 28736 if row["arm"] == "parent" else 2048
                self.assertEqual(inserts, {"cohesive_root_documents": (103, 2048),
                                           "cohesive_root_dependencies": (103, count)})

    def check_size(self, root, report):
        """Recompute physical totals independently and tie code growth to one starter per arm."""
        self.assertEqual(report["cloc"], "2.08")
        for row in report["runs"]:
            path = root / row["filename"]
            self.assertEqual(sha(path), row["source"])
            lines = path.read_text().splitlines()
            loc = row["loc"]
            self.assertEqual(loc["language"], "C#" if path.suffix == ".cs" else "TypeScript")
            self.assertEqual(loc["physical"], len(lines))
            self.assertEqual(loc["blank"], sum(not line.strip() for line in lines))
            self.assertEqual(loc["nonblank"], len(lines) - loc["blank"])
            self.assertEqual(loc["code"] + loc["comment"], loc["nonblank"])
            starter = report["starters"][row["arm"]]
            self.assertEqual(row["netCode"], loc["code"] - starter["code"])
            self.assertEqual(row["added"] - row["removed"], len(lines) - starter["physical"])

    def test_historical_size(self):
        """Keep both six-arm archives intact while adding comparable LOC for every trial."""
        for folder in ("results", "repeated"):
            root = CASE / "authors" / folder
            sizes = read_json(root.with_name(folder + "-loc.json"))
            original = read_json(root / "results.json")
            self.assertEqual(sizes["results"], sha(root / "results.json"))
            self.check_size(root, sizes)
            for old, new in zip(original["runs"], sizes["runs"], strict=True):
                for key in ("filename", "arm", "provider", "source", "initial", "charged", "added", "removed"):
                    self.assertEqual(old[key], new[key])

    def test_randomized_guide(self):
        """Require paired guide access, a single SDK and the full randomized schedule."""
        root = CASE / "authors/randomized"
        data = read_json(root / "results.json")
        previous = read_json(CASE / "authors/repeated/results.json")
        self.assertEqual(data["revision"], previous["replay"]["revision"])
        self.assertEqual(data["layout"], 3)
        self.assertEqual(data["controller"], previous["controller"])
        self.assertEqual(data["guide"]["guide/Program.cs"], previous["guide"]["source"])
        self.assertEqual(data["limit"], 60000)
        self.assertEqual(data["seed"], 2542314510)
        for path, digest in data["inputs"].items():
            expected = HISTORY["layoutRunner"]["sha256"] if path == "compare.py" else sha(CASE / path)
            self.assertEqual(AUTHOR_HISTORY.get(path, expected), digest)
        self.check_size(root, data)
        rng = random.Random(data["seed"])
        order = []
        models = {"gpt": "gpt-6.2-sol", "claude": "claude-sonnet-5-5"}
        for _ in range(3):
            block = ["gpt-on", "gpt-off", "claude-on", "claude-off"]
            rng.shuffle(block)
            order.append(block)
        self.assertEqual(data["schedule"], order)
        runs = data["runs"]
        self.assertEqual([(r["trial"], r["slot"]) for r in runs],
                         [(i, j) for i in range(1, 4) for j in range(1, 5)])
        self.assertEqual(len({r["initial"] for r in runs}), 1)
        self.assertEqual(len({r["image"] for r in runs}), 1)
        for key in ("prompt", "inputs"):
            self.assertEqual(len({r[key] for r in runs}), 2)
            for condition in ("on", "off"):
                self.assertEqual(len({r[key] for r in runs if r["guide"] == condition}), 1)
        extended = CHECKS + ["siblings", "move-delete", "fanout-retry"]
        self.assertEqual(data["reference"]["verdicts"], dict(passed=extended, failed=None))
        for row in runs:
            cell = order[row["trial"] - 1][row["slot"] - 1]
            self.assertEqual(cell, row["provider"] + "-" + row["guide"])
            self.assertEqual(row["filename"], f'{row["trial"]}/{cell}.cs')
            self.assertEqual(row["model"], models[row["provider"]])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertIn(row["stop"], ("completed", "token-budget", "wall-budget"))
            self.assertEqual(row["charged"] >= data["limit"], row["stop"] == "token-budget")
            replay = row["holdout"]
            self.assertEqual(replay["source"], row["source"])
            self.assertEqual(replay["images"], row["gradeImages"])
            self.assertEqual(replay["images"], data["reference"]["images"])
            for result, checks in ((row, CHECKS), (replay, extended)):
                if result["kind"] in ("passed", "behavior"):
                    verdict = result["verdicts"]
                    failed = verdict["failed"]
                    self.assertEqual(result["kind"], "behavior" if failed else "passed")
                    self.assertEqual(verdict["passed"], checks[:checks.index(failed)] if failed else checks)
                else:
                    self.assertIn(result["kind"], ("restore", "build", "runtime", "unsupported"))
                    self.assertIsNone(result.get("verdicts"))

    def test_repeated_authors(self):
        """Require complete matched trials, original grades and separately pinned holdout replays."""
        root = CASE / "authors/repeated"
        data = read_json(root / "results.json")
        pilot = read_json(CASE / "authors/results/results.json")
        for key in ("revisions", "limit", "controller", "node", "modules"):
            self.assertEqual(data[key], pilot[key])
        for path, digest in data["inputs"].items():
            self.assertEqual(AUTHOR_HISTORY.get(path, sha(CASE / path)), digest)
        starts = {(r["provider"], r["arm"]): r for r in pilot["runs"]}
        self.assertCountEqual([(r["trial"], r["provider"], r["arm"]) for r in data["runs"]],
                              [(i, *pair) for pair in starts for i in range(1, 4)])
        identities = {}
        extra = ["siblings", "move-delete", "fanout-retry"]
        for row in data["runs"]:
            arm = row["arm"]
            old = starts[row["provider"], arm]
            for key in ("model", "initial", "image", "gradeImages"):
                self.assertEqual(old[key], row[key])
            identity = row["prompt"], row["inputs"]
            self.assertEqual(identities.setdefault(arm, identity), identity)
            self.assertEqual(identity == (old["prompt"], old["inputs"]), arm not in ("parent", "candidate"))
            self.assertEqual(sha(root / row["filename"]), row["source"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["charged"] >= data["limit"], row["stop"] == "token-budget")
            replay = row["holdout"]
            self.assertEqual((arm, row["source"], row["gradeImages"]),
                             (replay["arm"], replay["source"], replay["images"]))
            for record, checks in ((row, CHECKS), (replay, CHECKS + extra)):
                self.assertEqual(record["kind"], "passed")
                self.assertEqual(record["verdicts"], dict(passed=checks, failed=None))
        records = data["calibration"]
        for arm in identities:
            self.assertEqual(records[arm + "-reference"]["verdicts"], dict(passed=CHECKS + extra, failed=None))
        for i, mode in enumerate(("wide", "delete", "retry")):
            record = records["csharp-skip-" + mode]
            self.assertEqual(record["kind"], "behavior")
            self.assertEqual(record["verdicts"], dict(passed=CHECKS + extra[:i], failed=extra[i],
                                                      reason=("document A", "document C", "document A")[i]))
        for arm in ("parent", "candidate"):
            record = records[arm]
            self.assertEqual(record["source"], records[arm + "-reference"]["source"])
            self.assertEqual((record["kind"], record["exitCode"], record["diagnostic"]),
                             ("runtime", 134, "Out of memory."))
        libs = data["replay"]["relations"]
        self.assertEqual(libs["parent"]["after"], libs["candidate"]["after"])

    def test_fresh_grouped(self):
        """Verify paired orders, SQL paths and layout without prescribing a timing winner."""
        report = read_json(CASE / "fresh-grouped.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        baseline = read_json(CASE / "grouped-sustained.json")["conditions"]
        self.assertEqual(data["revision"], baseline["revisions"]["candidate"])
        for path, digest in data["inputs"].items():
            expected = HISTORY["combinedRunner"]["sha256"] if path == "compare.py" else sha(CASE / path)
            self.assertEqual(digest, expected)
        for arm in ("upsert", "insert"):
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(data["cases"][arm + "_" + mode], baseline["cases"]["candidate_" + mode])
        rows = data["runs"]
        self.assertEqual(len(rows), 12)
        self.assertCountEqual([r["arm"] for r in rows[::2]], ["upsert", "insert"] * 3)
        for index, row in enumerate(rows):
            self.assertEqual(row["round"], index // 2)
            self.assertNotEqual(row["arm"], rows[index ^ 1]["arm"])
            self.assertEqual(row["storage"], dict(version=4, rows=2048, memberships=28736))
            self.assertEqual(row["verified"], 2048)
            cost = row["dependency"]
            self.assertEqual((cost["calls"], cost["rows"]), (103, 2048))
            self.assertEqual("on conflict" in cost["query"], row["arm"] == "upsert")

    def test_six_arm_authors(self):
        """Verify frozen submissions, identical paired starts, charged tokens and ordered check prefixes."""
        root = CASE / "authors/results"
        evidence = read_json(root / "results.json")
        self.assertEqual(evidence["limit"], 60000)
        self.assertEqual(evidence["revisions"], read_json(CASE / "typescript-sdk.json")["conditions"]["revisions"])
        for path, digest in evidence["inputs"].items():
            archived = {**HISTORY["beforeReaders"]["inputs"], **HISTORY["authorPilot"]["inputs"]}
            self.assertEqual(archived.get(path, sha(CASE / path)), digest)
        paired = {}
        providers = {"gpt": "gpt-6.2-sol", "claude": "claude-sonnet-5-5"}
        arms = ("csharp", "parent", "candidate", "conventional", "effect", "alchemy")
        self.assertCountEqual([(r["arm"], r["provider"]) for r in evidence["runs"]],
                              [(arm, provider) for arm in arms for provider in providers])
        for row in evidence["runs"]:
            arm = row["arm"]
            self.assertEqual(row["model"], providers[row["provider"]])
            identity = tuple(row[key] for key in ("inputs", "prompt", "initial", "image", "gradeImages"))
            self.assertEqual(paired.setdefault(arm, identity), identity)
            self.assertEqual(row["source"], sha(root / row["filename"]))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertGreater(row["charged"], 0)
            self.assertIn(row["stop"], ("completed", "token-budget", "wall-budget"))
            self.assertEqual(row["charged"] >= evidence["limit"], row["stop"] == "token-budget")
            if row["kind"] in ("passed", "behavior"):
                failed = row["verdicts"]["failed"]
                self.assertEqual(row["kind"], "passed" if failed is None else "behavior")
                self.assertEqual(row["verdicts"]["passed"], CHECKS if failed is None else CHECKS[:CHECKS.index(failed)])
            else:
                self.assertIn(row["kind"], ("typescript", "build", "runtime", "unsupported", "restore"))
                self.assertIsNone(row["verdicts"])

    def test_dependency_layouts(self):
        """Verify the baseline, owner equivalence and all six storage rounds without timing thresholds."""
        report = read_json(CASE / "dependencies.json")
        self.assertTrue(report["passed"])
        data = report["conditions"]
        self.assertEqual(data["revision"], read_json(CASE / "scan-comparison.json")["conditions"]["revisions"]["candidate"])
        paths = ("dependencies.py", "dependencies.sql", "compare.py", "benchmark/Program.cs",
                 "qualified.json", "scan-comparison.json")
        self.assertEqual(data["inputs"], fixed_baseline_inputs(paths))
        checks = {"fixture", "selectivity", "reverse", "distinct-pairs", "cascade", "rollback", "orphan"}
        checks.update(f"{name}-{i}" for name in ("all-keys", "changed") for i in range(7))
        self.assertEqual(data["checks"], dict.fromkeys(checks, True))
        # Each reverse lookup ends with an empty page. The rebuild scans 512 roots in pages of 20.
        calls = dict(insert=26, single=2, group=5, all=27, changed=1, unchanged=1)
        inserts = dict(edges=5696, owners=512)
        expected = {(i, layout, op) for i in range(1, 7) for layout in inserts for op in calls}
        for row in data["runs"]:
            op = row["operation"]
            key = row["round"], row["layout"], op
            self.assertIn(key, expected)
            expected.remove(key)
            self.assertEqual(row["calls"], calls[op])
            count = inserts[row["layout"]] if op == "insert" else int(op == "changed")
            self.assertEqual(row["fk_calls"], count)
            self.assertGreater(row["ms"], 0)
            self.assertGreater(row["plan_ms"], 0)
            if count:
                self.assertGreater(row["fk_ms"], 0)
        self.assertFalse(expected)

    def test_diagnostics(self):
        """Cross-check traced SQL counts against the original untraced workloads."""
        for experiment in ("postgres", "joins", "fresh", "joins-review"):
            fixed = experiment == "joins-review"
            series = experiment if fixed else f"{experiment}-comparison"
            timed = read_json(CASE / f"{series}.json")["conditions"]
            traced = read_json(CASE / f"{experiment}-diagnostics.json")["conditions"]
            self.assertTrue(traced["diagnostics"])
            self.assertEqual(timed["revisions"], traced["revisions"])
            self.check_schedule(traced, ("parent", "candidate"))
            for path, digest in traced["inputs"].items():
                if path == "compare.py":
                    runner = "fixedBaseline" if fixed else "diagnostics"
                    self.assertEqual(HISTORY["comparisonRunners"][runner]["sha256"], digest)
                else:
                    self.assertEqual(grouped_input(path), digest)
            expected = {(run["arm"], sample["mode"]): (sample["selects"], sample["rows"])
                        for run in timed["runs"] for sample in run["samples"]}
            counts = {}
            for run in traced["runs"]:
                for sample in run["samples"]:
                    key = run["arm"], sample["mode"]
                    driver = sample["driver"]
                    self.assertGreater(driver["calls"], 0)
                    self.assertGreaterEqual(driver["statements"], driver["calls"])
                    source = sample["source"]
                    self.assertEqual((source["selects"], source["rows"]), expected[key])
                    dependency = sample["dependency"]
                    self.assertGreater(dependency["calls"], 0)
                    self.assertEqual(dependency["inserted"] > 0,
                                     sample["mode"] == "rebuild" or
                                     (experiment == "postgres" and run["arm"] == "parent"))
                    observed = driver, dependency["calls"], dependency["inserted"]
                    self.assertEqual(observed, counts.setdefault(key, observed))
                    for group in (source, dependency):
                        self.assertGreater(group["planMs"], 0)
                        self.assertGreater(group["execMs"], 0)

    def check_schedule(self, report, arms, *, same_revision=False):
        """Require complete obligations, both expected failures and every arm ordering."""
        cases = read_json(CASE / "qualified.json")["conditions"]["cases"]
        self.assertEqual(set(report["revisions"]), {"parent", "candidate"})
        if same_revision:
            self.assertIn("groupedSource", report)
            self.assertEqual(report["revisions"]["parent"], report["revisions"]["candidate"])
        else:
            self.assertNotEqual(report["revisions"]["parent"], report["revisions"]["candidate"])
        for arm in report["revisions"]:
            for mode in ("reference", "drop_type", "drop_move"):
                self.assertEqual(report["cases"][f"{arm}_{mode}"], cases[f"cohesive_{mode}"])
        expected = [(i, arm) for i, order in enumerate(permutations(arms)) for arm in order]
        self.assertEqual([(r["round"], r["arm"]) for r in report["runs"]], expected)
        for run in report["runs"]:
            self.assertEqual([s["mode"] for s in run["samples"]], ["rebuild", "single", "group"])
            if not report.get("diagnostics"):
                self.assertEqual([s["roots"] for s in run["samples"]], [512, 1, 64])
