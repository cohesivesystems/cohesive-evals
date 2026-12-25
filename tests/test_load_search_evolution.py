"""Validate the paired evolution evidence and its stage boundaries without live databases."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import unittest

from cohesive_evals.evidence import read_json, sha

BASE = Path(__file__).resolve().parents[1] / "relations/sequence/materialized-view"
HERE = BASE / "twelve/evolution"
INHERITED = [
    "page", "collections", "shared", "late", "chain", "reassign", "move", "retry",
    "recovery", "overflow", "rebuild", "siblings", "move-delete", "fanout-retry",
]


class EvolutionQualificationTests(unittest.TestCase):
    """Reject incomplete clean runs, stale inputs and defects failing for the wrong reason."""

    @classmethod
    def setUpClass(cls):
        """Read the committed qualification independently of the launcher's import path."""
        cls.report = read_json(HERE / "qualified-current.json")
        cls.data = cls.report["conditions"]

    def test_provenance(self):
        """Require the SDK fix, stage sources, scorer, controls and inherited fixtures."""
        self.assertTrue(self.report["passed"])
        self.assertEqual(self.data["sdk"], "a11db86d17c73beb7da4b30c508e8a08abdb6379")
        paths = set(HERE.glob("*.py")) | set(HERE.glob("*.cs"))
        paths.update(HERE.glob("*/*.cs"))
        paths.update(HERE.glob("cases/*.cs.txt"))
        self.assertEqual(self.data["observerControls"], 50)
        paths.update(HERE / name for name in (
            "requirements.md", "obligations.md", "pilot/names/ObserverControls.cs.txt",
            "scorer/SqlControls.cs.txt"))
        paths.update(BASE / name for name in ("LoadSearch.csproj", "qualify.py"))
        paths.update(HERE.parent / name for name in (
            "scorer/Schema.cs", "authors/Holdout.cs.txt", "Contract.cs", "references/Conventional.cs",
            "indexed_sources.py", "compare.py", "qualify.py"))
        self.assertEqual(self.data["inputs"], {str(p.relative_to(BASE)): sha(p) for p in paths})

    def test_stage_pairs(self):
        """Verify cumulative cases, identical contracts and the first failing mutant observation."""
        ids = re.findall(r"^\| (EV-(BASE|\d+)-\d+) ", (HERE / "obligations.md").read_text(), re.MULTILINE)
        self.assertEqual(len(ids), 24)
        self.assertEqual(len({name for name, _ in ids}), len(ids))
        cases = self.data["cases"]
        self.assertEqual(len(cases), 30)
        targets = dict(enumerate(
            ["EV-08-2", "EV-09-1", "EV-10-1", "EV-11-1", "EV-12-2", "EV-13-3", "EV-14-2"], 8))
        for stage in range(7, 15):
            expected = INHERITED + [name for name, number in ids
                                    if stage >= (8 if number == "BASE" else int(number))]
            conventional = cases[f"conventional{stage}"]
            cohesive = cases[f"cohesive{stage}"]
            self.assertNotEqual(conventional["source"], cohesive["source"])
            for arm in ("conventional", "cohesive"):
                key = f"{arm}{stage}"
                clean = cases[key]
                self.assertTrue(clean["reopened"])
                self.assertEqual(clean["passed"], expected)
                self.assertEqual(clean["unexecuted"], [])
                self.assertIsNone(clean["failed"])
                self.assertIsNone(clean["fault"])
                for field in ("contract", "scorer"):
                    self.assertEqual(clean[field], conventional[field])
                if stage == 7:
                    continue
                control = cases[key + "_fault"]
                self.assertNotEqual(clean["source"], control["source"])
                for field in ("contract", "scorer"):
                    self.assertEqual(clean[field], control[field])
                self.assertTrue(control["fault"])
                self.assertTrue(control["reason"])
                self.assertEqual(control["failed"], targets[stage])
                position = expected.index(targets[stage])
                self.assertEqual(control["passed"], expected[:position])
                self.assertEqual(control["unexecuted"], expected[position + 1:])


class EvolutionPilotTests(unittest.TestCase):
    """Check the frozen author schedule and separation from the grader."""

    @classmethod
    def setUpClass(cls):
        """Read the checked-in hashes without importing live model controllers."""
        cls.pilot = read_json(HERE / "pilot/manifest.json")
        cls.qualified = read_json(HERE / "qualified.json")["conditions"]

    def test_packets(self):
        """Pin each independent starter to the preceding pass and only expose public files."""
        self.assertEqual(self.pilot["sdk"], self.qualified["sdk"])
        self.assertEqual(len(self.pilot["packets"]), 14)
        for arm in ("Conventional", "Cohesive"):
            expected = {"prompt.md", "request.md", "work/Search.cs", "work/Search.csproj",
                        "work/packages.lock.json", "work/SchemaChanges.cs", "work/Contract.cs"}
            if arm == "Cohesive":
                expected.add("work/SDK.md")
            for stage in range(8, 15):
                packet = self.pilot["packets"][f"{arm}{stage}"]
                self.assertEqual(set(packet), expected)
                cases = self.qualified["cases"]
                self.assertEqual(packet["work/Search.cs"], cases[f"{arm.lower()}{stage - 1}"]["source"])
                self.assertEqual(packet["work/Contract.cs"], cases[f"{arm.lower()}{stage}"]["contract"])
        feeds = self.pilot["feeds"]
        self.assertEqual(feeds["Conventional"],
                         {k: v for k, v in feeds["Cohesive"].items() if not k.startswith("lib/")})
        self.assertFalse(any("Testing" in k or "LoadSearch" in k for k in feeds["Cohesive"]))

    def test_schedule(self):
        """Count shared starts once and prevent crossover between models, arms or chains."""
        turns = self.pilot["schedule"]
        self.assertEqual(len(turns), 52)
        seen = set()
        for turn in turns:
            provider, arm, mode, stage = turn["name"].split("-")
            self.assertIn(provider, ("gpt", "claude"))
            self.assertIn(arm, ("Conventional", "Cohesive"))
            self.assertIn(int(stage), range(8, 15))
            self.assertEqual((provider, arm, int(stage)), (turn["provider"], turn["arm"], turn["stage"]))
            self.assertIn(mode, ["shared"] if stage == "8" else ["independent", "cumulative"])
            if mode == "cumulative":
                previous = "shared" if stage == "9" else mode
                self.assertEqual(turn["previous"], f"{provider}-{arm}-{previous}-{int(stage) - 1}")
                self.assertIn(turn["previous"], seen)
            else:
                self.assertIsNone(turn["previous"])
            self.assertNotIn(turn["name"], seen)
            seen.add(turn["name"])

    def test_inline_rerun(self):
        """Match the rerun to its schedule, sealed starters, submissions and separate replay."""
        folder = HERE / "pilot/inline"
        self.check_cohort(folder, folder / "qualified.json", {"diagnostic": "replay.json"})

    def test_route_names_rerun(self):
        """Verify the author packets, including the naming clarification limited to stage 14."""
        folder = HERE / "pilot/names"
        self.check_cohort(folder, folder / "qualified.json", {
            "diagnostic": "replay.json", "quoted": "quoted-pairs.json", "combined": "combined.json"})
        prior = read_json(HERE / "pilot/inline/manifest.json")
        current = read_json(folder / "manifest.json")
        for key in ("models", "seconds", "tokens", "execServer", "controllers", "image", "probe"):
            self.assertEqual(prior[key], current[key])
        self.assertEqual(prior["feeds"]["Conventional"], current["feeds"]["Conventional"])
        for name, packet in prior["packets"].items():
            changed = {key for key, digest in packet.items() if current["packets"][name][key] != digest}
            expected = {"work/SDK.md"} if name.startswith("Cohesive") else set()
            if name == "Cohesive8":
                expected.add("work/Search.cs")
            if name.endswith("14"):
                expected.update(("request.md", "prompt.md"))
            self.assertEqual(changed, expected, name)

    def check_cohort(self, folder, qualification, observers, *, missing=()):
        """Reconcile primary receipts and every replay against the stage and source digests."""
        manifest = read_json(folder / "manifest.json")
        primary = read_json(folder / "results/results.json")
        self.assertEqual(manifest["schedule"], self.pilot["schedule"])
        self.assertEqual(primary["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(primary["qualification"], sha(qualification))
        conditions = read_json(qualification)["conditions"]
        self.assertEqual(manifest["sdk"], conditions["sdk"])
        probe = read_json(HERE / "pilot/recheck.json")["probe"] if observers else sha(HERE / "scorer/Probe.cs")
        self.assertEqual(manifest["probe"], probe)
        seen = {manifest["probe"]}
        diagnostics = {}
        for label, filename in observers.items():
            replay = read_json(folder / filename)
            self.assertNotIn(replay["probe"], seen)
            seen.add(replay["probe"])
            self.assertEqual(len(replay["controls"]), 10)
            for control in replay["controls"]:
                self.assertTrue(control["kind"] == "passed" and control["reopened"])
                self.assertEqual(control["source"], conditions["cases"][control["name"].lower()]["source"])
            diagnostics[label] = iter(replay["runs"])
        submitted = {}
        with (folder / "sessions.csv").open(newline="") as stream:
            summary = list(csv.DictReader(stream))
        scheduled = [e for e in manifest["schedule"] if e["name"] not in missing]
        for entry, row, line in zip(scheduled, primary["runs"], summary, strict=True):
            name, stage, arm = entry["name"], entry["stage"], entry["arm"]
            self.assertEqual(name, row["name"])
            submitted[name] = sha(folder / "results" / (name + ".cs"))
            self.assertEqual(submitted[name], row["source"])
            starter = manifest["packets"][arm + str(stage)]["work/Search.cs"]
            self.assertEqual(starter, conditions["cases"][arm.lower() + str(stage - 1)]["source"])
            expected = submitted[entry["previous"]] if entry["previous"] else starter
            self.assertEqual(row["initial"], expected)
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            checks = conditions["cases"][arm.lower() + str(stage)]["passed"]
            scores = [row]
            for label, records in diagnostics.items():
                score = next(records) if stage >= 10 else row
                self.assertEqual(line[label], score["kind"])
                self.assertEqual(line[label + "Check"], score["failed"] or "")
                scores.append(score)
            self.assertEqual(line["name"], name)
            self.assertEqual(line["primary"], row["kind"])
            self.assertEqual(line["check"], row["failed"] or "")
            self.assertEqual(int(line["charged"]), row["charged"])
            for score in scores:
                self.assertEqual((score["name"], score["source"]), (name, row["source"]))
                if score["kind"] == "passed":
                    self.assertEqual(score["passed"], len(checks))
                    self.assertTrue(score["reopened"])
                elif score["kind"] == "behavior":
                    self.assertEqual(score["failed"], checks[score["passed"]])
                else:
                    self.assertIn(score["kind"], ("runtime", "unsupported", "build", "readback"))
        for records in diagnostics.values():
            self.assertIsNone(next(records, None))

    def test_public_plan_pilot(self):
        """Match primary grades to the public starters, paired controls and reviewed packets."""
        pilot = HERE / "pilot"
        folder = pilot / "public"
        matrix = HERE / "qualified-current.json"
        missing = ("claude-Conventional-cumulative-13", "claude-Conventional-cumulative-14")
        self.check_cohort(folder, matrix, {}, missing=missing)
        conditions = read_json(matrix)["conditions"]
        manifest = read_json(folder / "manifest.json")
        calibration = read_json(folder / "calibration.json")
        self.assertEqual(calibration["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(calibration["qualification"], sha(matrix))
        self.assertEqual(set(calibration["cases"]), set(manifest["packets"]))
        for key, control in calibration["cases"].items():
            case = conditions["cases"][key.lower()]
            self.assertEqual(control, dict(source=case["source"], passed=len(case["passed"]), reopened=True))

        # Only the qualified Cohesive starters, SDK, guide and observer changed.
        prior = read_json(pilot / "names/manifest.json")
        preview = read_json(pilot / "preview/results.json")
        prior.update(sdk=preview["sdk"], probe=preview["probe"])
        prior["feeds"]["Cohesive"] = preview["feed"]
        for stage in range(8, 15):
            packet = prior["packets"][f"Cohesive{stage}"]
            packet["work/SDK.md"] = preview["guide"]
            packet["work/Search.cs"] = conditions["cases"][f"cohesive{stage - 1}"]["source"]
        self.assertEqual(manifest, prior)
        primary = read_json(folder / "results/results.json")
        runs = primary["runs"]
        self.assertEqual(len(runs), 50)
        interruption = primary["interruption"]
        self.assertEqual((interruption["name"], interruption["blocked"]), missing)
        self.assertEqual(interruption["kind"], "provider-limit")
        self.assertTrue(interruption["unchanged"])
        by_name = {row["name"]: row for row in runs}
        self.assertEqual(interruption["initial"], by_name["claude-Conventional-cumulative-12"]["source"])
        self.assertEqual({p.stem for p in (folder / "results").glob("*.cs")}, set(by_name))
        replay = read_json(folder / "sensitivity.json")
        self.assertNotEqual(replay["probe"], manifest["probe"])
        self.assertEqual(replay["controls"], 62)
        unsupported = {r["name"] for r in runs if r["kind"] == "unsupported"}
        for row in replay["runs"]:
            unsupported.remove(row["name"])
            self.assertEqual(row["source"], by_name[row["name"]]["source"])
            key = "conventional" + row["name"].split("-")[-1]
            self.assertEqual(row["kind"], "passed")
            self.assertEqual(row["passed"], len(conditions["cases"][key]["passed"]))
            self.assertTrue(row["reopened"])
        self.assertFalse(unsupported)
        with (folder / "sessions.csv").open(newline="") as f:
            for row, record in zip(csv.DictReader(f), runs, strict=True):
                for key in ("uncached", "output", "commands", "initialLOC", "submissionLOC", "added", "removed"):
                    self.assertEqual(int(row[key]), record[key])
                self.assertEqual(row["stop"], record["stop"])
                self.assertIn(row["stop"], ("completed", "token-budget", "wall-budget"))

    def test_public_starter_experiment(self):
        """Match each balanced trial to its qualified starter and original observer."""
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        public = HERE / "pilot/public"
        folder = public / "structure"
        manifest = read_json(folder / "manifest.json")
        results = read_json(folder / "results/results.json")
        self.assertEqual(manifest["parent"], sha(public / "manifest.json"))
        self.assertEqual(manifest["qualification"], sha(HERE / "qualified-current.json"))
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(results["images"], read_json(public / "results/results.json")["images"])
        pairs = {("Conventional", s): {"joins", "lookups"} for s in (10, 12, 14)}
        pairs["Cohesive", 14] = {"fragment", "inline"}
        order = {}
        names = set()
        for entry, row in zip(manifest["schedule"], results["runs"], strict=True):
            arm, stage, style = entry["arm"], entry["stage"], entry["style"]
            trial = entry["trial"]
            name = f"gpt-{arm}-{style}-{stage}-{trial}"
            self.assertEqual((entry["name"], row["name"]), (name, name))
            self.assertEqual((entry["provider"], entry["previous"]), ("gpt", None))
            self.assertNotIn(name, names)
            names.add(name)
            order.setdefault((arm, stage, trial), []).append(style)
            case = cases[arm.lower() + str(stage - 1)]
            control = manifest["controls"][f"{arm}{stage}-{style}"]
            self.assertEqual(control["original"], case["source"])
            self.assertEqual(control["scorer"], case["scorer"])
            self.assertEqual(control["checks"], len(case["passed"]))
            self.assertTrue(control["reopened"])
            self.assertEqual(control["source"] == case["source"], style in ("joins", "fragment"))
            self.assertEqual(row["initial"], control["source"])
            self.assertEqual(row["source"], sha(folder / "results" / (name + ".cs")))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            if row["throughBuild"] is not None:
                self.assertTrue(0 < row["throughBuild"] <= row["charged"])
            checks = cases[arm.lower() + str(stage)]["passed"]
            if row["kind"] == "passed":
                self.assertTrue(row["reopened"])
                self.assertEqual(row["passed"], len(checks))
                self.assertIsNone(row["failed"])
            elif row["kind"] == "behavior":
                self.assertEqual(row["failed"], checks[row["passed"]])
            else:
                self.assertIn(row["kind"], ("build", "runtime", "readback", "unsupported"))
        diagnostic = read_json(folder / "diagnostic.json")
        self.assertNotEqual(diagnostic["probe"], sha(HERE / "scorer/Probe.cs"))
        self.assertEqual(diagnostic["controls"], 60)
        unsupported = {row["name"]: row["source"] for row in results["runs"] if row["kind"] == "unsupported"}
        for replay in diagnostic["runs"]:
            self.assertEqual(replay["source"], unsupported.pop(replay["name"]))
            if replay["kind"] == "passed":
                _, arm, _, stage, _ = replay["name"].split("-")
                self.assertEqual(replay["passed"], len(cases[arm.lower() + stage]["passed"]))
                self.assertTrue(replay["reopened"])
        self.assertFalse(unsupported)
        self.assertEqual(len(names), 16)
        self.assertEqual(names, {p.stem for p in (folder / "results").glob("*.cs")})
        for (arm, stage), styles in pairs.items():
            self.assertEqual(set(order[arm, stage, 1]), styles)
            self.assertEqual(order[arm, stage, 1], order[arm, stage, 2][::-1])

    def check_author_result(self, folder, name, row, control, checks):
        """Verify sealed source, usage and primary outcome against the scheduled task."""
        self.assertEqual(row["initial"], control["source"])
        self.assertEqual(row["source"], sha(folder / "results" / (name + ".cs")))
        self.assertEqual(row["charged"], row["uncached"] + row["output"])
        self.assertIn(row["stop"], ("completed", "token-budget", "wall-budget"))
        if row["throughBuild"] is not None:
            self.assertTrue(0 < row["throughBuild"] <= row["charged"])
        if row["kind"] == "passed":
            self.assertEqual((row["passed"], row["failed"], row["reopened"]), (len(checks), None, True))
        elif row["kind"] == "behavior":
            self.assertEqual(row["failed"], checks[row["passed"]])
        else:
            self.assertIn(row["kind"], ("build", "runtime", "readback", "unsupported"))

    def check_conventional_study(self, folder, styles, stages=(10, 12, 14), *, reverse_block=True):
        """Bind each helper comparison to the control, donor, grade and reversed repeat."""
        public = HERE / "pilot/public"
        study = read_json(folder / "manifest.json")
        results = read_json(folder / "results/results.json")
        self.assertEqual(study["parent"], sha(public / "manifest.json"))
        self.assertEqual(study["qualification"], sha(HERE / "qualified-current.json"))
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(results["images"], read_json(public / "results/results.json")["images"])
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        order = {}
        sources = set()
        self.assertEqual(len(study["schedule"]), 2 * len(stages) * len(styles))
        for entry, row in zip(study["schedule"], results["runs"], strict=True):
            stage, style, trial = entry["stage"], entry["style"], entry["trial"]
            name = f"gpt-Conventional-{style}-{stage}-{trial}"
            self.assertEqual((entry["name"], row["name"]), (name, name))
            self.assertEqual((entry["provider"], entry["arm"], entry["previous"]), ("gpt", "Conventional", None))
            order.setdefault((stage, trial), []).append(style)
            sources.add(name)
            control = study["controls"][f"Conventional{stage}-{style}"]
            prior = cases[f"conventional{stage-1}"]
            self.assertEqual(control["original"], prior["source"])
            self.assertEqual(control["donor"], sha(public / "results" / f"gpt-Conventional-cumulative-{stage-1}.cs"))
            if "original" in styles:
                self.assertEqual(control["source"] == control["donor"], style == "original")
            self.assertEqual(control["scorer"], prior["scorer"])
            self.assertEqual(control["checks"], len(prior["passed"]))
            self.assertTrue(control["reopened"])
            self.check_author_result(folder, name, row, control, cases[f"conventional{stage}"]["passed"])
        self.assertEqual(len({c["source"] for c in study["controls"].values()}), len(stages) * len(styles))
        self.assertEqual(sources, {p.stem for p in (folder / "results").glob("*.cs")})
        for stage in stages:
            self.assertCountEqual(order[stage, 1], styles)
            self.assertCountEqual(order[stage, 2], styles)
            if reverse_block:
                self.assertEqual(order[stage, 1], order[stage, 2][::-1])
        return results

    def test_matched_page_key_results(self):
        """Require a reconciled submission and grade for each of the 12 matched pairs."""
        public = HERE / "pilot/public"
        folder = public / "structure/matched"
        study = read_json(folder / "manifest.json")
        results = read_json(folder / "results/results.json")
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(results["images"], read_json(public / "results/results.json")["images"])
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        names = set()
        for entry, row in zip(study["schedule"], results["runs"], strict=True):
            arm, stage = entry["arm"], entry["stage"]
            name = entry["name"]
            self.assertEqual(row["name"], name)
            names.add(name)
            control = study["controls"][f"{arm}{stage}-matched"]
            checks = cases[f"{arm.lower()}{stage}"]["passed"]
            self.check_author_result(folder, name, row, control, checks)
        self.assertEqual(len(names), 24)
        self.assertEqual(names, {p.stem for p in (folder / "results").glob("*.cs")})
        self.check_pair_replay(folder, results)

    def test_matched_read_only_review(self):
        """Check equal scenarios, the adopted guide and each review's exact predecessor and score."""
        matched = HERE / "pilot/public/structure/matched"
        folder = matched / "review"
        study = read_json(folder / "manifest.json")
        archive = read_json(folder / "results.json")
        answers = read_json(folder / "answers.json")
        self.assertEqual(study["cumulative"], sha(matched / "chains/results/results.json"))
        self.assertEqual(archive["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(sha(matched / "SDK.md"),
                         read_json(matched / "paths/manifest.json")["treatments"]["notes"]["SDK.md"])
        for file, digest in study["sealed"].items():
            self.assertEqual(sha(folder / file), digest)
        expected = {(s, t, a) for s in (11, 12) for t in range(1, 5) for a in ("Cohesive", "Conventional")}
        inputs = {}
        for slot, row in zip(study["schedule"], archive["runs"], strict=True):
            stage, trial, arm = slot["stage"], slot["trial"], slot["arm"]
            expected.remove((stage, trial, arm))
            name = f"gpt-{arm}-review-{stage}-{trial}"
            self.assertEqual(slot["name"], name)
            self.assertEqual(slot, {k: row[k] for k in slot})
            packet = study["packets"][name]
            files = packet["files"].copy()
            source = matched / f"chains/results/gpt-{arm}-cumulative-{stage}-{trial}.cs"
            self.assertEqual(files.pop("Search.cs"), sha(source))
            if arm == "Cohesive":
                self.assertEqual(files.pop("SDK.md"), sha(matched / "SDK.md"))
            self.assertEqual(set(files), {"Contract.cs", "SchemaChanges.cs"})
            self.assertEqual(inputs.setdefault(stage, (files, packet["prompt"])), (files, packet["prompt"]))
            self.assertEqual(row["fileChanges"], 0)
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["grade"]["confidence"], answers[name]["confidence"])
        self.assertFalse(expected)
        self.assertEqual(set(answers), set(study["packets"]))

    def test_relationship_guide_and_preview_factorial(self):
        """Cross all four treatments on the original eight cumulative checkpoints."""
        parent = HERE / "pilot/public/structure/matched"
        folder = parent / "paths"
        study = read_json(folder / "manifest.json")
        results = read_json(folder / "results/results.json")
        audit = read_json(folder / "activity.json")
        chains = parent / "chains"
        prior = read_json(chains / "manifest.json")
        self.assertEqual(study["cumulative"], sha(chains / "results/results.json"))
        self.assertEqual(results["images"], read_json(chains / "results/results.json")["images"])
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(audit["results"], sha(folder / "results/results.json"))
        for key in ("parent", "qualification"):
            self.assertEqual(study[key], prior[key])
        treatments = study["treatments"]
        self.assertEqual(treatments["baseline"], {"SDK.md": prior["guide"]})
        self.assertEqual(len({t["SDK.md"] for t in treatments.values()}), 4)
        self.assertEqual(treatments["runner"]["preview.sh"], treatments["both"]["preview.sh"])
        self.assertNotIn("preview.sh", treatments["notes"])
        expected = {(stage, trial, variant) for stage in (10, 11) for trial in range(1, 5)
                    for variant in ("baseline", "notes", "runner", "both")}
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        seen = set()
        for entry, row, trace in zip(study["schedule"], results["runs"], audit["runs"], strict=True):
            stage, trial, variant = entry["stage"], entry["trial"], entry["style"]
            name = f"gpt-Cohesive-{variant}-{stage}-{trial}"
            self.assertEqual((entry["name"], row["name"], trace["name"]), (name, name, name))
            source = sha(chains / "results" / f"gpt-Cohesive-cumulative-{stage-1}-{trial}.cs")
            self.assertEqual(study["starts"][name], source)
            checks = cases[f"cohesive{stage}"]["passed"]
            self.check_author_result(folder, name, row, {"source": source}, checks)
            self.assertNotIn(name, seen)
            seen.add(name)
            expected.remove((stage, trial, variant))
        self.assertFalse(expected)
        self.assertEqual(seen, {p.stem for p in (folder / "results").glob("*.cs")})

    def test_cumulative_trial_lineage(self):
        """Check every source handoff within one arm and trial, even across unsupported grades."""
        parent = HERE / "pilot/public/structure/matched"
        folder = parent / "chains"
        study = read_json(folder / "manifest.json")
        previous = read_json(parent / "broad/manifest.json")
        results = read_json(folder / "results/results.json")
        audit = read_json(folder / "diagnostics.json")
        self.assertEqual(study["reviewed"], sha(parent / "broad/manifest.json"))
        for key in ("parent", "qualification", "guide"):
            self.assertEqual(study[key], previous[key])
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(results["images"], read_json(parent / "broad/results/results.json")["images"])
        self.assertEqual(audit["results"], sha(folder / "results/results.json"))
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        order = {}
        names = {}
        self.assertEqual(len(study["schedule"]), 56)
        for entry, row, commands in zip(study["schedule"], results["runs"], audit["runs"], strict=True):
            arm, stage, trial = entry["arm"], entry["stage"], entry["trial"]
            name = f"gpt-{arm}-cumulative-{stage}-{trial}"
            self.assertEqual((entry["name"], row["name"], commands["name"]), (name, name, name))
            self.assertEqual((entry["provider"], entry["style"]), ("gpt", "cumulative"))
            self.assertNotIn(name, names)
            order.setdefault((stage, trial), []).append(arm)
            if stage == 8:
                self.assertIsNone(entry["previous"])
                source = previous["controls"][f"{arm}8-matched"]["source"]
                self.assertEqual(study["starts"][arm], source)
            else:
                prior = f"gpt-{arm}-cumulative-{stage-1}-{trial}"
                self.assertEqual(entry["previous"], prior)
                self.assertEqual(row["initialLOC"], names[prior]["submissionLOC"])
                source = names[prior]["source"]
            self.check_author_result(folder, name, row, {"source": source}, cases[f"{arm.lower()}{stage}"]["passed"])
            names[name] = row
        self.assertEqual(set(names), {p.stem for p in (folder / "results").glob("*.cs")})
        for stage in range(8, 15):
            for trial in range(1, 5):
                self.assertCountEqual(order[stage, trial], ("Conventional", "Cohesive"))
                if stage > 8:
                    self.assertEqual(order[stage, trial], order[stage-1, trial][::-1])

        unsupported = {name for name, row in names.items() if row["kind"] == "unsupported"}
        probes = set()
        for stage in (12, 13, 14):
            diagnostic = read_json(folder / f"alias{stage}.json")
            probes.add(diagnostic["probe"])
            self.assertEqual(diagnostic["controls"], 58)
            replay, = diagnostic["runs"]
            name = f"gpt-Conventional-cumulative-{stage}-1"
            self.assertEqual(replay["name"], name)
            unsupported.remove(name)
            self.assertEqual(replay["source"], names[name]["source"])
            checks = cases[f"conventional{stage}"]["passed"]
            self.assertEqual((replay["kind"], replay["passed"], replay["reopened"]), ("passed", len(checks), True))
        self.assertEqual(len(probes), 1)
        self.assertFalse(unsupported)

    def test_broad_reviewed_starts(self):
        """Verify the complete seven-stage cohort, balanced order, lineage and sealed evidence."""
        parent = HERE / "pilot/public/structure/matched"
        folder = parent / "broad"
        study = read_json(folder / "manifest.json")
        previous = read_json(parent / "manifest.json")
        results = read_json(folder / "results/results.json")
        audit = read_json(folder / "diagnostics.json")
        self.assertEqual(study["matched"], sha(parent / "manifest.json"))
        for key in ("parent", "qualification"):
            self.assertEqual(study[key], previous[key])
        self.assertNotEqual(study["guide"], read_json(parent / "guide/manifest.json")["guide"])
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(results["images"], read_json(parent / "results/results.json")["images"])
        self.assertEqual(audit["results"], sha(folder / "results/results.json"))
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        self.assertEqual(len(study["controls"]), 14)
        self.assertEqual(len(study["schedule"]), 56)
        order = {}
        names = set()
        for entry, row, commands in zip(study["schedule"], results["runs"], audit["runs"], strict=True):
            arm, stage, trial = entry["arm"], entry["stage"], entry["trial"]
            name = f"gpt-{arm}-matched-{stage}-{trial}"
            self.assertEqual((entry["name"], row["name"], commands["name"]), (name, name, name))
            self.assertEqual((entry["provider"], entry["previous"], entry["style"]), ("gpt", None, "matched"))
            self.assertLessEqual(len(commands["exits"]), row["commands"])
            order.setdefault((stage, trial), []).append(arm)
            names.add(name)
            key = f"{arm}{stage}-matched"
            control = study["controls"][key]
            prior = cases[f"{arm.lower()}{stage-1}"]
            self.assertEqual(control["original"], prior["source"])
            self.assertEqual(control["source"] != control["original"], arm == "Conventional" and stage >= 10)
            self.assertEqual(control["scorer"], prior["scorer"])
            self.assertEqual(control["checks"], len(prior["passed"]))
            self.assertTrue(control["reopened"])
            if stage >= 12:
                self.assertEqual(control, previous["controls"][key])
            self.check_author_result(folder, name, row, control, cases[f"{arm.lower()}{stage}"]["passed"])
        self.assertEqual(names, {p.stem for p in (folder / "results").glob("*.cs")})
        for stage in range(8, 15):
            for trial in range(1, 5):
                self.assertCountEqual(order[stage, trial], ("Conventional", "Cohesive"))
                if trial > 1:
                    self.assertEqual(order[stage, trial], order[stage, trial-1][::-1])

        self.check_stage12_windows(folder)
        # Replays remain separate from the original runtime and observer outcomes.
        exceptions = {r["name"]: r for r in results["runs"] if r["kind"] != "passed"}
        for file in ("setup_check", "values_check", "alias_2", "alias_4"):
            replay = read_json(folder / (file + ".json"))
            if file == "setup_check":
                kind = "runtime"
            else:
                kind = "unsupported"
                self.assertEqual(replay["controls"], 58)
                replay = replay["runs"]
            for record in replay:
                original = exceptions.pop(record["name"])
                self.assertEqual(original["kind"], kind)
                self.assertEqual(record["source"], original["source"])
                stage = int(record["name"].split("-")[-2])
                checks = cases[f"conventional{stage}"]["passed"]
                self.assertEqual((record["kind"], record["passed"], record["reopened"]),
                                 ("passed", len(checks), True))
        self.assertFalse(exceptions)

    def test_stage12_verification_windows(self):
        """Reconcile the separate event analysis with the original stage 12 usage records."""
        self.check_stage12_windows(HERE / "pilot/public/structure/matched")

    def test_stage12_guide_comparison(self):
        """Only the packet guide changes between corresponding stage 12 trials."""
        parent = HERE / "pilot/public/structure/matched"
        folder = parent / "guide"
        study = read_json(folder / "manifest.json")
        previous = read_json(parent / "manifest.json")
        self.assertEqual(study["matched"], sha(parent / "manifest.json"))
        self.assertEqual(study["schedule"], [r for r in previous["schedule"] if r["stage"] == 12])
        for key in ("parent", "qualification"):
            self.assertEqual(study[key], previous[key])
        packet = read_json(HERE / "pilot/public/manifest.json")["packets"]["Cohesive12"]
        self.assertNotEqual(study["guide"], packet["work/SDK.md"])
        results = read_json(folder / "results/results.json")
        self.assertEqual(results["manifest"], sha(folder / "manifest.json"))
        self.assertEqual(results["images"], read_json(parent / "results/results.json")["images"])
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        prior = {r["name"]: r for r in read_json(parent / "results/results.json")["runs"]}
        self.assertEqual(len(results["runs"]), 8)
        for entry, row in zip(study["schedule"], results["runs"], strict=True):
            arm = entry["arm"]
            key = f"{arm}12-matched"
            self.assertEqual(study["controls"][key], previous["controls"][key])
            self.assertEqual(row["name"], entry["name"])
            self.assertEqual(row["kind"], "passed")
            if arm == "Cohesive":
                self.assertEqual(row["source"], prior[row["name"]]["source"])
            checks = cases[f"{arm.lower()}12"]["passed"]
            self.check_author_result(folder, row["name"], row, study["controls"][key], checks)
        self.check_stage12_windows(folder)

    def check_stage12_windows(self, folder):
        """Check that each archived phase total covers the entire corresponding session."""
        results = folder / "results/results.json"
        audit = read_json(folder / "verification.json")
        self.assertEqual(audit["results"], sha(results))
        expected = {r["name"]: r for r in read_json(results)["runs"] if "-12-" in r["name"]}
        self.assertEqual(len(expected), 8)
        for split in audit["runs"]:
            row = expected.pop(split["name"])
            self.assertEqual(split["throughBuild"] + split["afterBuild"], row["charged"])
            if row["throughBuild"] is not None:
                self.assertEqual(split["throughBuild"], row["throughBuild"])
            self.assertTrue(0 <= split["followingXml"] <= split["throughBuild"])
            if split["previewOutcomes"]:
                self.assertTrue(0 <= split["afterFirstRun"] <= split["afterBuild"])
            else:
                self.assertIsNone(split["afterFirstRun"])
        self.assertFalse(expected)

    def test_matched_page_key_starters(self):
        """Check prior-stage provenance and balanced, independent conventional and SDK starts."""
        public = HERE / "pilot/public"
        study = read_json(public / "structure/matched/manifest.json")
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        self.assertEqual(study["parent"], sha(public / "manifest.json"))
        self.assertEqual(study["qualification"], sha(HERE / "qualified-current.json"))
        self.assertEqual(len(study["controls"]), 6)
        self.assertEqual(len(study["schedule"]), 24)
        arms = ("Conventional", "Cohesive")
        order = {}
        for row in study["schedule"]:
            arm, stage, trial = row["arm"], row["stage"], row["trial"]
            self.assertEqual(row["name"], f"gpt-{arm}-matched-{stage}-{trial}")
            self.assertEqual((row["provider"], row["previous"], row["style"]), ("gpt", None, "matched"))
            order.setdefault((stage, trial), []).append(arm)
            control = study["controls"][f"{arm}{stage}-matched"]
            prior = cases[f"{arm.lower()}{stage-1}"]
            self.assertEqual(control["original"], prior["source"])
            self.assertEqual(control["source"] == control["original"], arm == "Cohesive")
            self.assertEqual(control["scorer"], prior["scorer"])
            self.assertEqual(control["checks"], len(prior["passed"]))
            self.assertTrue(control["reopened"])
        for stage in (12, 13, 14):
            for trial in range(1, 5):
                self.assertCountEqual(order[stage, trial], arms)
                if trial > 1:
                    self.assertEqual(order[stage, trial], order[stage, trial-1][::-1])

    def test_page_key_results(self):
        """Verify all three readers against the same scheduled controls and target checks."""
        folder = HERE / "pilot/public/structure/page-keys"
        settings = ("base", "owners", "publication", "owners_publication")
        styles = [f"{reader}_{setting}" for reader in ("gpt", "reviewed", "keys") for setting in settings]
        # The control test checks repeat order within each triple instead of the whole stage.
        results = self.check_conventional_study(folder, styles, stages=(12, 14), reverse_block=False)
        self.check_pair_replay(folder, results)

    def test_page_key_controls(self):
        """Bind every matched triple to its component parent and prior-stage grade."""
        structure = HERE / "pilot/public/structure"
        folder = structure / "page-keys"
        study = read_json(folder / "manifest.json")
        prior = read_json(structure / "swaps/manifest.json")
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        self.assertEqual(study["components"], sha(structure / "swaps/manifest.json"))
        self.assertEqual(study["parent"], prior["parent"])
        self.assertEqual(study["qualification"], prior["qualification"])
        self.assertEqual(len({c["source"] for c in study["controls"].values()}), 24)
        order = {}
        for row in study["schedule"]:
            reader, setting = row["style"].split("_", 1)
            stage, trial = row["stage"], row["trial"]
            order.setdefault((stage, setting, trial), []).append(reader)
            suffix = "" if setting == "base" else setting
            if reader != "gpt":
                suffix = f"reader_{suffix}" if suffix else "reader"
            control = study["controls"][f"Conventional{stage}-{row['style']}"]
            parent = prior["controls"][f"Conventional{stage}-{suffix or 'original'}"]
            self.assertEqual(control["source"] != parent["source"], reader == "keys")
            for key in ("donor", "original", "checks", "reopened", "scorer"):
                self.assertEqual(control[key], parent[key])
            self.assertIsNone(row["previous"])
            self.assertEqual((row["provider"], row["arm"]), ("gpt", "Conventional"))
        self.assertEqual(len(study["schedule"]), 48)
        target = read_json(folder / "target.json")
        for stage in (12, 14):
            result = target[f"Conventional{stage}"]
            case = cases[f"conventional{stage}"]
            self.assertEqual(result["scorer"], case["scorer"])
            self.assertEqual(result["passed"], len(case["passed"]))
            self.assertTrue(result["reopened"])
            for setting in ("base", "owners", "publication", "owners_publication"):
                self.assertCountEqual(order[stage, setting, 1], ("gpt", "reviewed", "keys"))
                self.assertEqual(order[stage, setting, 1], order[stage, setting, 2][::-1])

    def test_gpt_component_swaps(self):
        """Verify all component combinations and the exact cumulative baselines."""
        folder = HERE / "pilot/public/structure/swaps"
        styles = ("original", "reader", "owners", "publication", "reader_owners",
                  "reader_publication", "owners_publication", "reader_owners_publication")
        results = self.check_conventional_study(folder, styles)
        failures = {r["name"]: r["source"] for r in results["runs"] if r["kind"] == "runtime"}
        for record in read_json(folder / "array_check.json"):
            self.assertEqual(record["source"], failures.pop(record["name"]))
            self.assertNotEqual(record["source"], record["edited"])
            self.assertEqual((record["kind"], record["passed"], record["reopened"]), ("passed", 25, True))
        self.assertFalse(failures)

    def test_conventional_infrastructure(self):
        """Keep the helper study's diagnostic separate from the frozen primary."""
        folder = HERE / "pilot/public/structure/infrastructure"
        results = self.check_conventional_study(folder, ("reviewed", "owners", "publication", "both"))
        self.check_pair_replay(folder, results)

    def check_pair_replay(self, folder, results):
        """Match each diagnostic to its original unsupported stage 12 submission."""
        cases = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        diagnostic = read_json(folder / "pair_replay.json")
        self.assertEqual(diagnostic["controls"], 58)
        self.assertNotEqual(diagnostic["probe"], sha(HERE / "scorer/Probe.cs"))
        unsupported = {r["name"]: r["source"] for r in results["runs"] if r["kind"] == "unsupported"}
        for replay in diagnostic["runs"]:
            self.assertEqual(replay["source"], unsupported.pop(replay["name"]))
            self.assertEqual(replay["kind"], "passed")
            self.assertEqual(replay["passed"], len(cases["conventional12"]["passed"]))
            self.assertTrue(replay["reopened"])
        self.assertFalse(unsupported)

    def test_public_plan_qualification(self):
        """Preserve conventional sources and every historical reference verdict."""
        previous = read_json(HERE / "pilot/names/qualified.json")["conditions"]["cases"]
        current = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        self.assertEqual(previous.keys(), current.keys())
        for key, case in current.items():
            # The earlier observer used a different pair assertion from stage 10 on.
            old = previous[key]
            self.assertEqual(case["source"] != old["source"], key.startswith("cohesive"), key)
            self.assertEqual(case, dict(old, source=case["source"], scorer=case["scorer"]), key)

    def test_offline_preview_stage10(self):
        """Check rerun ancestry, the pinned observer, and exact prefix and usage accounting."""
        prior = HERE / "pilot/names"
        folder = HERE / "pilot/preview"
        report = read_json(folder / "results.json")
        qualified = read_json(folder / "qualified.json")
        conditions = qualified["conditions"]
        self.assertTrue(qualified["passed"])
        self.assertEqual(report["sdk"], "a11db86d17c73beb7da4b30c508e8a08abdb6379")
        self.assertEqual(conditions["sdk"], report["sdk"])
        self.assertEqual(report["prior"], sha(prior / "manifest.json"))
        self.assertEqual(report["probe"], sha(HERE / "scorer/Probe.cs"))
        self.assertEqual(conditions["observerControls"], 50)
        # Preview used the pre-public starter with the newly qualified native scorer.
        previous = read_json(prior / "qualified.json")["conditions"]["cases"]
        current = read_json(HERE / "qualified-current.json")["conditions"]["cases"]
        self.assertEqual(conditions["cases"], {
            k: dict(v, scorer=current[k]["scorer"]) for k, v in previous.items() if "10" in k})
        original = read_json(prior / "results/results.json")["runs"]
        old = [row for row in original if row["name"].endswith("-10")]
        self.assertEqual(len(report["runs"]), 8)
        for before, row in zip(old, report["runs"], strict=True):
            name = row["name"]
            self.assertEqual(before["name"], name)
            self.assertEqual(before["initial"], row["initial"])
            self.assertEqual(sha(folder / (name + ".cs")), row["source"])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            if name.startswith("gpt-"):
                split = row["phases"]
                self.assertEqual(split["throughBuild"] + split["afterBuild"], row["charged"])
                self.assertLessEqual(split["laterCommands"], row["commands"])
            checks = conditions["cases"][name.split("-")[1].lower() + "10"]["passed"]
            if row["kind"] == "passed":
                self.assertEqual(row["passed"], len(checks))
                self.assertTrue(row["reopened"])
            elif row["kind"] == "behavior":
                self.assertEqual(row["failed"], checks[row["passed"]])
            else:
                self.assertIn(row["kind"], ("unsupported", "runtime", "build", "readback"))
                self.assertIsNone(row["failed"])

    def test_native_observer_replay(self):
        """Compare both new replay digests with reviewed grades, including partial failures."""
        pilot = HERE / "pilot"
        replay = read_json(pilot / "observer-replay.json")
        self.assertEqual(replay["probe"], sha(HERE / "scorer/Probe.cs"))
        self.assertEqual(replay["aliasCase"], sha(HERE / "cases/10.cs.txt"))
        for cohort, diagnostic in (("names", "combined.json"), ("inline", "replay.json")):
            folder = pilot / cohort
            original = read_json(folder / "results/results.json")["runs"]
            reviewed = read_json(folder / diagnostic)["runs"]
            # Diagnostic replays only covered stages 10–14. Earlier grades are primary.
            grades = {r["name"]: r for r in original + reviewed}
            fields = ("name", "source", "kind", "passed", "failed", "reopened")
            rows = [{key: grades[name][key] for key in fields} for name in sorted(grades)]
            evidence = replay["cohorts"][cohort]
            self.assertEqual(evidence["submissions"], len(rows))
            self.assertEqual(evidence["passed"], sum(r["kind"] == "passed" for r in rows))
            digest = sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
            self.assertEqual(evidence["scores"], digest, cohort)

    def test_registration_replay(self):
        """Bind the adapter-only replay to the original controls and unmodified answers."""
        folder = HERE / "pilot/inline"
        replay = read_json(folder / "registration-replay.json")
        manifest = read_json(folder / "manifest.json")
        self.assertEqual(replay["probe"], manifest["probe"])
        self.assertEqual(replay["original"], manifest["feeds"]["Cohesive"]["lib/Cohesive.Adapters.Postgres.dll"])
        self.assertNotEqual(replay["adapter"], replay["original"])
        cases = read_json(folder / "qualified.json")["conditions"]["cases"]
        for stage, control in zip(range(8, 15), replay["controls"], strict=True):
            self.assertEqual(control["name"], f"Cohesive{stage}")
            self.assertEqual(control["source"], cases[f"cohesive{stage}"]["source"])
            self.assertTrue(control["kind"] == "passed" and control["reopened"])
        original = {r["name"]: r for r in read_json(folder / "results/results.json")["runs"]}
        expected = {e["name"]: e["stage"] for e in manifest["schedule"] if e["arm"] == "Cohesive"}
        for row in replay["runs"]:
            stage = expected.pop(row["name"])
            prior = original[row["name"]]
            self.assertEqual((row["source"], row["original"]), (prior["source"], prior["kind"]))
            checks = cases[f"cohesive{stage}"]["passed"]
            if row["kind"] == "passed":
                self.assertTrue(row["reopened"])
                self.assertEqual(row["passed"], len(checks))
            else:
                self.assertNotEqual(prior["kind"], "passed")
                self.assertEqual(row["kind"], "behavior")
                self.assertEqual(row["failed"], checks[row["passed"]])
        self.assertFalse(expected)

    def test_live_receipts(self):
        """Require a sealed source for every slot and preserve cumulative ancestry at budget stops."""
        directory = HERE / "pilot/results"
        data = read_json(directory / "results.json")
        self.assertEqual(data["manifest"], sha(HERE / "pilot/manifest.json"))
        self.assertEqual(data["qualification"], sha(HERE / "qualified.json"))
        for path, digest in data["scripts"].items():
            self.assertEqual(digest, sha(HERE / "pilot" / path))
        submissions = {}
        probes = {"replay": set(), "arrays": set()}
        for entry, row in zip(self.pilot["schedule"], data["runs"], strict=True):
            name = entry["name"]
            self.assertEqual(name, row["name"])
            source = directory / (name + ".cs")
            self.assertEqual(sha(source), row["source"])
            packet = self.pilot["packets"][entry["arm"] + str(entry["stage"])]
            previous = entry["previous"]
            initial = submissions[previous] if previous else packet["work/Search.cs"]
            self.assertEqual(row["initial"], initial)
            submissions[name] = row["source"]
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertIn(row["stop"], ("completed", "token-budget", "wall-budget"))
            if row["stop"] == "token-budget":
                self.assertGreaterEqual(row["charged"], self.pilot["tokens"])
            self.assertEqual("replay" in row, entry["stage"] >= 10)
            self.assertEqual("arrays" in row, row.get("replay", {}).get("kind") == "unsupported")
            schedule = self.qualified["cases"][entry["arm"].lower() + str(entry["stage"])]["passed"]
            for label in ("replay", "arrays"):
                if label in row:
                    probes[label].add(row[label]["probe"])
            for result in [row] + [row[label] for label in probes if label in row]:
                if result["kind"] == "passed":
                    self.assertEqual(result["passed"], len(schedule))
                    self.assertIsNone(result["failed"])
                    self.assertTrue(result["reopened"])
                elif result["kind"] == "behavior":
                    self.assertEqual(result["failed"], schedule[result["passed"]])
                else:
                    self.assertIn(result["kind"], ("build", "runtime", "unsupported", "readback"))
                    self.assertIsNone(result["failed"])
        self.assertEqual(len(submissions), 52)
        self.assertEqual({len(values) for values in probes.values()}, {1})

    def test_single_observer_and_sdk_replay(self):
        """Keep all sealed scores separate from SDK experiments and application repairs."""
        pilot = HERE / "pilot"
        replay = read_json(pilot / "recheck.json")
        archive = read_json(pilot / "results/results.json")
        self.assertEqual(replay["archive"], sha(pilot / "results/results.json"))
        self.assertEqual(replay["controls"], sha(pilot / "ObserverControls.cs.txt"))
        self.assertEqual(replay["runner"], sha(pilot / "recheck.py"))
        self.assertEqual(replay["matchedAnswers"], len(archive["runs"]))
        self.assertEqual(replay["matchedReferences"], len(self.pilot["packets"]))
        self.assertEqual({replay["probe"]}, {row["arrays"]["probe"] for row in archive["runs"] if "arrays" in row})
        originals = {row["name"]: row["source"] for row in archive["runs"]
                     if row["name"].endswith("-11") and "-Cohesive-" in row["name"]}
        records = {(r["name"], r["mode"]): r for r in replay["comparisons"]}
        expected = {(name, mode) for name in originals for mode in ("unchanged", "adapted")}
        expected.update({("reference", "reference"), ("claude-Cohesive-cumulative-11", "budget")})
        self.assertEqual(set(records), expected)
        self.assertEqual(len(records), len(replay["comparisons"]))
        case = self.qualified["cases"]["cohesive11"]
        self.assertEqual(records["reference", "reference"]["source"], case["source"])
        for name, source in originals.items():
            self.assertEqual(records[name, "unchanged"]["source"], source)
            self.assertEqual(records[name, "unchanged"]["kind"], "runtime")
            self.assertNotEqual(records[name, "adapted"]["source"], source)
        for row in records.values():
            if row["kind"] == "passed":
                self.assertEqual(row["passed"], len(case["passed"]))
                self.assertTrue(row["reopened"])
            else:
                self.assertIn(row["kind"], ("runtime", "behavior"))
        cumulative = "claude-Cohesive-cumulative-11"
        self.assertEqual(records[cumulative, "adapted"]["kind"], "runtime")
        self.assertEqual(records[cumulative, "budget"]["kind"], "passed")
        self.assertNotEqual(records[cumulative, "budget"]["source"], records[cumulative, "adapted"]["source"])
        for name in originals.keys() - {cumulative}:
            self.assertEqual(records[name, "adapted"]["kind"], "passed")
        self.assertEqual(records["reference", "reference"]["kind"], "passed")
        for arm, passes in (("Conventional", 19), ("Cohesive", 14)):
            outcomes = [row.get("arrays", row.get("replay", row))["kind"] for row in archive["runs"]
                        if row["name"].split("-")[1] == arm]
            self.assertEqual(len(outcomes), 26)
            self.assertNotIn("unsupported", outcomes)
            self.assertEqual(outcomes.count("passed"), passes)

    def test_stage_eleven_followup(self):
        """Require four fresh starts with original prompts, approved SDK changes and a fixed observer."""
        pilot = HERE / "pilot"
        path = pilot / "stage11"
        manifest = read_json(path / "manifest.json")
        archive = read_json(path / "results.json")
        prior = read_json(pilot / "results/results.json")
        replay = read_json(pilot / "recheck.json")
        self.assertEqual(archive["manifest"], sha(path / "manifest.json"))
        self.assertEqual(archive["prior"], sha(pilot / "results/results.json"))
        self.assertEqual(archive["qualification"], sha(HERE / "qualified.json"))
        self.assertEqual(archive["images"], prior["images"])
        self.assertEqual(manifest["probe"], replay["probe"])
        self.assertEqual(manifest["sdk"], "1c0e83541c9d3032f81105275d8c9f0c0938d148")
        for key in ("controllers", "execServer", "models", "tokens", "seconds", "image"):
            self.assertEqual(manifest[key], self.pilot[key])
        entries = [entry for entry in self.pilot["schedule"] if entry["stage"] == 11 and not entry["previous"]]
        self.assertEqual(len(entries), 4)
        self.assertEqual(manifest["schedule"], entries)
        for arm in ("Conventional", "Cohesive"):
            packet = arm + "11"
            for section, key, allowed in (
                ("packets", packet, {"work/SDK.md"}),
                ("feeds", arm, {"lib/" + name for name in replay["libraries"]} | {"lib/Cohesive.Adapters.Postgres.xml"}),
            ):
                old, new = self.pilot[section][key], manifest[section][key]
                self.assertEqual(old.keys(), new.keys())
                self.assertEqual({k for k in new if old[k] != new[k]}, allowed if arm == "Cohesive" else set())
        for name, digest in replay["libraries"].items():
            self.assertEqual(manifest["feeds"]["Cohesive"]["lib/" + name], digest)
        self.check_followup_rows(path, manifest, archive)

    def test_cumulative_followup(self):
        """Require four reviewed stage 9 starts followed by sixteen sealed handoffs."""
        pilot = HERE / "pilot"
        path = pilot / "cumulative"
        manifest = read_json(path / "manifest.json")
        archive = read_json(path / "results.json")
        independent = read_json(pilot / "stage11/manifest.json")
        for key in ("sdk", "controllers", "execServer", "models", "tokens", "seconds", "image", "probe", "feeds"):
            self.assertEqual(manifest[key], independent[key])
        self.assertEqual(archive["manifest"], sha(path / "manifest.json"))
        self.assertEqual(archive["prior"], sha(pilot / "results/results.json"))
        self.assertEqual(archive["qualification"], sha(HERE / "qualified.json"))
        self.assertEqual(archive["images"], read_json(pilot / "stage11/results.json")["images"])
        expected = []
        packets = {}
        for entry in self.pilot["schedule"]:
            if entry["stage"] < 10 or not entry["previous"]:
                continue
            expected.append(dict(entry, previous=None) if entry["stage"] == 10 else entry)
            packet = entry["arm"] + str(entry["stage"])
            packets[packet] = self.pilot["packets"][packet].copy()
            if entry["arm"] == "Cohesive":
                packets[packet]["work/SDK.md"] = independent["packets"]["Cohesive11"]["work/SDK.md"]
        self.assertEqual(len(expected), 20)
        self.assertEqual(manifest["schedule"], expected)
        self.assertEqual(manifest["packets"], packets)
        self.assertEqual(archive["replay"], sha(pilot / "cumulative_replay.py"))
        self.assertEqual(len({r["sensitivity"]["files"]["Probe.cs"] for r in archive["runs"]}), 1)
        for stage in range(10, 15):
            programs = {r["sensitivity"]["files"]["Program.cs"] for r in archive["runs"]
                        if r["name"].endswith(f"-{stage}")}
            self.assertEqual(len(programs), 1)
        self.check_followup_rows(path, manifest, archive)

    def check_followup_rows(self, path, manifest, archive):
        """Validate source ancestry, counters and first-failure order against the qualified checks."""
        submissions = {}
        for entry, row in zip(manifest["schedule"], archive["runs"], strict=True):
            name = entry["name"]
            packet = entry["arm"] + str(entry["stage"])
            previous = entry["previous"]
            initial = submissions[previous] if previous else manifest["packets"][packet]["work/Search.cs"]
            self.assertEqual(row["name"], name)
            self.assertEqual(row["initial"], initial)
            submissions[name] = sha(path / (name + ".cs"))
            self.assertEqual(row["source"], submissions[name])
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertIn(row["stop"], ("completed", "wall-budget", "token-budget"))
            schedule = self.qualified["cases"][packet.lower()]["passed"]
            if row["stop"] == "token-budget":
                self.assertGreaterEqual(row["charged"], manifest["tokens"])
            self.check_outcome(row, schedule)
            if "sensitivity" in row:
                self.check_outcome(row["sensitivity"], schedule)

    def check_outcome(self, row, schedule):
        """Require readback for passes and distinguish named failures from unsupported observations."""
        if row["kind"] == "passed":
            self.assertEqual(row["passed"], len(schedule))
            self.assertTrue(row["reopened"])
            self.assertIsNone(row["failed"])
        elif row["kind"] == "behavior":
            self.assertEqual(row["failed"], schedule[row["passed"]])
        else:
            self.assertIn(row["kind"], ("runtime", "unsupported", "readback", "build"))
            self.assertIsNone(row["failed"])
