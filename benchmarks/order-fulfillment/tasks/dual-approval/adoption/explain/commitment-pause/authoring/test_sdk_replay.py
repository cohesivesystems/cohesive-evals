"""Check failure classification and separation of the post-session warehouse replays."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from cohesive_evals.evidence import dump, read_json, sha
from replay_sdk import DATA, FOLDER, FROZEN_RESULTS, TARGETED, summarize


class GradingTests(TestCase):
    """Missing observations must never be silently converted to a pass."""

    def test_blocked_after_setup_only(self):
        """Failed registration blocks later checks and precludes stale grades."""
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            names = ["control.authority", "pause.reserve"]
            dump(output / "control.authority.json", dict(kind="setup"))
            self.assertEqual(summarize(output, names)["pause.reserve"],
                             dict(kind="blocked", prerequisite="control.authority"))
            dump(output / "pause.reserve.json", dict(kind="passed"))
            with self.assertRaises(ValueError):
                summarize(output, names)

    def test_missing_after_behavioral_failure(self):
        """A failed assertion still requires evidence for the next scheduled scenario."""
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            failure = dict(kind="behavioral", assertion="sample", expected=409, observed=422)
            dump(output / "pause.approve.json", failure)
            with self.assertRaises(FileNotFoundError):
                summarize(output, TARGETED["2-cli"])

    def test_frozen_results(self):
        """The original build failures and two failed approvals must remain on record."""
        self.assertEqual(sha(FOLDER / "results.json"), FROZEN_RESULTS)
        grades = {r["slot"]: r["checks"] for r in read_json(FOLDER / "results.json")}
        for slot in ("1-cli", "2-source"):
            self.assertEqual(grades[slot]["control.authority"]["kind"], "build")
        for name in TARGETED["2-cli"]:
            self.assertEqual(grades["2-cli"][name]["kind"], "behavioral")

    def test_policy_is_the_only_authoring_delta(self):
        """Check the actual edited lines in the opt-in patch independently of the SDK."""
        patch = (DATA / "explicit.patch").read_text().splitlines()
        old = [line[1:].strip() for line in patch if line.startswith("-") and not line.startswith("---")]
        new = [line[1:].strip() for line in patch if line.startswith("+") and not line.startswith("+++")]
        self.assertEqual(len(old), 1)
        self.assertEqual(new, [old[0].removesuffix(");") + ",", "onRejection: TransitionRejection.ReturnOutcome);"])

    def test_retry_preserves_first_result_and_rejects_behavior_changes(self):
        """Only a fixture connection failure admits a replacement from a second directory."""
        with TemporaryDirectory() as tmp:
            output = Path(tmp)
            retried = output / "retried"
            retried.mkdir()
            path = output / "inherited.json"
            setup = dict(kind="setup", detail="ConnectionError")
            dump(path, setup)
            dump(retried / path.name, dict(kind="passed"))
            self.assertEqual(summarize(output, ["inherited"], retried)["inherited"]["kind"], "passed")
            self.assertEqual(read_json(path), setup)
            dump(path, dict(kind="behavioral", assertion="sample", expected=409, observed=422))
            with self.assertRaises(ValueError):
                summarize(output, ["inherited"], retried)

    def test_published_scopes(self):
        """Guard against conflating diagnostic single checks with full qualification."""
        evidence = read_json(DATA / "results.json")
        self.assertEqual(evidence["frozenResults"], FROZEN_RESULTS)
        self.assertEqual(evidence["sdk"], read_json(DATA / "sdk.json")["revision"])
        self.assertEqual(evidence["patches"], {p.name: sha(p) for p in DATA.glob("*.patch")})
        copies = evidence["copies"]
        for name, expected in TARGETED.items():
            self.assertEqual(set(copies[name]["checks"]), set(expected))
        for name in ("1-cli-ready", "2-source-ready", "2-cli-explicit"):
            self.assertEqual(set(copies[name]["checks"]), set(evidence["reference"]))
        self.assertEqual(set(copies["2-source-ready"]["initialSetup"]), {"reservation", "inherited"})
        self.assertTrue(all(row["kind"] == "passed" for row in copies["2-cli-explicit"]["checks"].values()))

    def test_partition_replays(self):
        """Pin each edited copy to its own submitted tree, explicit deltas and the entire panel."""
        folder = FOLDER / "partitions"
        evidence = read_json(folder / "results.json")
        self.assertEqual(evidence["sdk"], read_json(folder / "sdk.json")["revision"])
        self.assertEqual(evidence["frozenResults"], FROZEN_RESULTS)
        originals = {r["slot"]: r for r in read_json(FOLDER / "results.json")}
        self.assertEqual(set(evidence["copies"]), {"1-cli", "2-source"})
        for slot, copy in evidence["copies"].items():
            self.assertEqual(copy["original"], originals[slot]["tree"])
            changes = {slot + ".patch": sha(folder / (slot + ".patch"))}
            if slot == "1-cli":
                changes["split.patch"] = sha(DATA / "split.patch")
            self.assertEqual(copy["changes"], changes)
            self.assertEqual(set(copy["checks"]), set(originals[slot]["checks"]))
            self.assertEqual(len(copy["checks"]), 27)
            self.assertTrue(all(r["kind"] == "passed" for r in copy["checks"].values()))
