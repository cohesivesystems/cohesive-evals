"""Check the repeat's treatment boundary and telemetry without author credentials or Docker."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from discover_check import SDK, screen, verify_starter


class CheckDiscoveryTests(TestCase):
    """The starter may change SDK pin but must not teach the author about preflight."""

    def test_no_new_guidance_or_opt_in(self):
        """Refuse even a project flag, a guide line or an added file when checking the starter."""
        with TemporaryDirectory() as tmp:
            prior, starter = Path(tmp) / "old", Path(tmp) / "new"
            for parent, revision in ((prior, "old"), (starter, SDK["revision"][:8])):
                parent.mkdir()
                (parent / "Test.csproj").write_text(f"Sdk.{revision}")
                (parent / "Guide.md").write_text("Original")
            verify_starter(prior, starter, "old")
            for filename in ("Test.csproj", "Guide.md", "Hint.cs"):
                path = starter / filename
                with self.subTest(filename=filename):
                    saved = path.read_bytes() if path.exists() else None
                    path.write_text("CohesiveCheck")
                    with self.assertRaisesRegex(ValueError, filename):
                        verify_starter(prior, starter, "old")
                    if saved is None:
                        path.unlink()
                    else:
                        path.write_bytes(saved)

    def test_screen(self):
        """Separate help exposure, a direct DLL call and missing output. Reject stale traces."""
        def commands(folder, observe_command):
            """Supply the same completed-command fields as the existing transcript reader."""
            for command, output in [
                ("cohesive --help", "check   Build a project and run its declared preflight checks"),
                ("rg RunPreflightAsync", ""),
                ("dotnet /opt/cohesive/Cohesive.Sdk.Cli.dll check --project App.csproj", "check.unsupported"),
                ("ls /opt/cohesive", None),
            ]:
                observe_command(dict(command=command, aggregatedOutput=output))
            return {"trace": "current"}

        with patch("discover_check.metrics", commands):
            self.assertEqual(screen(None, "current"), dict(cli=[3], search=[2], visible=[1, 3], missing=[4]))
            with self.assertRaisesRegex(ValueError, "Trace"):
                screen(None, "other")


class DiscoveryEvidenceTests(TestCase):
    """Reconcile the pinned assignments, retained grades and submitted patch bytes offline."""

    def test_comparable_turns(self):
        """Check declared access, independent reference gates and coverage of all cases."""
        from cohesive_evals.evidence import read_json, sha
        from discover_check import DATA, FOLDER, ORDER, PRIOR, SDK
        from verify_pause import panel

        pins = read_json(DATA / "pins.json")
        old = read_json(PRIOR / "pins.json")
        for field in ("model", "budget", "seconds", "image", "controller", "binary", "order", "checkpoint"):
            self.assertEqual(pins[field], old[field])
        for name, digest in pins["hashes"].items():
            self.assertEqual(sha(FOLDER / name), digest, name)
        self.assertEqual(pins["sdk"], SDK)
        reference = pins["qualification"]["reference"]
        self.assertEqual(set(reference), set(panel(None)))
        self.assertTrue(all(v["kind"] == "passed" for v in reference.values()))
        controls = pins["qualification"]["controls"]
        self.assertEqual(set(controls), set(old["qualification"]["controls"]))
        for name, fault in controls.items():
            self.assertEqual(fault["assertion"], old["qualification"]["controls"][name]["assertion"])
        previous = read_json(PRIOR / "results.json")
        rows = read_json(DATA / "results.json")
        self.assertEqual([r["slot"] for r in rows], list(ORDER))
        self.assertEqual(len({r["trace"] for r in previous + rows}), len(previous + rows))
        leads = read_json(DATA / "signals.json")
        for campaign, results in (("352", previous), ("repeat", rows)):
            for row in results:
                slot = row["slot"]
                self.assertEqual(row["reader"], slot.endswith("-cli"))
                self.assertEqual(row["charged"], row["uncached"] + row["output"])
                self.assertEqual(set(row["checks"]), set(reference))
                signals = leads[campaign][slot]
                self.assertEqual(len(signals["missing"]), row["missingOutputs"])
                for hits in signals.values():
                    self.assertTrue(all(1 <= command <= row["commands"] for command in hits))

    def test_frozen_submissions(self):
        """Restore blank patch context and compressed exports before checking dispatch hashes."""
        import gzip
        from hashlib import sha256
        from cohesive_evals.evidence import read_json
        from discover_check import DATA

        for row in read_json(DATA / "results.json"):
            path = DATA / "submissions" / (row["slot"] + ".patch")
            export = path.with_suffix(".export.patch.gz")
            snapshot = gzip.decompress(export.read_bytes()) if export.exists() else b""
            lines = path.read_bytes().splitlines(keepends=True)
            raw = snapshot + b"".join(b" \n" if line == b"\n" else line for line in lines)
            self.assertEqual(sha256(raw).hexdigest(), row["patch"], row["slot"])

    def test_offline_replay_is_separate(self):
        """Link checks to source hashes without awarding behavior credit after a blocked first grade."""
        from cohesive_evals.evidence import read_json
        from discover_check import DATA

        offline = read_json(DATA / "offline.json")
        for row in read_json(DATA / "results.json"):
            copy = offline[row["slot"]]
            self.assertEqual(copy["sourceTree"], row["tree"])
            self.assertEqual(copy["exit"], 1)
            report = copy["report"]
            if row["slot"] == "2-cli":
                self.assertEqual(report["code"], "check.build")
                self.assertEqual(report["checks"], "skipped")
            else:
                self.assertEqual(report["build"], "passed")
                check, = report["checks"]
                self.assertEqual(check["name"], "partner")
                expected = "PostgresAtomicProcessException" if row["slot"] == "1-source" else "processes.unreachableRejection"
                self.assertEqual(check["code"], expected)
            first = row["checks"]["control.authority"]["kind"]
            self.assertEqual(first, "build" if row["slot"] == "2-cli" else "setup")
            for name, grade in row["checks"].items():
                if name != "control.authority":
                    self.assertEqual(grade, dict(kind="blocked", prerequisite="control.authority"))
