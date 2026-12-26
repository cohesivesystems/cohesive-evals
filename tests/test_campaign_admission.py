"""Check that the preregistration and the delivered author environment agree before grading."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from cohesive_evals.campaign.admission import admit, effort, exposure, freeze, usage_report
from cohesive_evals.campaign.inputs import fingerprint, inventory
from cohesive_evals.evidence import sha


def example(root):
    """Create a tiny synthetic packet and independently record its opening and launch condition."""
    for name, text in {"TASK.md": "Extend the example", "App.cs": "class Example {}",
                       "AGENTS.md": "# Build\nRun check", "Guide.md": "## Intro\nExample",
                       "tools.json": "[]", "demo.cs": "// sample", "SKILL.md": "Testing"}.items():
        (root / name).write_text(text)
    layout = {
        "TASK.md": {"role": "prompt", "delivery": "opening"},
        "App.cs": {"role": "starter", "delivery": "workspace"},
        "AGENTS.md": {"role": "instructions", "delivery": "opening"},
        "Guide.md": {"role": "guide", "delivery": "read-only"},
        "tools.json": {"role": "tool-catalog", "delivery": "read-only"},
        "demo.cs": {"role": "example", "delivery": "workspace"},
        "SKILL.md": {"role": "skill", "delivery": "on-demand"},
    }
    preparation = dict(kind="model", author="synthetic-1", promptHashes=[fingerprint("prep")],
                       retries=0, checks=["compile"], tools=["shell"], tokens=50, budgetTokens=150,
                       elapsedMs=900, budgetMs=2000, costMicrosUSD=500)
    plan = dict(version=1, owner="test", hypothesis="illustration", representation="typed",
                track="loads", stage="partial-delivery", language="C#", arm="cohesive",
                series="fixed", familiarityControl="same task and tools on both stacks",
                lineage="chain-1", condition="full", layout=layout, preparation=preparation,
                model=dict(provider="offline", model="test", revision="v1", reasoning="high"),
                limits=dict(policy="fixed-opening", tokens=20000, seconds=2700),
                access=dict(tools=["shell"], semanticTools=["describe"], checks=["compile"],
                            mode="compile", maxBuilds=2, diagnostics="full"),
                pins={key: fingerprint(key) for key in
                      ("panel", "controller", "task", "verifier", "graph", "roles", "fixture",
                       "image", "sdk", "parent")})
    delivery = {key: deepcopy(plan[key]) for key in ("model", "access", "layout", "limits", "pins")}
    delivery["version"] = 1
    from cohesive_evals.evidence import sha
    delivery["opening"] = {name: sha(root / name) for name in ("TASK.md", "AGENTS.md")}
    delivery["deliveredFiles"] = {
        "workspace": {name: sha(root / name) for name in ("App.cs", "demo.cs")},
        "read-only": {name: sha(root / name) for name in ("Guide.md", "tools.json")},
        "on-demand": {"SKILL.md": sha(root / "SKILL.md")},
    }
    return plan, delivery


def usage(inputs, cached, output):
    """Use the native counter vocabulary and preserve actual cache use."""
    return dict(inputTokens=inputs, cachedInputTokens=cached, outputTokens=output,
                totalTokens=inputs + output)


def receipt():
    """Simulate a failed compile followed by a clean build and two provider notifications."""
    first = usage(510, 100, 100)
    last = usage(750, 240, 120)
    return dict(version=1, usage=[dict(total=first, last=first), dict(total=usage(1260, 340, 220), last=last)],
                elapsedMs=3000, costMicrosUSD=30, toolCalls=4, stop="completed",
                builds=[dict(mode="compile", success=ok, diagnostics="full", atMs=i * 1000,
                             visibleSha256=fingerprint(ok)) for i, ok in enumerate([False, True], 1)])


class AdmissionTests(unittest.TestCase):
    """Require the complete evidence, including intentionally absent feedback."""

    def setUp(self):
        """Keep every drift control on a clean temporary packet."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan, self.delivery = example(self.root)
        self.manifest = freeze(deepcopy(self.plan), self.root)
        self.pin = fingerprint(self.manifest)

    def test_exact_preflight(self):
        """Capture file size, structural description and delivery alongside the immutable digest."""
        self.assertEqual(self.pin, admit(self.manifest, self.pin, self.root, self.delivery))
        guide = self.manifest["artifacts"]["Guide.md"]
        self.assertEqual((guide["lines"], guide["sections"], guide["bytes"]), (2, [1], 16))
        self.assertEqual(guide["delivery"], "read-only")

    def test_every_component_is_part_of_the_freeze(self):
        """A new guide or unregistered file cannot be relabeled as a repeat."""
        for name in self.plan["layout"]:
            path = self.root / name
            content = path.read_bytes()
            path.write_bytes(content + b"!")
            with self.assertRaisesRegex(ValueError, "file drift"):
                admit(self.manifest, self.pin, self.root, self.delivery)
            path.write_bytes(content)
        (self.root / "future.md").write_text("future")
        with self.assertRaisesRegex(ValueError, "unexpected"):
            admit(self.manifest, self.pin, self.root, self.delivery)

    def test_malformed_or_incomplete_provenance_fails_closed(self):
        """No automatic first encounter, author or preparation cost default."""
        for key in self.plan["preparation"]:
            changed = deepcopy(self.plan)
            del changed["preparation"][key]
            with self.assertRaises((KeyError, ValueError)):
                freeze(changed, self.root)
        for path, value in (("budgetTokens", False), ("costMicrosUSD", -1),
                            ("promptHashes", []), ("author", " ")):
            changed = deepcopy(self.plan)
            changed["preparation"][path] = value
            with self.assertRaises(ValueError):
                freeze(changed, self.root)
        for key in ("revision", "provider", "model", "reasoning"):
            changed = deepcopy(self.plan)
            changed["model"][key] = "latest"
            with self.assertRaisesRegex(ValueError, "Unpinned"):
                freeze(changed, self.root)

    def test_unchanged_files_do_not_prove_delivery(self):
        """Reject missing injected context, changed retry policy, tool inventory or host identity."""
        for key, change in [
            ("opening", {"AGENTS.md": fingerprint("not received")}),
            ("layout", {"Guide.md": dict(role="guide", delivery="opening")}),
            ("access", {"semanticTools": []}), ("access", {"maxBuilds": 20}),
            ("model", {"revision": "v2"}), ("limits", {"seconds": 1000}),
            ("pins", {"image": fingerprint("different")}),
        ]:
            observed = deepcopy(self.delivery)
            observed[key].update(change)
            with self.assertRaises(ValueError):
                admit(self.manifest, self.pin, self.root, observed)
        rewritten = deepcopy(self.manifest)
        rewritten["plan"]["access"]["maxBuilds"] = 200
        with self.assertRaisesRegex(ValueError, "Changed registration"):
            admit(rewritten, self.pin, self.root, self.delivery)

    def test_exposure_order_and_generations(self):
        """Prior exposure follows dispatch order, separate from qualification and trial outcome."""
        trials = [(str(i), deepcopy(self.manifest)) for i in range(5)]
        trials[0][1]["plan"]["series"] = "calibration"
        trials[2][1]["plan"]["arm"] = "conventional"
        trials[4][1]["plan"]["model"]["revision"] = "v2"
        labels = list(exposure(trials, complete=True))
        self.assertEqual([r["firstScored"] for r in labels], [None, True, False, False, True])
        self.assertEqual(labels[2]["prior"], ["1"])
        self.assertTrue(labels[2]["firstScoredInArm"])
        self.assertTrue(labels[1]["firstScoredInArm"])
        self.assertFalse(labels[1]["firstExposureInArm"])
        self.assertTrue(labels[2]["firstExposureInArm"])
        self.assertEqual(labels[3]["priorScoredInArm"], ["1"])
        self.assertEqual(labels[3]["priorCalibrationsInArm"], ["0"])
        self.assertTrue(all(r["firstScored"] is None for r in exposure(trials, complete=False)))
        with self.assertRaisesRegex(ValueError, "Repeated"):
            list(exposure(trials * 2, complete=True))

    def test_shared_file_is_not_independent_delivery(self):
        """A second name for a staged inode could change previously checked inputs."""
        (self.root / "ref").hardlink_to(self.root / "Guide.md")
        with self.assertRaisesRegex(ValueError, "link"):
            admit(self.manifest, self.pin, self.root, self.delivery)

    def test_public_links_are_specific_to_the_trusted_source(self):
        """Only a named file with its exact public destination may be followed in a gold tree."""
        folder = self.root / "trusted"
        folder.mkdir()
        source = self.root.resolve() / "Guide.md"
        link = folder / "public.md"
        link.symlink_to(source)
        links = {link.name: source}
        self.assertEqual(inventory(folder, allowed_links=links), {link.name: sha(source)})
        with self.assertRaisesRegex(ValueError, "link"):
            inventory(folder)
        link.unlink()
        link.symlink_to(self.root.resolve() / "TASK.md")
        with self.assertRaisesRegex(ValueError, "link"):
            inventory(folder, allowed_links=links)
        link.unlink()
        link.symlink_to(self.root.resolve())
        with self.assertRaisesRegex(ValueError, "link"):
            inventory(folder, allowed_links={link.name: self.root.resolve()})

    def test_runtime_inventories(self):
        """Drift at a mount or skill boundary invalidates unchanged staging and opening bytes."""
        for mode, files in self.delivery["deliveredFiles"].items():
            for name in files:
                for replacement in (None, fingerprint("other")):
                    changed = deepcopy(self.delivery)
                    surface = changed["deliveredFiles"][mode]
                    if replacement is None:
                        del surface[name]
                    else:
                        surface[name] = replacement
                    with self.subTest(mode=mode, name=name), self.assertRaisesRegex(ValueError, "runtime"):
                        admit(self.manifest, self.pin, self.root, changed)
        with self.assertRaisesRegex(ValueError, "runtime"):
            admit(self.manifest, self.pin, self.root, dict(self.delivery, deliveredFiles={}))
        self.plan["layout"]["TASK.md"]["delivery"] = "workspace"
        with self.assertRaisesRegex(ValueError, "prompt"):
            freeze(self.plan, self.root)

    def test_changed_inherited_exposure(self):
        """A single inherited role cannot hide a mode swap by retaining both modes."""
        self.plan["layout"]["demo.cs"] = {"role": "starter", "delivery": "read-only"}
        with self.assertRaisesRegex(ValueError, "Mixed delivery"):
            freeze(self.plan, self.root)

    def test_contacts_cannot_reset_an_identity(self):
        """Reject padded labels, unknown series and incomplete preparation before classifying."""
        for field in ("provider", "revision", "reasoning", "model"):
            record = deepcopy(self.manifest)
            record["plan"]["model"][field] += " "
            with self.assertRaisesRegex(ValueError, "Whitespace"):
                list(exposure([("a", record)], complete=True))
        self.manifest["plan"]["series"] = "calibraton"
        with self.assertRaisesRegex(ValueError, "series"):
            list(exposure([("a", self.manifest)], complete=True))

    def test_counter_initialization_is_not_a_request(self):
        """Match charges with and without empty initialization while retaining consecutive checks."""
        zero = dict(total=usage(0, 0, 0), last=usage(0, 0, 0))
        events = receipt()["usage"]
        for policy in ("positive-growth-plus-output", "uncached-plus-output", "fixed-opening"):
            limits = dict(self.plan["limits"], policy=policy)
            self.assertEqual(usage_report(limits, events),
                             usage_report(limits, [zero, zero, events[0], *events]))
            with self.assertRaisesRegex(ValueError, "No usage"):
                usage_report(limits, [zero])
            with self.assertRaisesRegex(ValueError, "consecutive"):
                usage_report(limits, [zero, events[1]])
        first = usage(19800, 0, 100)
        sample = dict(receipt(), usage=[zero, dict(total=first, last=first)])
        self.assertEqual(effort(self.plan, sample)["charged"], 458)
        with self.assertRaisesRegex(ValueError, "No usage"):
            effort(self.plan, dict(receipt(), usage=[zero]))

    def test_receipts_carry_their_own_version(self):
        """In-process checks enforce the same document versions as the command line."""
        for value in (None, 2, True):
            with self.assertRaisesRegex(ValueError, "version"):
                admit(self.manifest, self.pin, self.root, dict(self.delivery, version=value))
            with self.assertRaisesRegex(ValueError, "version"):
                effort(self.plan, dict(receipt(), version=value))

    def test_actual_usage_and_normalized_effort(self):
        """Opening normalization is applied once, with provider totals unchanged."""
        result = effort(self.plan, receipt())
        self.assertEqual(result["charged"], 358 + 220 + 510)
        self.assertEqual(result["usage"], usage(1260, 340, 220))
        self.assertEqual(result["firstPassingBuildMs"], 2000)
        self.assertTrue(result["buildSucceeded"])
        for policy, expected in (("positive-growth-plus-output", 360), ("uncached-plus-output", 1140)):
            self.plan["limits"]["policy"] = policy
            self.assertEqual(effort(self.plan, receipt())["charged"], expected)

    def test_budget_censoring_and_build_receipts(self):
        """A missing build differs from failure, and a late or extra attempt invalidates the record."""
        limited = deepcopy(self.plan)
        limited["limits"] = dict(policy="uncached-plus-output", seconds=10, tokens=900)
        attempt = receipt()
        attempt["builds"] = []
        with self.assertRaisesRegex(ValueError, "budget"):
            effort(limited, attempt)
        capped = effort(limited, dict(attempt, stop="token-budget"))
        self.assertEqual(capped["overrun"], 240)
        self.assertIsNone(capped["buildSucceeded"])
        for key, value in (("mode", "exercise"), ("atMs", 3100), ("diagnostics", "none")):
            altered = receipt()
            altered["builds"][-1][key] = value
            with self.assertRaises(ValueError):
                effort(self.plan, altered)
        too_many = receipt()
        too_many["builds"] *= 2
        with self.assertRaisesRegex(ValueError, "Exceeded"):
            effort(self.plan, too_many)
