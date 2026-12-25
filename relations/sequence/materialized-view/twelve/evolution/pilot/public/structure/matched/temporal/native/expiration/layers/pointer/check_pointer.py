"""Recompute packet differences, exact scores and paired effects without provider access."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from pointer import BASE, HERE, POINTER, schedule
import read_layers
import read_scores

ARMS = ("Conventional", "Cohesive", "Pointed")
RENAMES = (0, 1, 4, 8)


def summary(rows):
    """Report intent-to-treat totals, scoring only well-formed predictions by event."""
    key = read_layers.oracle()
    result = {}
    for arm in ARMS:
        group = [r for r in rows if r["condition"] == arm]
        good = [r for r in group if r["grade"]["kind"] == "graded"]
        events = [sum(r["answer"]["refresh"][i] == value for r in good)
                  for i, value in enumerate(key["refresh"])]
        totals = {k: sum(r["grade"][k] for r in good)
                  for k in ("names", "owners", "future", "refresh", "tp", "fp", "fn")}
        result[arm] = dict(**totals, events=events, renames=sum(events[i] for i in RENAMES),
                           exact=sum(r["answer"] == key for r in good), valid=len(good),
                           exposed=sum(r["exposed"] for r in group), charged=sum(r["charged"] for r in group))
    blocks = []
    for block in range(1, 9):
        group = {r["condition"]: r for r in rows if r["block"] == block}
        scores = [group[a]["grade"].get("refresh") for a in ARMS]
        delta = None if None in scores[1:] else scores[2] - scores[1]
        blocks.append(dict(block=block, starter=group["Cohesive"]["name"], scores=scores, delta=delta))
    return dict(totals=result, blocks=blocks)


class PointerChecks(unittest.TestCase):
    """Validate the stage 22 comparison, including the unmodified control files."""

    def test_inputs(self):
        """Reconstruct the single instruction change from the archived prompt and parent hashes."""
        before = read_json(BASE / "reading.json")
        now = read_json(HERE / "reading.json")
        self.assertEqual(now["previous"], sha(BASE / "reading.json"))
        self.assertEqual(now["protocol"], sha(HERE / "protocol.md"))
        self.assertEqual(now["adapter"], sha(HERE / "pointer.py"))
        self.assertEqual(now["grader"], sha(BASE / "read_layers.py"))
        self.assertEqual(now["answers"], read_layers.oracle())
        self.assertEqual(now["pointer"], POINTER)
        for field in ("model", "binary", "answers", "script"):
            self.assertEqual(before[field], now[field])
        prompt = (BASE / "questions.md").read_text() + "\n" + (BASE / "requirement.md").read_text()
        for prior, slot in zip(schedule(before), now["records"], strict=True):
            files = dict(prior["files"])
            self.assertEqual(files["prompt.md"], sha256(prompt.encode()).hexdigest())
            if prior["condition"] == "Pointed":
                files["prompt.md"] = sha256((POINTER + prompt).encode()).hexdigest()
            self.assertEqual(slot, dict(prior, files=files))

    def test_results(self):
        """Regrade all sessions, preserving malformed responses and their full costs."""
        study = read_json(HERE / "reading.json")
        archive = read_json(HERE / "reviews.json")
        self.assertEqual(archive["manifest"], sha(HERE / "reading.json"))
        rows = archive["runs"]
        self.assertEqual(len({r["name"] for r in rows}), 24)
        for slot, row in zip(study["records"], rows, strict=True):
            for field in ("name", "arm", "condition", "block"):
                self.assertEqual(row[field], slot[field])
            with patch.object(read_scores, "oracle", read_layers.oracle):
                self.assertEqual(row["grade"], read_scores.score(row["answer"]))
            self.assertEqual(row["charged"], row["uncached"] + row["output"])
            self.assertEqual(row["fileChanges"], 0)
            self.assertIsInstance(row["exposed"], bool)
        self.assertEqual(summary(rows), read_json(HERE / "summary.json"))


if __name__ == "__main__":
    unittest.main()
