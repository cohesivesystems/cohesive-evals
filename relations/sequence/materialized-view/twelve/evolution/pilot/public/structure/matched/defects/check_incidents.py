"""Offline checks of the incident design, partial repairs and frozen diagnosis rubric."""
from hashlib import sha256
from pathlib import Path
import unittest

from cohesive_evals.evidence import read_json, sha
from seeds import original
from symptoms import diagnose, inputs, mutate, prompt, schedule

HERE = Path(__file__).resolve().parent
ROOT = HERE/"incidents"


class IncidentChecks(unittest.TestCase):
    """Check counterfactuals without relying on a model response or an SDK build."""

    def test_rubric(self):
        """Require every introducing line and count excess claims independently."""
        locations = dict(first=3, second=7)
        result = diagnose('{"findings":[{"line":3,"cause":"x"},{"line":8,"cause":"y"}]}', locations)
        self.assertEqual(result, dict(status="scored", exact=False, missing=[7], extra=[8], hits=[3]))
        self.assertTrue(diagnose('{"findings":[]}', {})["exact"])
        for text in ('{}', '{"findings":[],"findings":[]}', '{"findings":[{"line":true,"cause":"x"}]}'):
            self.assertEqual(diagnose(text, {})["status"], "malformed")

    def test_results(self):
        """Replay the archived locations and verify independent grade and phase evidence."""
        from summarize_incidents import runs
        rows = runs()
        self.assertEqual(len(rows), 20)
        for row in rows:
            self.assertEqual(row["review"]["successfulBuildCommands"], 0)
            self.assertGreaterEqual(row["repair"]["successfulBuildCommands"], 1)
            if row["restored"]:
                self.assertTrue(row["passed"])

    def test_controls(self):
        """Check both single corrections against the independently graded partial repairs."""
        manifest = read_json(ROOT/"manifest.json")
        self.assertEqual(manifest["schedule"], list(schedule()))
        for filename, digest in manifest["sealed"].items():
            self.assertEqual(sha(HERE/filename), digest)
        template = (ROOT/"diagnosis.md").read_text()
        observed = {}
        for slot, control in zip(inputs(), manifest["controls"], strict=True):
            self.assertTrue(all(control[k] == v for k, v in slot.items()))
            clean = original(HERE.parent, slot)
            source, lines = mutate(clean.read_text(), slot)
            self.assertEqual(sha(clean), control["clean"])
            self.assertEqual(lines, control["line"])
            self.assertEqual(sha256(source.encode()).hexdigest(), control["supplied"])
            kind = slot["kind"]
            observed[slot["arm"], slot["trial"], kind] = source.splitlines()
            if kind == "clean":
                self.assertTrue(control["grade"]["reopened"])
                self.assertEqual(control["grade"]["passed"], 31)
            else:
                self.assertEqual(control["grade"]["kind"], "behavior")
                self.assertEqual(control["grade"]["failed"], {
                    "alias": "EV-10-3", "equipment": "EV-11-3", "alias-both": "EV-10-1",
                    "precedence": "EV-10-1", "equipment-both": "EV-11-1", "identity": "EV-11-1"
                }[kind])
        for slot in schedule():
            kind = slot["kind"]
            if not kind.endswith("-both"):
                continue
            single = kind.removesuffix("-both")
            self.assertEqual(prompt(slot, template), prompt(dict(slot, kind=single), template))
            key = (slot["arm"], slot["trial"])
            clean = observed[*key, "clean"]
            coupled = observed[*key, kind]
            partials = [observed[*key, single], observed[*key, "identity" if single == "equipment" else "precedence"]]
            changed = [i for i, pair in enumerate(zip(clean, coupled, strict=True)) if pair[0] != pair[1]]
            self.assertEqual(len(changed), 2)
            for i in changed:
                corrected = coupled.copy()
                corrected[i] = clean[i]
                self.assertIn(corrected, partials)


if __name__ == "__main__":
    unittest.main()
