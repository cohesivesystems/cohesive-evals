"""Exercise the published task and observation contract without Docker or provider calls."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import checks
import panel


class FrozenPanelTests(unittest.TestCase):
    """Keep the four conditions matched and protect behavioral failure reporting."""

    def test_dispatch(self):
        """Require complete blocks, distinct slots and the frozen business contract."""
        plan = panel.read_json(panel.HERE / "freeze.json")
        rows = panel.schedule()
        self.assertEqual(plan["schedule"], rows)
        self.assertEqual(len({row["id"] for row in rows}), 20)
        for repeat in range(1, 6):
            block = [row["arm"] for row in rows if row["repeat"] == repeat]
            self.assertCountEqual(block, panel.ARMS)
        for arm, data in plan["arms"].items():
            self.assertEqual(data["instructions"], panel.packet(arm))
            self.assertEqual(len(data["checks"]), 38)
            self.assertEqual(data["control"]["missingRoute"], "404")

    def test_duplicate_roles(self):
        """Send two separate headers and retain non-JSON error bodies for diagnosis."""
        with patch.object(checks, "command", return_value=SimpleNamespace(stdout="bad response\n500")) as call:
            result = checks.extend("host", "ready", ("supervisor", "supervisor"))
        self.assertEqual(result, (500, "bad response"))
        self.assertEqual(call.call_args.args.count("X-Warehouse-Role: supervisor"), 2)

    def test_wrong_grant(self):
        """An unguarded route must fail before any business outcome can earn credit."""
        with (
            patch.object(checks, "serve"),
            patch.object(checks, "snapshot"),
            self.assertRaises(checks.WrongObservation) as error,
        ):
            checks.exercise(
                None, None, None, panel.tables("alchemy"), [], lambda *_: checks.balance("ready", 7)
            )
        self.assertEqual(error.exception.result["assertion"], "grant-ready-()")

    def test_phase(self):
        """Only a confirmed timeout of the required entry point changes setup classification."""
        error = {"kind": "setup", "detail": "Command '['app', '--migrate']' timed out after 60 seconds"}
        self.assertEqual(panel.phase(error), "migration-timeout")
        self.assertEqual(panel.phase({"kind": "setup", "detail": "Docker unavailable"}), "setup")
        self.assertEqual(panel.phase({"kind": "behavioral"}), "behavioral")

    def test_match_cohort(self):
        """Reuse only Cohesive slots while isolating the new run from the historical inputs."""
        import match_panel

        self.assertNotEqual(match_panel.ROOT, panel.ROOT)
        plan = panel.read_json(match_panel.DEST / "freeze.json")
        self.assertEqual(plan["baseline"], panel.sha(panel.HERE / "freeze.json"))
        self.assertEqual(plan["schedule"], match_panel.ROWS)
        self.assertEqual({row["arm"] for row in match_panel.ROWS}, {"cohesive"})
        if not match_panel.PAIRED:
            self.assertCountEqual([row["repeat"] for row in match_panel.ROWS], range(1, 6))
        historical = panel.read_json(match_panel.DEST.parent / "pack-extension-01/cohesive-inputs.json")
        candidate = panel.read_json(match_panel.DEST / "cohesive-inputs.json")
        for name in set(historical) | set(candidate):
            if name.endswith((".csproj", "packages.lock.json")) or name.startswith("packages/Cohesive."):
                continue
            if match_panel.CURRENT and name == match_panel.HELPER:
                self.assertNotIn(name, historical)
                self.assertEqual(candidate[name], panel.sha(match_panel.SNAPSHOT))
                continue
            if match_panel.SUB and name == match_panel.SCENARIO.FIXTURE:
                self.assertNotEqual(historical[name], candidate[name])
                continue
            self.assertEqual(historical[name], candidate[name], name)

    def test_current_starter(self):
        """Keep compact discovery and the async overload in the new default only."""
        import match_panel

        current = match_panel.DEST.parent / "pack-extension-05"
        plan = panel.read_json(current / "freeze.json")
        files = panel.read_json(current / "cohesive-inputs.json")
        self.assertEqual(files[match_panel.HELPER], panel.sha(match_panel.SNAPSHOT))
        self.assertEqual(plan["catalogRevision"][:8], "e55ce398")
        self.assertEqual(plan["manifest"], panel.sha(current / "dependency-manifest.json"))
        self.assertEqual(plan["starter"], plan["control"]["control"]["starter"])
        self.assertEqual(len(plan["control"]["checks"]), 38)

    def test_starter_reads(self):
        """Credit partial reads once per occurrence and ignore short incidental matches."""
        from starter_audit import reads

        lines = [f"line {n} " + "x" * 50 + "\n" for n in range(4)]
        source = "".join(lines)
        fragment = "".join(lines[1:3])
        totals, repeats, whole = reads({"a": source, "b": fragment}, [source, fragment, lines[0]])
        self.assertEqual(sum(totals.values()), len(source) + len(fragment))
        self.assertEqual(whole["a"], 1)
        self.assertEqual(sum(repeats.values()), 0)
        totals, repeats, whole = reads({"a": source}, [source, fragment, lines[0]])
        self.assertEqual(repeats["a"], len(fragment))
        self.assertEqual(totals["a"], len(source) + len(fragment))

    def test_discovery_cohorts(self):
        """Keep both generations of the same five IDs and avoid adding historical rows to paired runs."""
        import discovery_cost
        import match_panel

        destination, roots = discovery_cost.cohorts()
        if match_panel.CURRENT:
            self.assertEqual(destination, match_panel.DEST)
            self.assertEqual(roots, [panel.ROOT, match_panel.ROOT])
            slots = [r for r in panel.schedule() if r["arm"] == "cohesive"]
            self.assertEqual(match_panel.ROWS, slots)
        elif match_panel.PAIRED:
            self.assertEqual(destination, match_panel.DEST)
            self.assertEqual(roots, [match_panel.ROOT])
        else:
            self.assertEqual(destination, discovery_cost.DEST)
            self.assertEqual([root.name for root in roots], ["match-961", "guard-964"])

    def test_lookup_pages(self):
        """Count complete empty lookup pages, excluding truncated responses and unrelated JSON."""
        from discovery_cost import responses

        output = """{"items":[]}
{"items":[
{"items":[],"total":0,"indexedPackages":28}
"""
        self.assertEqual([page["total"] for page in responses(output)], [0])

    def test_compact_plan(self):
        """Each pair must share the SDK and have independent, unique author slots."""
        destination = panel.HERE.parents[1] / "campaigns/pack-extension-04"
        previous = panel.read_json(destination / "freeze.json")
        current = destination.parent / "sku-substitution-01"
        substitution = panel.read_json(current / "freeze.json")
        for field in ("cli", "compactCli", "discovery", "catalogRevision"):
            self.assertEqual(previous[field], substitution[field])
        self.assertNotEqual(previous["revision"], substitution["revision"])
        self.assertEqual(substitution["scenario"], panel.sha(panel.HERE.parent / "sku-substitution/substitution.py"))
        self.assertEqual(len(substitution["control"]["checks"]), 38)
        for campaign in (destination, current):
            self.check_pairs(campaign)

    def check_pairs(self, destination):
        """Verify that a comparison contains five matched pairs on one release."""
        plan = panel.read_json(destination / "freeze.json")
        self.assertEqual(plan["manifest"], panel.sha(destination / "dependency-manifest.json"))
        self.assertEqual(len(set(plan["discovery"])), 2)
        self.assertNotEqual(plan["cli"], plan["compactCli"])
        rows = plan["schedule"]
        self.assertEqual(len(rows), 10)
        self.assertEqual(len({row["id"] for row in rows}), 10)
        self.assertCountEqual([row["repeat"] for row in rows[::2]], range(1, 6))
        for first, second in zip(rows[::2], rows[1::2]):
            self.assertEqual(first["repeat"], second["repeat"])
            self.assertEqual({first["discovery"], second["discovery"]}, {"existing", "compact"})
            self.assertEqual({first["arm"], second["arm"]}, {"cohesive"})

    def test_domain_layout(self):
        """Verify balanced blocks and ensure each factor changes only its intended surface."""
        import layout_panel as layout

        plan = panel.read_json(layout.DEST / "freeze.json")
        parent = layout.DEST.parent / "pack-extension-05/freeze.json"
        self.assertEqual(plan["parent"], panel.sha(parent))
        self.assertEqual(plan["schedule"], layout.ROWS)
        self.assertEqual(len({row["id"] for row in layout.ROWS}), 20)
        for start in range(0, 20, 4):
            block = layout.ROWS[start : start + 4]
            self.assertEqual(len({row["repeat"] for row in block}), 1)
            self.assertCountEqual([row["cell"] for row in block], layout.CELLS)
        cells = plan["cells"]
        self.assertEqual(cells["original"], panel.read_json(parent)["control"])
        for cell, (split, indexed) in layout.CELLS.items():
            control = cells[cell]
            self.assertEqual(control["instructions"], layout.instructions(cell))
            self.assertEqual("File index for" in control["instructions"], indexed)
            self.assertEqual(control["checks"], cells["original"]["checks"])
            self.assertEqual(control["control"], cells["split" if split else "original"]["control"])
            self.assertEqual(control["size"]["production"], 933 if split else 913)
        self.assertNotEqual(cells["split"]["control"]["starter"], cells["original"]["control"]["starter"])
        self.assertEqual(cells["split"]["instructions"], cells["original"]["instructions"])

    def test_layout_partition(self):
        """Preserve every declaration exactly once, allowing only shared imports and namespace."""
        import layout_panel as layout

        lines = [f"line {i}\n" for i in range(342)]
        lines[298] = "/// <summary>Canonical multi-entity fixture\n"
        parts = layout.split_files("".join(lines))
        self.assertEqual(len(parts), 3)
        bodies = []
        for part in parts.values():
            contents = part.splitlines(keepends=True)
            self.assertEqual(contents[:12], lines[:12])
            bodies.extend(contents[12:])
        self.assertCountEqual(bodies, lines[12:])
        with self.assertRaises(ValueError):
            layout.split_files("".join(lines[1:]))

    def test_layout_differences(self):
        """Recompute both within-block comparisons from published counters and reject duplicate slots."""
        import csv

        import layout_panel as layout

        with (layout.DEST / "starter-usage.csv").open() as stream:
            attempts = [
                {key: value if key in ("cell", "arm") else int(value) for key, value in row.items()}
                for row in csv.DictReader(stream)
            ]
        with (layout.DEST / "differences.csv").open() as stream:
            expected = list(csv.DictReader(stream))
        actual = layout.differences(list(reversed(attempts)))
        self.assertEqual([{key: str(value) for key, value in row.items()} for row in actual], expected)
        for row in actual:
            before = layout.CELLS[row["from"]]
            after = layout.CELLS[row["to"]]
            changed = tuple(a != b for a, b in zip(before, after, strict=True))
            self.assertEqual(changed, (row["factor"] == "split", row["factor"] == "index"))
        with self.assertRaises(ValueError):
            layout.differences(attempts[:-1] + [attempts[0]])

    def test_command_port(self):
        """Keep the example outside the starter and reconcile its size with the verified replay."""
        from collections import Counter

        import command_probe as probe

        saved = panel.read_json(probe.DEST / "replay.json")
        self.assertEqual(saved["parent"], panel.sha(probe.layout.DEST / "freeze.json"))
        self.assertEqual(saved["surface"].keys(), set(probe.SURFACE))
        self.assertNotIn("ExtendPack.cs", probe.SURFACE)
        for name, count in saved["surface"].items():
            self.assertEqual(probe.starter_audit.loc((probe.HERE / name).read_text()), count)
        self.assertEqual(
            saved["port"]["production"] - saved["starter"]["production"],
            probe.starter_audit.loc((probe.HERE / "ExtendPack.cs").read_text()),
        )
        # All state declarations are moved verbatim from the frozen sources.
        removed = Counter(
            line[1:]
            for line in (probe.HERE / "registration.patch").read_text().splitlines()
            if line.startswith("-") and not line.startswith("---") and line[1:].strip()
        )
        moved = Counter(
            line for line in (probe.HERE / "OrderState.cs").read_text().splitlines()
            if line.strip() and not line.startswith(("using ", "namespace "))
        )
        self.assertEqual(removed, moved)
        self.assertEqual(saved["missingRoute"], 404)
        self.assertEqual(saved["positiveChecks"], 38)
        self.assertEqual(saved["portChecks"], 38)
        self.assertEqual((saved["starterTests"], saved["portTests"]), ("passed", "passed"))

    def test_command_exposure(self):
        """Reconcile exposure with the original 20 sessions and reject duplicate observations."""
        import csv

        import command_probe as probe

        with (probe.layout.DEST / "starter-files.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with (probe.DEST / "exposure.csv").open() as stream:
            expected = list(csv.DictReader(stream))
        actual = probe.exposure(rows)
        self.assertEqual([{key: str(value) for key, value in row.items()} for row in actual], expected)
        with self.assertRaises(ValueError):
            probe.exposure(rows + rows)

    def test_command_pairs(self):
        """Require five balanced pairs with the same packet, image, database and grading schedule."""
        import command_panel as comparison

        plan = panel.read_json(comparison.DEST / "freeze.json")
        probe = panel.read_json(comparison.probe.DEST / "replay.json")
        self.assertEqual(plan["parent"], panel.read_json(comparison.layout.DEST / "freeze.json")["parent"])
        self.assertEqual(plan["probe"], panel.sha(comparison.probe.DEST / "replay.json"))
        self.assertEqual(plan["schedule"], comparison.ROWS)
        self.assertEqual(len({row["id"] for row in comparison.ROWS}), 10)
        self.assertEqual(plan["batchSize"] % 2, 0)
        self.assertCountEqual([r["repeat"] for r in comparison.ROWS[::2]], range(1, 6))
        for left, right in zip(comparison.ROWS[::2], comparison.ROWS[1::2], strict=True):
            self.assertEqual(left["repeat"], right["repeat"])
            self.assertEqual({left["cell"], right["cell"]}, {"original", "host"})
        original, host = (plan["cells"][key] for key in comparison.CELLS)
        self.assertEqual(original["size"], probe["migration"])
        self.assertEqual(host["size"], probe["starter"])
        self.assertEqual(host["control"]["starter"], probe["starterDigest"])
        self.assertNotEqual(original["control"]["starter"], host["control"]["starter"])
        self.assertEqual(original["instructions"], panel.packet("cohesive"))
        self.assertEqual(original["instructions"], host["instructions"])
        self.assertEqual(original["checks"], host["checks"])
        self.assertEqual(len(host["checks"]), 38)
        for field in ("image", "database", "missingRoute"):
            self.assertEqual(original["control"][field], host["control"][field])

    def test_host_deltas(self):
        """Require exact host minus original deltas and a full set of distinct repeats."""
        import csv

        import command_panel as comparison

        with (comparison.DEST / "starter-usage.csv").open() as stream:
            attempts = [
                {k: v if k in ("cell", "arm") else float(v) if k == "seconds" else int(v) for k, v in row.items()}
                for row in csv.DictReader(stream)
            ]
        with (comparison.DEST / "differences.csv").open() as stream:
            expected = list(csv.DictReader(stream))
        actual = comparison.differences(list(reversed(attempts)))
        self.assertEqual([{k: str(v) for k, v in row.items()} for row in actual], expected)
        for row in actual:
            self.assertEqual(row["totalProduction"] - row["production"], 46)
        with self.assertRaises(ValueError):
            comparison.differences(attempts[:-1] + [attempts[0]])
