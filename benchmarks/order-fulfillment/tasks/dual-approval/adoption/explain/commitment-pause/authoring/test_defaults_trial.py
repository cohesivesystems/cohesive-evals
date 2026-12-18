"""Check the partition-default assignment and evidence without dispatching authors."""
from unittest import TestCase, skipUnless

from cohesive_evals.evidence import read_json, sha
from defaults_trial import DATA, PRIOR, SDK, trial


class PartitionDefaultsTrialTests(TestCase):
    """Keep task identity, validation and evidence separate from SDK adoption."""

    def test_assignment(self):
        """Only upgrade the SDK, generated artifacts and the reviewed discovery material."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        for field in ("model", "seconds", "budget", "order", "prompt", "postgres", "image", "binary",
                      "controller", "checkpoint"):
            self.assertEqual(old[field], new[field], field)
        self.assertEqual(new["prompt"], trial.site.ticket())
        self.assertEqual(old["starter"], new["previousStarter"])
        self.assertEqual(SDK["previous"], old["sdk"]["revision"][:8])
        self.assertEqual(SDK, new["sdk"])
        for path, digest in new["hashes"].items():
            self.assertEqual(sha(DATA.parent / path), digest, path)
        patch = (DATA / "starter.patch").read_text().splitlines()
        self.assertEqual([s[6:] for s in patch if s.startswith("+++ b/")],
                         ["COHESIVE-EXAMPLE.md", "src/Fulfillment.Application/Program.cs"])
        host = patch[patch.index("+++ b/src/Fulfillment.Application/Program.cs") + 1:]
        for line in host:
            if line.startswith(("+", "-")):
                self.assertTrue(line.startswith("+    //"), line)

    def test_gates(self):
        """Check both warehouse gates, including all earlier independent controls."""
        old = read_json(PRIOR / "pins.json")
        new = read_json(DATA / "pins.json")
        for group in ("reference", "controls"):
            self.assertEqual(new["qualification"][group].keys(), old["qualification"][group].keys())
        for record in new["qualification"]["reference"].values():
            self.assertEqual(record["kind"], "passed")
        self.assertEqual(new["secondWarehouse"]["reference"]["kind"], "passed")
        self.assertEqual(new["secondWarehouse"]["guardOnly"]["assertion"], "other.pause")
        self.assertEqual(read_json(DATA / "smoke.json"), read_json(PRIOR / "smoke.json"))

    def test_preflight(self):
        """The old check missed a wrong key. The updated one must reject either declaration."""
        reports = read_json(DATA / "preflight.json")
        clean = read_json(DATA / "smoke.json")["clean"]
        self.assertEqual(reports["previous-explicit-wrong"]["checks"], clean)
        for name in ("explicit-wrong", "mapped-wrong", "mapped"):
            first, *others = reports[name]["checks"]
            self.assertEqual(others, clean)
            self.assertEqual(first["name"], "postgres.partition.1")
            self.assertEqual(first["status"], "passed" if name == "mapped" else "failed")
            if name != "mapped":
                self.assertEqual(first["code"], "postgres.partitionKeyMismatch")

    @skipUnless((DATA / "results.json").exists(), "author results pending")
    def test_frozen_pairs(self):
        """Check full patch provenance, paired traces and charges independent of technique."""
        from test_repeat import submission_digest

        pairs = read_json(DATA / "comparison.json")
        records = read_json(DATA / "results.json")
        prior = read_json(PRIOR / "results.json")
        self.assertEqual([r["slot"] for r in records], list(trial.baseline.ORDER))
        for before, after in zip(prior, records, strict=True):
            slot = after["slot"]
            self.assertEqual(after["patch"], submission_digest(DATA, slot))
            self.assertEqual(after["charged"], after["uncached"] + after["output"])
            self.assertEqual(before["reader"], after["reader"])
            self.assertEqual(before["checks"].keys(), after["checks"].keys())
            self.assertEqual(before["trace"], pairs[slot]["previous"]["trace"])
            self.assertEqual(after["trace"], pairs[slot]["current"]["trace"])
            notes = read_json(DATA / "observations.json")[slot]
            self.assertEqual(notes["previous"]["trace"], before["trace"])
            self.assertEqual(notes["current"]["trace"], after["trace"])
            if notes["current"]["firstEdit"] is None:
                self.assertFalse(after["changed"])
                self.assertEqual(after["tree"], read_json(DATA / "pins.json")["starter"])
            else:
                self.assertLess(notes["current"]["firstEdit"]["chargedBefore"], after["charged"])

    @skipUnless((DATA / "diagnostics.json").exists(), "separate probes pending")
    def test_diagnostic_provenance(self):
        """Keep subsequent binding and restart probes distinct from the original grades."""
        rows = {r["slot"]: r for r in read_json(DATA / "results.json")}
        details = read_json(DATA / "diagnostics.json")
        self.assertEqual(details["tests"]["tree"], rows["1-cli"]["tree"])
        self.assertEqual(details["migratedTests"]["tree"], rows["1-cli"]["tree"])
        for name, folder in (("prior", PRIOR), ("starter", DATA)):
            expected = read_json(folder / "pins.json")["starter"]
            self.assertEqual(details["starterRestart"][name]["tree"], expected)
        self.assertEqual(set(details["restart"]), {"1-source", "1-cli"})
        for slot, result in details["restart"].items():
            self.assertEqual(result["tree"], rows[slot]["tree"])
        self.assertEqual(rows["1-source"]["checks"]["control.authority"]["assertion"], "control.pause")
        for change in details["binding"].values():
            self.assertNotEqual(change["tree"], rows["1-source"]["tree"])
        self.assertEqual(read_json(DATA / "mapped-control.json")["kind"], "passed")
