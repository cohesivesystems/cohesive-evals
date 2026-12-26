"""Check reviewed L alternatives and setup diagnostics without building an SDK or starting a host."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import qualify as hl
import review_storage as storage


class ReviewStorageTests(unittest.TestCase):
    """Exercise physical mapping admission, positive controls and separately recorded seed outcomes."""

    def setUp(self):
        """Keep every staged tree and diagnostic in a fresh temporary directory."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.fresh = hl.harness.CASE / "conditions"

    def test_physical_projections(self):
        """Both representations preserve the same marked namespace and independent business facts."""
        for condition, prefix in (("conventional", ""), ("cohesive", "cohesive_")):
            for table, key, flag, kind in (
                (prefix + "reviews", "order_id", "marked", "bool"),
                (prefix + "review_flags", "subject_key", "flag_value",
                 "int2" if not prefix else "bool"),
            ):
                with self.subTest(table=table):
                    columns = [(table, key, "text"), (table, flag, kind), ("foreign_table", key, "text")]
                    layout = storage.resolve(condition, columns)
                    with patch.object(hl, "read_facts") as read:
                        hl.observe(None, condition, True, layout)
                    sql = read.call_args.args[-1]
                    predicate = "flag_value = 1" if kind == "int2" else flag
                    self.assertIn(f"FROM public.{table} WHERE {key} LIKE 'hl-%' AND {predicate})", sql)
                    self.assertIn(f"json_agg({key} ORDER BY {key})", sql)
                    self.assertIn("BEGIN READ ONLY", sql)
                    self.assertIn(f"FROM {prefix}reservations", sql)
                    self.assertIn("max_per_order", sql)
                    self.assertNotIn("foreign_table", sql)

    def test_unknown_incompatible_and_ambiguous(self):
        """An unreviewed mapping must never be inferred from its values, names or column order."""
        key = ("reviews", "order_id", "text")
        flag = ("reviews", "marked", "bool")
        for columns in ([], [key], [flag], [key, ("reviews", "marked", "int2")],
                        [("reviews", "order_id", "int8"), flag],
                        [("other", "order_id", "text"), ("other", "marked", "bool")],
                        [key, flag, ("review_flags", "subject_key", "text"),
                         ("review_flags", "flag_value", "int2")]):
            with self.subTest(columns=columns), self.assertRaises(storage.UnsupportedLayout):
                storage.resolve("conventional", columns)
        with self.assertRaises(storage.UnsupportedLayout):
            storage.resolve("cohesive", [key, flag])

    def test_four_alternatives_receive_full_qualification(self):
        """Replay exact anchors on both parents and check the same full-suite path is requested."""
        aged = hl.BUILD.materialize(self.root / "G3")
        for profile, parent in (("G0L", self.fresh), ("G3L", aged)):
            for condition in hl.harness.CONDITIONS:
                table = "review_flags" if condition == "conventional" else "cohesive_review_flags"
                directory = self.root / profile / condition
                with self.subTest(profile=profile, condition=condition), contextlib.redirect_stdout(io.StringIO()), \
                        patch.object(hl.BUILD.build_tools, "build_candidate"), \
                        patch.object(hl.BUILD.build_tools, "verify_build", return_value="test"), \
                        patch.object(hl, "drop_database"), \
                        patch.object(hl, "exercise", return_value=dict(reviewTable=table)) as run:
                    result = hl.candidate(None, parent, profile, condition, hl.HERE / "reference",
                                          directory, alternate=True)
                    self.assertTrue(result["passed"], result)
                    self.assertTrue(run.call_args.args[-1])
                    app = directory / "application" / hl.APP
                    edits = json.loads((directory / "alternate-review.json").read_text())
                    for edit in edits:
                        source = (app / edit["file"]).read_text()
                        self.assertIn(edit["after"], source)
                        self.assertNotIn(edit["before"], source)
                    self.assertTrue(any(table in edit["after"] for edit in edits))

    def test_unsupported_is_not_a_behavioral_failure(self):
        """Missing physical support cannot earn mutant credit or fail an L obligation."""
        fault = next(hl.mutations("G0L", "conventional"))
        with contextlib.redirect_stdout(io.StringIO()), patch.object(hl, "drop_database"), \
                patch.object(hl.BUILD.build_tools, "build_candidate"), \
                patch.object(hl.BUILD.build_tools, "verify_build", return_value="test"), \
                patch.object(hl, "exercise", side_effect=storage.UnsupportedLayout("unknown")):
            record = hl.candidate(None, self.fresh, "G0L", "conventional", hl.HERE / "reference",
                                  self.root / "unsupported", fault)
        self.assertFalse(record["passed"])
        self.assertEqual(record["kind"], "unsupported")
        self.assertEqual(set(record["obligations"].values()), {"not-evaluated"})

    def test_seed_cases(self):
        """Use isolated review changes while preserving all other valid resources for both ages."""
        for aged in (False, True):
            cases = {name: data for name, data, _ in hl.review_seed_cases(aged)}
            self.assertNotIn("reviews", cases["omitted"])
            for data in cases.values():
                self.assertEqual({k: v for k, v in data.items() if k != "reviews"}, cases["omitted"])
            self.assertIsNone(cases["null"]["reviews"])
            duplicate = cases["duplicate"]["reviews"]
            self.assertEqual(duplicate[0]["id"], duplicate[1]["id"])
            self.assertNotIn(cases["orphan"]["reviews"][0]["id"], {o["id"] for o in cases["valid"]["orders"]})
            self.assertNotIn("marked", cases["missing-marked"]["reviews"][0])
            self.assertEqual(cases["unknown-field"]["reviews"], [dict(cases["valid"]["reviews"][0], undeclared=True)])

    def test_seed_results_are_separate(self):
        """Simulate a permissive loader, keeping the unexpected acceptance out of L scores."""
        def load(folder, executable, env, path, log):
            """Accept unknown fields and reject other malformed seeds at validation."""
            if path.stem in ("omitted", "valid", "unknown-field"):
                return Mock(returncode=0)
            log.write("Unhandled exception. System.ArgumentException: Invalid seed data.")
            return Mock(returncode=-6)

        with contextlib.redirect_stdout(io.StringIO()), patch.object(hl, "capture") as docker, \
                patch.object(hl.BUILD.build_tools, "build_candidate"), \
                patch.object(hl.BUILD.build_tools, "verify_build", return_value="test"), \
                patch.object(hl, "run_seed", side_effect=load), patch.object(hl, "exercise") as run:
            record = hl.candidate(Mock(container="test", port=1234), self.fresh, "G0L", "conventional",
                                  hl.HERE / "reference", self.root / "seeds", seeds_only=True)
        self.assertEqual([call.args[3] for call in docker.call_args_list], ["createdb", "dropdb"] * 7)
        run.assert_not_called()
        self.assertEqual(record["kind"], "seed-diagnostic")
        self.assertFalse(record["passed"])
        self.assertEqual(record["detail"], "unknown-field")
        self.assertEqual(set(record["obligations"].values()), {"not-evaluated"})

    def test_crash_is_not_seed_rejection(self):
        """Require a recognizable loader rejection, including path evidence for JSON errors."""
        error = "Unhandled exception. System.Text.Json.JsonException: missing required properties"
        self.assertEqual(hl.seed_outcome(-6, error + " Path: $.reviews[0]"), "rejected")
        typed = ("Unhandled exception. System.Text.Json.JsonException: JSON deserialization for type "
                 "'Fulfillment.Application.Review' was missing required properties including: 'marked'.")
        self.assertEqual(hl.seed_outcome(-6, typed), "rejected")
        self.assertEqual(hl.seed_outcome(-6, typed.replace(".Review'", ".Order'")), "unqualified")
        for log in ("", "connection refused", error + " Path: $.orders[0]"):
            self.assertEqual(hl.seed_outcome(-6, log), "unqualified")

    def test_matrix_enumeration(self):
        """Add exactly four L positives to the fault suite and keep seed diagnosis opt-in."""
        for mode in ("--faults", "--review-seeds-only"):
            output = self.root.resolve() / mode
            output.mkdir()
            db = Mock(image_id="test")
            argv = ["qualify.py", mode, "--output", str(output)]
            with patch.object(hl.sys, "argv", argv), patch.object(hl, "materialize_parent") as materialize, \
                    patch.object(hl, "verification_run", return_value=contextlib.nullcontext(db)), \
                    patch.object(hl, "candidate", return_value=dict(passed=True)) as score:
                hl.main()
            self.assertEqual([call.args[1] for call in materialize.call_args_list], ["G0", "G3"])
            for call in score.call_args_list:
                parent, profile, condition = call.args[1:4]
                self.assertEqual(parent, output / "parents" / profile[:2])
                self.assertEqual(call.args[5].parent, output / profile / condition)
            option = "alternate" if mode == "--faults" else "seeds_only"
            cases = [call for call in score.call_args_list if call.kwargs.get(option)]
            self.assertCountEqual([call.args[2:4] for call in cases],
                                  [(p, c) for p in ("G0L", "G3L") for c in ("conventional", "cohesive")])
            if mode == "--faults":
                self.assertEqual(sum(bool(call.kwargs.get("early")) for call in score.call_args_list), 4)
                self.assertFalse(any(call.kwargs.get("seeds_only") for call in score.call_args_list))
            else:
                self.assertEqual(score.call_count, 4)

    def test_alternate_must_use_the_new_table(self):
        """A passing run with the original layout provides no alternative evidence."""
        with contextlib.redirect_stdout(io.StringIO()), patch.object(hl, "drop_database"), \
                patch.object(hl.BUILD.build_tools, "build_candidate"), \
                patch.object(hl.BUILD.build_tools, "verify_build", return_value="test"), \
                patch.object(hl, "exercise", return_value=dict(reviewTable="reviews")):
            record = hl.candidate(None, self.fresh, "G0L", "conventional", hl.HERE / "reference",
                                  self.root / "wrong-layout", alternate=True)
        self.assertEqual(record["kind"], "unqualified")
        self.assertFalse(record["passed"])
        self.assertEqual(set(record["obligations"].values()), {"not-evaluated"})

    def test_seed_timeout_drops_the_store(self):
        """An interrupted setup stops the series and never counts as rejection."""
        with patch.object(hl, "capture") as docker, patch.object(hl, "run_seed", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                hl.qualify_review_seeds(Mock(container="test", port=1234), self.root, "G3L", "cohesive", self.root)
        self.assertEqual([call.args[3] for call in docker.call_args_list], ["createdb", "dropdb"])
