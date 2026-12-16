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
