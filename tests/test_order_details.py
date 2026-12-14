"""Exercise the Order Details recipes and statistics without a live database."""

import shutil
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
from cohesive_evals.order_details.build import Builder, matched_hosts
from cohesive_evals.order_details.experiments import (
    COLLATIONS,
    REGISTRY,
    Build,
)
from cohesive_evals.order_details.fixture import expanded_counts, guard_limits
from cohesive_evals.order_details.prepared import collect, comparison
from cohesive_evals.order_details.sampling import schedule
from cohesive_evals.paired import batch_medians, compare
from cohesive_evals.runtime import run

PROBE = (
    Path(__file__).resolve().parents[1]
    / "cross-layer/order-fulfillment/probes/order-details-http"
)


class OrderDetailsTests(unittest.TestCase):
    """Verify the independent fixture, patch composition and evidence contract."""

    def test_paired_statistics(self):
        """Distinguish a median of within-round ratios from a ratio of medians."""
        self.assertEqual(
            compare([2, 6, 3], [1, 3, 9]), {"pairedRatio": 2, "faster": 1, "pairs": 3}
        )
        with self.assertRaises(ValueError):
            compare([1], [1, 2])
        samples = [{"label": "reader", "key": "wide", "ns": [1000, 3000]}]
        self.assertEqual(
            batch_medians(samples, "reader", "wide", batches=1, count=2), [2]
        )
        with self.assertRaises(ValueError):
            batch_medians(samples, "reader", "wide", batches=2, count=2)

    def test_fixture_sizes(self):
        """Scale both owner counts and guard budgets with a different small fixture."""
        counts = {"small": 2, "empty": 0, "other": 4}
        self.assertEqual(
            expanded_counts(counts, background=3), {"parents": 5, "reservations": 12}
        )
        self.assertEqual(
            guard_limits(counts),
            {
                "transaction": {"rows": 2, "bytes": 86},
                "rejectedLimits": {"rows": 1, "bytes": 85},
            },
        )

    def test_published_pair(self):
        """Require the preceding SDK commit and semantic labels for a new comparison."""
        spec = REGISTRY["partition"].study
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            sdk = {
                "experiment": "partition",
                "labels": COLLATIONS,
                "revision": spec.revision,
                "baseline": spec.baseline,
                "changes": {},
            }
            dump(out / "sdk.json", sdk)
            self.assertEqual(comparison(out).labels, COLLATIONS)
            for field, value in (
                ("revision", spec.baseline),
                ("baseline", spec.revision),
                ("labels", list(reversed(COLLATIONS))),
                ("changes", {"extra": "edit"}),
            ):
                dump(out / "sdk.json", {**sdk, field: value})
                with self.assertRaises(ValueError):
                    comparison(out)

    def test_reader_override_preserves_patch_order_and_siblings(self):
        """Each child keeps shared patches and replaces only the final reader."""
        parent = Build(files=("base",), patches=("sdk.patch",), reader="original.patch")
        child = parent.extend(
            files=("extra",), shared=("{label}.patch",), reader="child.patch"
        )
        self.assertEqual(
            child.service_patches("c_collation"),
            ["sdk.patch", "direct.patch", "child.patch"],
        )
        self.assertEqual(child.service_patches("conventional"), ["conventional.patch"])
        self.assertEqual(
            parent.service_patches("direct"), ["sdk.patch", "original.patch"]
        )
        self.assertEqual(child.files, ("base", "extra"))

    def test_collection_obeys_study_when_labels_are_unchanged(self):
        """Change the study independently of the build and inspect all three dispatched trials."""
        source = PROBE / "partition/pinned"
        original = REGISTRY["archive-pinned"]
        modified = replace(
            original,
            study=replace(original.study, plans=False, rounds=2, keys=("small",)),
        )
        with (
            tempfile.TemporaryDirectory() as temp,
            patch("cohesive_evals.order_details.prepared.measure") as measure,
        ):
            with self.assertRaisesRegex(ValueError, "native"):
                collect(source, Path(temp) / "refused", "pglite")
            measure.assert_not_called()
            with patch.dict(REGISTRY, {"archive-pinned": modified}):
                collect(source, Path(temp) / "trials", "pglite")
            self.assertEqual(measure.call_count, 3)
            for invocation in measure.call_args_list:
                self.assertFalse(invocation.kwargs["inspect_plans"])
                self.assertEqual(invocation.kwargs["keys"], ("small",))
                self.assertEqual(invocation.kwargs["rounds"], 2)
                self.assertEqual(invocation.args[5], COLLATIONS)

    def test_keyed_schedule_rotates_every_reader(self):
        """The five-reader crossover gives each host every position twice per case."""
        study = REGISTRY["keyed"].study
        for key in study.keys:
            labels = [
                reader
                for reader, case in schedule(study.labels, study.keys, study.rounds)
                if case == key
            ]
            self.assertEqual(len(labels), 50)
            for position in range(5):
                self.assertCountEqual(labels[position::5], list(study.labels) * 2)

    def test_profile_variants(self):
        """Clone each variant from the named reader and leave unrelated controls out."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            conditions = root / "conditions"
            hosts = {"old": 1, "reader": 2, "conventional": 3}
            for label in hosts:
                (conditions / label).mkdir(parents=True)
                (conditions / label / "binary").write_text(label)
            selected = matched_hosts(
                root, hosts, reader="reader", variants=("slow", "fast")
            )
            self.assertEqual(
                {"reader": 2, "conventional": 3, "slow": 2, "fast": 2}, selected
            )
            (conditions / "slow/binary").write_text("changed")
            self.assertEqual("reader", (conditions / "fast/binary").read_text())
            self.assertEqual("reader", (conditions / "reader/binary").read_text())
            with self.assertRaisesRegex(ValueError, "Duplicate profile host"):
                matched_hosts(root, hosts, reader="reader", variants=("conventional",))

    def test_service_recipes(self):
        """Apply every registered service and rendered guard to fresh frozen sources."""
        builder = Builder(PROBE, PROBE.parents[1] / "conditions")
        for name, spec in REGISTRY.items():
            build = spec.build
            if build is None:
                continue
            for path in build.files:
                self.assertTrue((PROBE / path).exists(), path)
            candidate = spec.study.labels[-1]
            for label in ("conventional", candidate, *dict(build.controls)):
                with (
                    self.subTest(experiment=name, service=label),
                    tempfile.TemporaryDirectory() as temp,
                ):
                    work = Path(temp)
                    kind = "conventional" if label == "conventional" else "cohesive"
                    shutil.copytree(
                        PROBE.parents[1] / "conditions" / kind / "src", work / "src"
                    )
                    for patch in build.service_patches(label):
                        run("git", "apply", PROBE / patch, cwd=work)
                    if label == candidate and build.guard:
                        shutil.copy2(PROBE / "generated/guard.patch", work)
                        builder.render_guard(work, name)
                        guard = (work / "ReadGuard.cs").read_text()
                        self.assertNotIn("$", guard)
                        self.assertIn("persistence." + build.guard.query + "(", guard)
                        self.assertEqual(
                            "#define CHECK_CHUNKS" in guard,
                            bool(build.guard.chunks),
                        )
                        self.assertEqual(
                            "#define JSON_READER" in guard,
                            bool(build.guard.reader),
                        )
                        run("git", "apply", "guard.patch", cwd=work)
