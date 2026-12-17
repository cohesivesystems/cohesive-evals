"""Measure a fixed application port independently of the five fresh author sessions."""
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tasks/publication-telemetry"))
from checkpoint import files, read_json, record, sha
from telemetry import grade
from transfer import sizes
from warehouse_replay import apply


def compare(root, original):
    """Replay trial 3 on the new package tree and require an exact historical patch before porting."""
    name = "gpt-6.2-sol-publication-telemetry-3-cohesive-mcp"
    prior = original / "frozen" / name
    patch = prior / "submission.patch"
    if sha(patch) != "aec58bff441124dd8ddf83b296f3fc8800f780694f05540528f69045ef669558":
        raise ValueError("Unexpected #361 application patch")
    source = root / "trees/cohesive-mcp/work"
    with tempfile.TemporaryDirectory(dir=root) as directory:
        work = Path(directory) / "work"
        shutil.copytree(source, work)
        apply(work, patch)
        before = sizes(work)
        apply(work, HERE / "reference.patch")
        after = sizes(work)
        if (root / "control").exists() and files(work) != files(root / "control"):
            raise ValueError("Reference port drift")
        return dict(baseline=sizes(source), before=before, after=after,
                    oldReads=read_json(prior / "grade.json")["reads"],
                    grade=grade(root, "cohesive-mcp", work))


if __name__ == "__main__":
    root, original = map(Path, sys.argv[1:3])
    result = compare(root, original)
    record(root / "replay.json", result)
    print(result["before"], result["after"], result["grade"]["kind"], result["grade"].get("reads"))
