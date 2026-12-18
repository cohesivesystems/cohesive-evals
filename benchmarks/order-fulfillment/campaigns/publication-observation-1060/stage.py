"""Relock a private copy of the exact #361 parent against a packaged SDK and retain both stores."""
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tasks/publication-telemetry"))
from checkpoint import files, read_json, record, sha
from sdk_release import upgrade


def stage(root, original, manifest_sha):
    """Require the exact published feed manifest before replacing the SDK packages in a fresh tree."""
    cs = "cohesive-mcp"
    tree = root / "trees" / cs / "work"
    shutil.copytree(original / "trees" / cs / "work", tree)
    upgrade(tree, root / "feed", "55be1866", manifest_sha)
    shutil.copyfile(tree / "src/Fulfillment.Application/packages.lock.json", tree / "packages.lock.json")
    target = root / "stages" / cs
    shutil.copytree(original / "stages" / cs, target)
    path = target / "evidence" / cs / "checkpoint.json"
    checkpoint = read_json(path)
    checkpoint["source"] = files(tree)
    record(path, checkpoint)


if __name__ == "__main__":
    stage(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
