"""Rebuild the three distinct membership submissions and pin the inherited service fixtures."""
import argparse
from pathlib import Path
import shutil

from author_session import tool_digest
from cohesive_evals.evidence import dump, read_json, sha
from dispatch import ARMS
from participant import files
from sdk_release import checked
from warehouse_replay import apply

HERE = Path(__file__).resolve().parent
MEMBERSHIP = HERE.parent / "warehouse-membership"


def parent(arm):
    """Select the qualified submission published with the appropriate offline exporter."""
    return MEMBERSHIP / "results" / ("exporter/fresh" if arm == "cohesive-mcp" else arm)


def prepare(previous, root):
    """Reject mismatched sources or fixtures before exposing anything to an author."""
    root.mkdir(parents=True)
    for folder in ("host-only", "template"):
        shutil.copytree(previous / folder, root / folder)
    # Older private input directories predate the exporter correction.
    shutil.copytree(MEMBERSHIP / "Development", root / "template/Development", dirs_exist_ok=True)
    manifest = root / "host-only/cohesive-mcp.json"
    manifest.write_text(manifest.read_text().replace(str(previous) + "/", str(root) + "/"))
    if tool_digest(root / "template/Development") != read_json(parent("cohesive-mcp") / "public.json")["exporterSha256"]:
        raise ValueError("Use the corrected offline exporter from the merged membership pilot")
    task = root / "stage/task.md"
    task.parent.mkdir()
    task.write_text((HERE / "task.md").read_text() + "\n" + (MEMBERSHIP / "environment.md").read_text())
    inputs = {}
    for arm in ARMS:
        evidence = parent(arm)
        report = read_json(evidence / "public.json")
        work = root / "inputs" / arm / "work"
        shutil.copytree(previous / "inputs" / arm / "work", work)
        apply(work, checked(evidence / "submission.patch", report["replaySha256"]))
        if tool_digest(work) != report["submittedTree"]:
            raise ValueError(f"Wrong inherited source for {arm}")
        archive = task.parent / "evidence" / arm
        shutil.copytree(previous / "stage/evidence" / arm, archive)
        checkpoint = archive / "checkpoint.json"
        metadata = read_json(checkpoint)
        metadata["source"] = files(work)
        dump(checkpoint, metadata)
        inputs[arm] = dict(tree=report["submittedTree"], task=sha(task), image=metadata["authorImage"])
        for name, key in (("database.dump", "database"), ("provider-ledger.json", "provider"),
                          ("payment-ledger.json", "payment"), ("search.tar.gz", "search")):
            inputs[arm][key] = sha(checked(archive / name, metadata[key + "Sha256"]))
    dump(root / "sources.json", inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    prepare(args.previous.resolve(), args.root.resolve())
